"""Evaluate the AGENTS (not only the final plan).

Five questions, each answered with numbers:
  1. Plan quality   - is each agent's plan better than simple rules (FCFS, earliest-due-date)? How far from the optimizer?
  2. Role fidelity  - does each agent really serve ITS goal (Finance = profit, Production = lateness, ...)?
  3. Supplier value - is the Supplier agent's order better than the obvious alternatives (fastest / cheapest / no order)?
  4. Negotiation    - do voters vote from their own goal, or just copy the winner?
  5. Reliability    - (live runs) how often do agents produce valid plans, how many Formatter retries,
                      and is the chosen plan stable across runs?

Usage (from the repo root):
    python -m evaluation.agents_eval                          # offline: evaluates data/sample_decision.json (no LLM)
    python -m evaluation.agents_eval --decision path.json     # another saved Decision Package
    python -m evaluation.agents_eval --runs 3                 # LIVE: 3 full negotiations (~12 LLM calls each)

Writes evaluation/agents_eval_report.md and evaluation/agents_eval_metrics.csv.
Python only scores; the same ruler (shared/scoring.py) is used for every plan.
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from shared.data import sheet                                   # noqa: E402
from shared.schemas import AllocationLine, Position, SupplierAction  # noqa: E402
from shared.scoring import PlanScore, score_plan               # noqa: E402
from shared.tools import orders_needing                        # noqa: E402

OUT_DIR = ROOT / "evaluation"
STRATEGIES = ["balanced", "customer_first", "profit_first"]
AGENT_PLANS = ["inventory_plan", "production_plan", "finance_plan"]


# ------------------------------------------------------------------ helpers
def usable_stock(material_id: str) -> int:
    return int(sheet("Inventory").set_index("Material ID").loc[material_id, "Usable Stock (above safety)"])


def weights() -> dict[str, tuple[float, float, float]]:
    w = sheet("Strategy Weights")
    return {str(r["Strategy"]).lower(): (float(r["Weight: Delay"]), float(r["Weight: Cost"]), float(r["Red-Line Penalty"]))
            for _, r in w.iterrows()}


def weighted(scores: list[PlanScore], strategy: str) -> dict[str, float]:
    """Same formula as orchestrator.rank_plans, over the plans given (incl. baselines)."""
    wd, wc, red = weights()[strategy]
    worst_d = max(s.delay_badness for s in scores) or 1
    worst_c = max(s.cost_badness for s in scores) or 1
    return {s.plan_name: round(wd * s.delay_badness / worst_d + wc * s.cost_badness / worst_c
                               + (0 if s.safety_stock_ok else red), 4) for s in scores}


def rule_plan(material_id: str, order_by: list[str], ascending: list[bool], supplier_actions) -> Position:
    """A simple rule-based stock split: fill orders one by one in the given order until usable stock runs out."""
    left = usable_stock(material_id)
    lines = []
    for _, r in orders_needing(material_id).sort_values(order_by, ascending=ascending).iterrows():
        take = min(left, int(r["units_needed"]))
        lines.append(AllocationLine(order_id=r["Order ID"], units=take))
        left -= take
    return Position(agent="optimizer", material_id=material_id, allocation=lines,
                    supplier_actions=list(supplier_actions), reasoning="rule baseline", confidence=1.0)


def with_suppliers(plan: Position, actions: list[SupplierAction]) -> Position:
    p = plan.model_copy(deep=True)
    p.supplier_actions = actions
    return p


# ------------------------------------------------------------------ one decision
def evaluate_decision(d: dict) -> tuple[dict, list[dict]]:
    material = d["material_id"]
    positions = {p["agent"]: Position(**p) for p in d["positions"]}
    supplier = positions.get("supplier")
    order = supplier.supplier_actions if supplier else []

    # 1) plan quality: agent plans vs rule baselines vs optimizer (same supplier order for all, so only the split differs)
    plans = {f"{a}_plan": with_suppliers(p, order) for a, p in positions.items() if a != "supplier"}
    plans["fcfs_rule"] = rule_plan(material, ["Order ID"], [True], order)
    plans["earliest_due_rule"] = rule_plan(material, ["Due In (days)", "Penalty per Day Late (USD)"], [True, False], order)
    scores = [score_plan(p, n) for n, p in plans.items()]
    by = {s.plan_name: s for s in scores}
    w = {st: weighted(scores, st) for st in STRATEGIES}

    rows = []
    for s in scores:
        row = {"plan": s.plan_name, "penalty_usd": s.total_penalty_usd, "late_orders": s.late_orders,
               "unserved_orders": s.unserved_orders, "lost_profit_usd": s.lost_profit_usd,
               "supplier_cost_usd": s.supplier_cost_usd, "safety_stock_ok": s.safety_stock_ok}
        for st in STRATEGIES:
            row[f"score_{st}"] = w[st][s.plan_name]
        rows.append(row)

    fcfs, opt = by["fcfs_rule"], by.get("optimizer_plan")
    quality = {}
    for name in AGENT_PLANS + ["optimizer_plan"]:
        if name not in by:
            continue
        s = by[name]
        quality[name] = {
            "penalty_cut_vs_fcfs_pct": round(100 * (fcfs.total_penalty_usd - s.total_penalty_usd) / max(fcfs.total_penalty_usd, 1), 1),
            "beats_fcfs_balanced": w["balanced"][name] < w["balanced"]["fcfs_rule"],
            "beats_edd_balanced": w["balanced"][name] < w["balanced"]["earliest_due_rule"],
            "gap_to_optimizer_balanced": round(w["balanced"][name] - w["balanced"]["optimizer_plan"], 4) if opt else None,
        }

    # 2) role fidelity: each agent's plan should be the best AGENT plan on its own goal
    agent_scores = [by[n] for n in AGENT_PLANS if n in by]
    fidelity = {}
    if "inventory_plan" in by:
        fidelity["inventory: keeps safety stock"] = by["inventory_plan"].safety_stock_ok
    if "production_plan" in by:
        fewest = min(s.late_orders for s in agent_scores)
        fidelity["production: fewest late orders among agent plans"] = by["production_plan"].late_orders == fewest
    if "finance_plan" in by:
        least = min(s.lost_profit_usd for s in agent_scores)
        fidelity["finance: least lost profit among agent plans"] = by["finance_plan"].lost_profit_usd == least
    fidelity["all agents: never above usable stock"] = all(
        sum(a.units for a in p.allocation) <= usable_stock(material) for a_, p in positions.items() if a_ != "supplier")

    # 3) supplier value: the agent's order vs the obvious alternatives, on the optimizer's stock split
    sup = sheet("Suppliers")
    sup = sup[sup["Material ID"] == material].set_index("Supplier ID")
    total = sum(a.qty for a in order)
    base = positions.get("optimizer") or next(iter(positions.values()))
    fastest = sup["Lead Time (days)"].idxmin()
    cheapest = sup["Unit Price (USD)"].idxmin()
    alts = {
        "supplier_agent_order": order,
        "no_new_order": [],
        f"all_fastest ({sup.loc[fastest, 'Supplier']})": [SupplierAction(supplier_id=fastest, qty=total)],
        f"all_cheapest ({sup.loc[cheapest, 'Supplier']})": [SupplierAction(supplier_id=cheapest, qty=total)],
    }
    alt_scores = [score_plan(with_suppliers(base, acts), name) for name, acts in alts.items()]
    alt_w = weighted(alt_scores, "balanced")
    supplier_rows = []
    for s in alt_scores:
        acts = alts[s.plan_name]
        good = sum(a.qty * float(sup.loc[a.supplier_id, "Reliability (0-1)"]) for a in acts if a.supplier_id in sup.index)
        min_rel = min((float(sup.loc[a.supplier_id, "Reliability (0-1)"]) for a in acts if a.supplier_id in sup.index), default=None)
        supplier_rows.append({"option": s.plan_name, "qty": sum(a.qty for a in acts), "expected_good_units": round(good),
                              "min_reliability": min_rel, "penalty_usd": s.total_penalty_usd,
                              "supplier_cost_usd": s.supplier_cost_usd, "score_balanced": alt_w[s.plan_name]})
    best_alt = min(alt_w, key=alt_w.get)

    # 4) negotiation: does each voter pick the plan that is best for ITS goal (not just the winner)?
    own_goal = {
        "inventory": lambda s: (not s.safety_stock_ok, s.late_orders, s.total_penalty_usd),
        "production": lambda s: (s.late_orders, s.total_penalty_usd),
        "finance": lambda s: (s.lost_profit_usd, s.supplier_cost_usd),
        "supplier": lambda s: (s.total_penalty_usd,),
    }
    real_plans = [by[n] for n in by if not n.endswith("_rule")]
    winner = d.get("chosen_plan")
    votes = []
    for v in d.get("votes", []):
        key = own_goal.get(v["agent"])
        best = min(real_plans, key=key).plan_name if key else None
        votes.append({"voter": v["agent"], "voted": v["plan_name"], "best_for_own_goal": best,
                      "own_goal_vote": v["plan_name"] == best, "same_as_winner": v["plan_name"] == winner,
                      "objection": bool(v.get("objection"))})

    # 5) reliability inside this run (errors logged during the meeting)
    conv = d.get("conversation", [])
    errors = [e for e in conv if e.get("type") == "error"]

    summary = {
        "material_id": material, "strategy": d.get("strategy"), "chosen_plan": winner, "run_id": d.get("run_id"),
        "quality": quality, "fidelity": fidelity,
        "supplier": {"rows": supplier_rows, "agent_order_is_best": best_alt == "supplier_agent_order", "best_option": best_alt},
        "votes": votes,
        "agents_with_valid_plan": sorted(positions), "errors_in_run": len(errors),
        "winner_by_strategy": {st: min(w[st], key=w[st].get) for st in STRATEGIES},
    }
    return summary, rows


# ------------------------------------------------------------------ report
def md_table(records: list[dict]) -> str:
    """Markdown table without extra dependencies."""
    if not records:
        return ""
    cols = list(records[0])
    out = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    for r in records:
        out.append("| " + " | ".join(f"{r[c]:,}" if isinstance(r[c], int) and not isinstance(r[c], bool) else str(r[c])
                                     for c in cols) + " |")
    return "\n".join(out)


def pct(xs) -> str:
    xs = list(xs)
    return f"{100 * sum(xs) / len(xs):.0f}% ({sum(xs)}/{len(xs)})" if xs else "n/a"


def write_report(summaries: list[dict], rows: list[dict], live: dict | None) -> str:
    s0 = summaries[0]
    lines = ["# PARADOX X: agent evaluation", "",
             f"Material **{s0['material_id']}**, strategy **{s0['strategy']}**, "
             f"{len(summaries)} decision(s) evaluated{' (live runs)' if live else ' (saved decision, no LLM calls)'}.", "",
             "All plans are scored by the same Python ruler (`shared/scoring.py`). Rule baselines get the same supplier "
             "order as the agents, so only the stock split differs.", "",
             "## 1. Plan quality (first decision)", "",
             md_table(rows), "",
             "| Agent plan | Penalty cut vs FCFS | Beats FCFS | Beats earliest-due rule | Gap to optimizer (balanced) |",
             "|---|---|---|---|---|"]
    for name, q in s0["quality"].items():
        lines.append(f"| {name} | {q['penalty_cut_vs_fcfs_pct']}% | {q['beats_fcfs_balanced']} | "
                     f"{q['beats_edd_balanced']} | {q['gap_to_optimizer_balanced']} |")
    lines += ["", "Winner per strategy: " + ", ".join(f"{k} → {v}" for k, v in s0["winner_by_strategy"].items()), "",
              "## 2. Role fidelity", ""]
    for check in s0["fidelity"]:
        lines.append(f"- {check}: **{pct([s['fidelity'][check] for s in summaries if check in s['fidelity']])}**")
    lines += ["", "## 3. Supplier agent vs alternatives (optimizer split, balanced weights)", "",
              md_table(s0["supplier"]["rows"]), "",
              f"Supplier agent's order is the best option: **{pct([s['supplier']['agent_order_is_best'] for s in summaries])}**. "
              "Note: the scorer assumes full delivery; reliability is shown as expected good units.", "",
              "## 4. Negotiation (Round 2 votes)", ""]
    all_votes = [v for s in summaries for v in s["votes"]]
    if all_votes:
        lines += [md_table(s0["votes"]), "",
                  f"- Votes that follow the voter's own goal: **{pct([v['own_goal_vote'] for v in all_votes])}**",
                  f"- Votes equal to the final winner (copying risk): **{pct([v['same_as_winner'] for v in all_votes])}**",
                  f"- Votes with an objection: **{pct([v['objection'] for v in all_votes])}**"]
    else:
        lines.append("No votes in this decision (run with votes to evaluate the negotiation).")
    lines += ["", "## 5. Reliability", ""]
    if live:
        lines += [f"- Runs: {live['runs']}",
                  f"- Agent proposals that were valid (Pydantic + Python checks): **{live['valid_rate']}**",
                  f"- Formatter parses OK on first try: **{live['first_try']}**, OK after retries: **{live['ok_after_retry']}**",
                  f"- Chosen plan per run: {live['chosen']} (most common: {live['mode']}, {live['stability']})",
                  f"- Penalty of chosen plan: mean ${live['pen_mean']:,.0f}, std ${live['pen_std']:,.0f}",
                  f"- Run time: mean {live['sec_mean']:.0f} s per negotiation"]
    else:
        lines.append(f"Saved decision: {len(s0['agents_with_valid_plan'])} valid positions "
                     f"({', '.join(s0['agents_with_valid_plan'])}), {s0['errors_in_run']} errors logged. "
                     "Run with `--runs N` to measure validity, retries and stability across live runs.")
    text = "\n".join(lines) + "\n"
    (OUT_DIR / "agents_eval_report.md").write_text(text, encoding="utf-8")
    pd.DataFrame(rows).to_csv(OUT_DIR / "agents_eval_metrics.csv", index=False)
    return text


# ------------------------------------------------------------------ main
def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--decision", default=str(ROOT / "data" / "sample_decision.json"))
    ap.add_argument("--runs", type=int, default=0, help="LIVE negotiations to run (uses Groq quota)")
    ap.add_argument("--material", default="MAT-009")
    ap.add_argument("--strategy", default="balanced")
    args = ap.parse_args()

    live = None
    if args.runs > 0:
        import time
        from agents.orchestrator import run_negotiation
        from shared import formatter
        decisions, secs = [], []
        for i in range(args.runs):
            print(f"\n=== live run {i + 1}/{args.runs} ===")
            t = time.time()
            decisions.append(run_negotiation(args.material, args.strategy).model_dump(mode="json"))
            secs.append(time.time() - t)
        stats = formatter.RETRY_STATS
        proposals = [len([p for p in d["positions"] if p["agent"] != "optimizer"]) for d in decisions]
        chosen = [d["chosen_plan"] for d in decisions]
        mode = max(set(chosen), key=chosen.count)
        pens = [d["headline"]["total_penalty_usd"] for d in decisions]
        live = {"runs": args.runs, "valid_rate": pct([1] * sum(proposals) + [0] * (4 * args.runs - sum(proposals))),
                "first_try": pct([s["ok"] and s["attempts"] == 1 for s in stats]),
                "ok_after_retry": pct([s["ok"] for s in stats]),
                "chosen": chosen, "mode": mode, "stability": pct([c == mode for c in chosen]),
                "pen_mean": statistics.mean(pens), "pen_std": statistics.pstdev(pens), "sec_mean": statistics.mean(secs)}
        (OUT_DIR / "agents_eval_runs.json").write_text(json.dumps(decisions, indent=2), encoding="utf-8")
    else:
        decisions = [json.loads(Path(args.decision).read_text(encoding="utf-8"))]

    results = [evaluate_decision(d) for d in decisions]
    report = write_report([r[0] for r in results], results[0][1], live)
    print(report)


if __name__ == "__main__":
    main()
