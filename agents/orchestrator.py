import contextlib
import io
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from crewai import Agent, Crew, Task
from engine.optimizer import optimize_allocation
from shared.data import sheet
from shared.formatter import build_formatter_agent, build_format_task, parse_with_retry
from shared.llm import get_llm
from shared.log import ConversationLog
from shared.schemas import (AllocationLine, DecisionPackage, PlanRank, Position,
                            SupplierAction, Vote)
from shared.scoring import HORIZON_DAY, PlanScore, score_plan
from shared.tools import check_position
from agents.inventory import build_inventory_agent, build_inventory_task
from agents.supplier import build_supplier_agent, build_supplier_task
from agents.production import build_production_agent, build_production_task
from agents.finance import build_finance_agent, build_finance_task

ROOT = Path(__file__).resolve().parent.parent
ROUND1_CACHE = ROOT / "data" / "round1_positions.json"   
SAMPLE_OUT = ROOT / "data" / "sample_decision.json"      

NEAR_TIE = 0.05   

AGENTS = {
    "inventory":  (build_inventory_agent,  lambda a, m, u: build_inventory_task(a, m)),
    "supplier":   (build_supplier_agent,   lambda a, m, u: build_supplier_task(a, m)),
    "production": (build_production_agent, lambda a, m, u: build_production_task(a, m, u)),
    "finance":    (build_finance_agent,    lambda a, m, u: build_finance_task(a, m, u)),
}


def usable_stock(material_id: str) -> int:
    inv = sheet("Inventory").set_index("Material ID")
    return int(inv.loc[material_id, "Usable Stock (above safety)"])


def strategy_weights(strategy: str) -> tuple[float, float, float]:
    w = sheet("Strategy Weights")
    row = w[w["Strategy"].str.lower() == strategy.lower()]
    if row.empty:
        raise ValueError(f"Unknown strategy: {strategy}")
    r = row.iloc[0]
    return float(r["Weight: Delay"]), float(r["Weight: Cost"]), float(r["Red-Line Penalty"])


def run_agent(name: str, material_id: str, usable: int, log: ConversationLog) -> Position | None:
    """One agent + Formatter -> a checked Position. Returns None if it fails, so one bad agent never stops the meeting."""
    build_agent, build_task = AGENTS[name]
    try:
        agent = build_agent()
        task = build_task(agent, material_id, usable)
        formatter = build_formatter_agent()
        fmt_task = build_format_task(formatter, task, name)
        result = Crew(agents=[agent, formatter], tasks=[task, fmt_task]).kickoff()
        position = parse_with_retry(result, formatter, name)
    except Exception as err:   # noqa: BLE001  (we want the meeting to go on)
        log.add("round1", name, "error", f"{name} could not give a proposal: {err}")
        return None

    problems = check_position(position, material_id, usable)
    if problems:
        log.add("round1", name, "error", f"{name}'s proposal was rejected by Python checks.", problems=problems)
        return None
    log_proposal(log, position)
    return position


def log_proposal(log: ConversationLog, p: Position) -> None:
    """One chat message per proposal: the full reasoning + the numbers."""
    log.add("round1", p.agent, "proposal", p.reasoning,
            allocation=[a.model_dump() for a in p.allocation],
            supplier_actions=[a.model_dump() for a in p.supplier_actions],
            red_lines=p.red_lines, confidence=p.confidence)


def optimizer_position(material_id: str, strategy: str, workbook: Path | None = None) -> Position:
    """Member A's OR-Tools plan, turned into the same Position shape as the agents.
    workbook: after an event (b9) we pass the changed world, because the optimizer reads Excel directly."""
    with contextlib.redirect_stdout(io.StringIO()):   # the optimizer prints a big table; keep the log clean
        df = optimize_allocation(material_id, strategy, **({"workbook_path": workbook} if workbook else {}))
    return Position(
        agent="optimizer",
        material_id=material_id,
        allocation=[AllocationLine(order_id=r["Order ID"], units=int(r["Material Used"]))
                    for _, r in df.iterrows() if int(r["Material Used"]) > 0],
        reasoning=f"OR-Tools CP-SAT: best mathematical split of the usable stock for the '{strategy}' weights.",
        confidence=1.0,
    )


def round1(material_id: str, strategy: str, log: ConversationLog, reuse: bool = False,
           workbook: Path | None = None) -> list[Position]:
    if reuse and ROUND1_CACHE.exists():
        print(f"[orchestrator] Round 1 loaded from {ROUND1_CACHE.name}")
        positions = [Position(**p) for p in json.loads(ROUND1_CACHE.read_text(encoding="utf-8"))]
        for p in positions:
            log_proposal(log, p)
    else:
        usable = usable_stock(material_id)
        positions = [p for name in AGENTS if (p := run_agent(name, material_id, usable, log))]
        ROUND1_CACHE.write_text(json.dumps([p.model_dump() for p in positions], indent=2), encoding="utf-8")
    opt = optimizer_position(material_id, strategy, workbook)
    log_proposal(log, opt)
    positions.append(opt)
    return positions


def build_plans(positions: list[Position]) -> dict[str, Position]:
    """Turn positions into complete plans.

    Only the Supplier agent orders new material, and it never splits stock. The others split stock but never order.
    So a complete plan = one stock split (inventory / production / finance / optimizer) + the Supplier agent's order.
    """
    supplier = next((p for p in positions if p.agent == "supplier"), None)
    actions = supplier.supplier_actions if supplier else []
    plans = {}
    for p in positions:
        if p.agent == "supplier":
            continue
        plan = p.model_copy(deep=True)
        plan.supplier_actions = [a.model_copy() for a in actions]
        plans[f"{p.agent}_plan"] = plan
    return plans


def rank_plans(scores: list[PlanScore], strategy: str) -> list[PlanRank]:
    """One number per plan. Lower = better. Each part is divided by the worst plan, so it sits between 0 and 1."""
    w_delay, w_cost, red_line = strategy_weights(strategy)
    worst_delay = max(s.delay_badness for s in scores) or 1
    worst_cost = max(s.cost_badness for s in scores) or 1
    ranks = []
    for s in scores:
        final = w_delay * s.delay_badness / worst_delay + w_cost * s.cost_badness / worst_cost
        if not s.safety_stock_ok:
            final += red_line
        ranks.append(PlanRank(plan_name=s.plan_name, final_score=round(final, 4)))
    return sorted(ranks, key=lambda r: r.final_score)


def scoreboard(scores: list[PlanScore], ranks: list[PlanRank], show_weighted: bool = True) -> str:
    """Plain-text table (no braces: CrewAI treats them as template variables).

    Voters get show_weighted=False: if they see the final verdict, they just copy it and the negotiation is empty.
    """
    by_name = {s.plan_name: s for s in scores}
    head = "plan | " + ("weighted score (lower=better) | " if show_weighted else "")
    lines = [head + "penalty USD | late orders | unserved orders | lost profit USD | supplier cost USD | safety stock ok"]
    for r in ranks:
        s = by_name[r.plan_name]
        weighted = f"{r.final_score} | " if show_weighted else ""
        lines.append(f"{r.plan_name} | {weighted}{s.total_penalty_usd} | {s.late_orders} | "
                     f"{s.unserved_orders} | {s.lost_profit_usd} | {s.supplier_cost_usd} | {s.safety_stock_ok}")
    return "\n".join(lines)


VOTE_RE = re.compile(r"VOTE:\s*([a-z_]+)", re.I)
REASON_RE = re.compile(r"REASON:\s*(.+)", re.I)
OBJECTION_RE = re.compile(r"OBJECTION:\s*(.+)", re.I)


def ask_vote(name: str, material_id: str, board: str, plan_names: list[str]) -> Vote | None:
    """Same personality as Round 1, but no tools: the agent only reads the scoreboard and argues."""
    base = AGENTS[name][0]()
    voter = Agent(role=base.role, goal=base.goal, backstory=base.backstory,
                  tools=[], llm=get_llm("small", temperature=0.2), max_iter=2, verbose=False)
    task = Task(
        description=(
            f"Negotiation, round 2, for the {material_id} shortage. Python scored every plan with the same rules:\n\n"
            f"{board}\n\n"
            "Judge ONLY from YOUR role's main concern (your goal), not from what is best overall. "
            "Which ONE plan should the factory run? "
            "You may back a plan that is not your own if it is better overall. "
            "If there is a risk the others are ignoring, say it as your objection.\n"
            f"Valid plan names: {', '.join(plan_names)}\n"
            "Answer in exactly 3 lines and nothing else:\n"
            "VOTE: plan_name\nREASON: one sentence with a number from the table\nOBJECTION: one sentence, or none"
        ),
        expected_output="Three lines: VOTE, REASON, OBJECTION.",
        agent=voter,
    )
    try:
        text = Crew(agents=[voter], tasks=[task]).kickoff().raw
    except Exception as err:   # noqa: BLE001
        print(f"[orchestrator] {name} vote failed: {err}")
        return None

    vote = VOTE_RE.search(text)
    if not vote or vote.group(1).lower() not in plan_names:
        print(f"[orchestrator] {name} gave an invalid vote, ignored: {text[:120]}")
        return None
    reason = REASON_RE.search(text)
    objection = OBJECTION_RE.search(text)
    objection_text = objection.group(1).strip() if objection else ""
    return Vote(agent=name, plan_name=vote.group(1).lower(),
                reason=reason.group(1).strip() if reason else "",
                objection="" if objection_text.lower() in {"none", "none."} else objection_text)


def round2(material_id: str, board: str, plan_names: list[str], log: ConversationLog) -> list[Vote]:
    votes = []
    for name in AGENTS:
        vote = ask_vote(name, material_id, board, plan_names)
        if vote is None:
            log.add("round2", name, "error", f"{name} gave no valid vote.")
            continue
        votes.append(vote)
        log.add("round2", name, "vote", f"I back {vote.plan_name}: {vote.reason}", plan_name=vote.plan_name)
        if vote.objection:
            log.add("round2", name, "objection", vote.objection)
    return votes


def apply_votes(ranks: list[PlanRank], votes: list[Vote]) -> list[PlanRank]:
    """Python decides; votes only break a near-tie at the top."""
    for r in ranks:
        r.votes = sum(1 for v in votes if v.plan_name == r.plan_name)
    best = ranks[0].final_score
    close = [r for r in ranks if r.final_score - best <= NEAR_TIE]
    if len(close) > 1:
        winner = max(close, key=lambda r: (r.votes, -r.final_score))
        ranks.remove(winner)
        ranks.insert(0, winner)
    return ranks


# ---------------------------------------------------------------- warnings for the human
def build_warnings(chosen: PlanScore, plan: Position, positions: list[Position], votes: list[Vote]) -> list[str]:
    warnings = []
    if not chosen.safety_stock_ok:
        warnings.append("Chosen plan uses safety stock.")
    if chosen.unserved_orders:
        warnings.append(f"{chosen.unserved_orders} orders are not fully served inside the {HORIZON_DAY}-day window.")
    sup = sheet("Suppliers").set_index("Supplier ID")
    for a in plan.supplier_actions:
        if a.supplier_id in sup.index and float(sup.loc[a.supplier_id, "Reliability (0-1)"]) < 0.8:
            warnings.append(f"{sup.loc[a.supplier_id, 'Supplier']} ({a.supplier_id}) is only "
                            f"{float(sup.loc[a.supplier_id, 'Reliability (0-1)']):.0%} reliable; "
                            f"{a.qty:,} units depend on it.")
    missing = set(AGENTS) - {p.agent for p in positions}
    if missing:
        warnings.append(f"No valid proposal from: {', '.join(sorted(missing))}.")
    warnings += [f"{v.agent} objects: {v.objection}" for v in votes if v.objection]
    return warnings


# ---------------------------------------------------------------- alerts -> agents
def log_alert(log: ConversationLog, alert: dict) -> None:
    """The alert is the first message of the meeting, so the human sees WHY the agents started."""
    unit = alert.get("unit", "units")
    log.add("detect", "alert_monitor", "event",
            f"{alert.get('severity', 'ALERT')} alert for {alert['material_id']} ({alert.get('material', '')}): "
            f"open demand {alert.get('open_demand', 0):,.0f} {unit}, usable stock {alert.get('usable_stock', 0):,.0f}, "
            f"incoming {alert.get('incoming_qty', 0):,.0f}. Still missing after deliveries: "
            f"{alert.get('projected_gap', 0):,.0f} {unit}. The recovery meeting opens automatically.",
            **alert)


def pick_alert(alerts: list[dict], material_id: str | None = None) -> dict | None:
    """The alert to act on: the one for material_id, or else the worst one (alerts come sorted, worst first).
    NORMAL means nothing to fix, so it never opens a meeting."""
    actionable = [a for a in alerts if a.get("severity") in ("CRITICAL", "WARNING")]
    if material_id:
        actionable = [a for a in actionable if a.get("material_id") == material_id]
    return actionable[0] if actionable else None


# ---------------------------------------------------------------- the one function the API calls
def run_negotiation(material_id: str = "MAT-009", strategy: str = "balanced",
                    reuse_round1: bool = False, with_votes: bool = True,
                    log: ConversationLog | None = None, workbook: Path | None = None,
                    positions: list[Position] | None = None,
                    trigger_alert: dict | None = None) -> DecisionPackage:
    """positions: b9 fast replan passes the old agent proposals (Python re-scores them in the new world).
    trigger_alert: the shortage alert (Member A's monitor) that opened this meeting, if any."""
    log = log or ConversationLog()
    if trigger_alert:
        log_alert(log, trigger_alert)
    print(f"\n[orchestrator] Round 1: proposals for {material_id} ({strategy})")
    log.add("round1", "orchestrator", "event",
            f"Meeting opened: shortage of {material_id}, strategy '{strategy}'. Each agent proposes a plan.",
            material_id=material_id, strategy=strategy)
    if positions is None:
        positions = round1(material_id, strategy, log, reuse=reuse_round1, workbook=workbook)
    else:
        positions = [p for p in positions if p.agent != "optimizer"]
        for p in positions:
            log_proposal(log, p)
        opt = optimizer_position(material_id, strategy, workbook)
        log_proposal(log, opt)
        positions.append(opt)
    plans = build_plans(positions)

    print("[orchestrator] Scoring every plan with the same ruler")
    scores = [score_plan(plan, name) for name, plan in plans.items()]
    ranks = rank_plans(scores, strategy)
    board = scoreboard(scores, ranks)
    print(board)
    for r in ranks:
        sc = next(x for x in scores if x.plan_name == r.plan_name)
        log.add("scoring", "orchestrator", "score",
                f"{r.plan_name}: weighted {r.final_score} | penalty ${sc.total_penalty_usd:,} | "
                f"{sc.late_orders} late | {sc.unserved_orders} unserved | lost profit ${sc.lost_profit_usd:,} | "
                f"supplier cost ${sc.supplier_cost_usd:,}",
                **sc.model_dump(exclude={"orders"}), final_score=r.final_score)

    votes = []
    if with_votes:
        print("\n[orchestrator] Round 2: negotiation (votes)")
        voter_board = scoreboard(scores, ranks, show_weighted=False)
        votes = round2(material_id, voter_board, list(plans), log)
    ranks = apply_votes(ranks, votes)

    chosen_name = ranks[0].plan_name
    chosen_plan = plans[chosen_name]
    chosen = next(s for s in scores if s.plan_name == chosen_name)
    backers = [v.agent for v in votes if v.plan_name == chosen_name]
    log.add("decision", "orchestrator", "decision",
            f"Chose {chosen_name} (weighted score {ranks[0].final_score}, '{strategy}' weights). "
            f"Backed by: {', '.join(backers) or 'no agent'}. Waiting for human approval.",
            chosen_plan=chosen_name, final_score=ranks[0].final_score, backers=backers)
    warnings = build_warnings(chosen, chosen_plan, positions, votes)
    for w in warnings:
        log.add("decision", "orchestrator", "warning", w)
    log.save()

    return DecisionPackage(
        material_id=material_id,
        strategy=strategy,
        chosen_plan=chosen_name,
        allocation=chosen_plan.allocation,
        supplier_actions=chosen_plan.supplier_actions,
        headline={
            "total_penalty_usd": chosen.total_penalty_usd,
            "late_orders": chosen.late_orders,
            "unserved_orders": chosen.unserved_orders,
            "profit_served_usd": chosen.profit_served_usd,
            "lost_profit_usd": chosen.lost_profit_usd,
            "supplier_cost_usd": chosen.supplier_cost_usd,
            "safety_stock_ok": chosen.safety_stock_ok,
        },
        ranking=ranks,
        scores=[s.model_dump() for s in scores],
        positions=positions,
        votes=votes,
        warnings=warnings,
        run_id=log.run_id,
        trigger_alert=trigger_alert,
        conversation=log.entries,
        created_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
    )


if __name__ == "__main__":
    material, alert = "MAT-009", None
    if "--from-alert" in sys.argv:          # let Member A's shortage monitor choose the material
        sys.path.insert(0, str(ROOT / "backend"))
        from app.services.shortage_monitor import get_material_alerts
        alert = pick_alert(get_material_alerts())
        if alert is None:
            sys.exit("No CRITICAL or WARNING alert: nothing to recover.")
        material = alert["material_id"]
    package = run_negotiation(material, "balanced",
                                reuse_round1="--reuse" in sys.argv,
                                with_votes="--no-votes" not in sys.argv,
                                trigger_alert=alert)
    SAMPLE_OUT.write_text(package.model_dump_json(indent=2), encoding="utf-8")
    print(f"\nChosen plan: {package.chosen_plan}")
    print("Headline:", package.headline)
    print("Warnings:", *package.warnings, sep="\n  - ")
    print(f"Saved for Member C: {SAMPLE_OUT}")
