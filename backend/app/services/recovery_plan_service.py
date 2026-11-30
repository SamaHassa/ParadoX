
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Optional

LlmCall = Callable[[str], str]

_CACHE: dict[str, dict[str, Any]] = {}   # decision_id+language -> result (saves Groq tokens)


# ----------------------------------------------------------------------
# 1. Facts (Python only)
# ----------------------------------------------------------------------
def _trunc(text: str, n: int = 300) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= n else text[: n - 1] + "…"


def _metrics(score: dict) -> dict[str, Any]:
    keys = ["total_penalty_usd", "late_orders", "unserved_orders", "profit_served_usd",
            "lost_profit_usd", "supplier_cost_usd", "safety_stock_ok"]
    return {k: score.get(k) for k in keys}


def build_facts(pkg: dict[str, Any]) -> dict[str, Any]:
    chosen = pkg["chosen_plan"]
    scores = {s["plan_name"]: s for s in pkg.get("scores", [])}
    ranking = pkg.get("ranking", [])
    rank_by = {r["plan_name"]: r for r in ranking}
    cs = scores.get(chosen, {})
    cm = _metrics(cs)

    # orders that cost money in the chosen plan
    orders = cs.get("orders", [])
    late_top = sorted((o for o in orders if o.get("penalty_usd", 0) > 0),
                      key=lambda o: o["penalty_usd"], reverse=True)[:3]
    late_top = [{"order_id": o["order_id"], "days_late": o["days_late"], "penalty_usd": o["penalty_usd"]}
                for o in late_top]
    not_finished = [o["order_id"] for o in orders if o.get("finish_day") is None]

    alternatives = []
    for r in ranking:
        name = r["plan_name"]
        if name == chosen or name not in scores:
            continue
        m = _metrics(scores[name])
        alternatives.append({
            "plan_name": name,
            "final_score": r.get("final_score"),
            "votes": r.get("votes", 0),
            "metrics": m,
            # alternative minus chosen. For penalty / late / unserved / lost_profit, + means WORSE than chosen.
            "diff_vs_chosen": {
                "total_penalty_usd": (m["total_penalty_usd"] or 0) - (cm["total_penalty_usd"] or 0),
                "late_orders": (m["late_orders"] or 0) - (cm["late_orders"] or 0),
                "unserved_orders": (m["unserved_orders"] or 0) - (cm["unserved_orders"] or 0),
                "lost_profit_usd": (m["lost_profit_usd"] or 0) - (cm["lost_profit_usd"] or 0),
                "profit_served_usd": (m["profit_served_usd"] or 0) - (cm["profit_served_usd"] or 0),
            },
        })

    agent = chosen.removesuffix("_plan")
    positions = {p["agent"]: p for p in pkg.get("positions", [])}
    return {
        "material_id": pkg.get("material_id"),
        "strategy": pkg.get("strategy"),
        "chosen_plan": chosen,
        "chosen_plan_proposed_by": agent,
        "chosen_plan_reasoning": _trunc(positions.get(agent, {}).get("reasoning", "")),
        "chosen_score": rank_by.get(chosen, {}).get("final_score"),
        "chosen_votes": rank_by.get(chosen, {}).get("votes", 0),
        "score_note": "final_score is weighted, LOWER is better",
        "chosen_metrics": cm,
        "allocation": [[a["order_id"], a["units"]] for a in pkg.get("allocation", []) if a["units"] > 0],
        "supplier_orders": [[s["supplier_id"], s["qty"]] for s in pkg.get("supplier_actions", [])],
        "supplier_agent_reasoning": _trunc(positions.get("supplier", {}).get("reasoning", "")),
        "most_costly_late_orders": late_top,
        "orders_not_finished_in_window": not_finished,
        "alternatives": alternatives,
        "agent_votes": [{"agent": v["agent"], "backs": v["plan_name"], "reason": _trunc(v.get("reason", ""), 160),
                         "objection": _trunc(v.get("objection", ""), 160)} for v in pkg.get("votes", [])],
        "warnings": pkg.get("warnings", []),
    }


def build_actions(pkg: dict[str, Any]) -> list[dict[str, Any]]:
    """The concrete steps the human is approving. Pure data, no LLM."""
    mat = pkg.get("material_id")
    steps = []
    for a in pkg.get("allocation", []):
        if a["units"] > 0:
            steps.append({"type": "allocate_stock", "target": a["order_id"], "qty": a["units"],
                          "detail": f"Give {a['units']:,} units of {mat} to {a['order_id']}"})
    for s in pkg.get("supplier_actions", []):
        steps.append({"type": "order_material", "target": s["supplier_id"], "qty": s["qty"],
                      "detail": f"Order {s['qty']:,} units of {mat} from {s['supplier_id']}"})
    for i, s in enumerate(steps, 1):
        s["step"] = i
    return steps


# ----------------------------------------------------------------------
# 2. Prompt + LLM answer checking
# ----------------------------------------------------------------------
def build_prompt(facts: dict[str, Any], language: str) -> str:
    lang = ("Write all text values in Arabic (Egyptian-friendly, simple). Keep plan names, order IDs, supplier IDs "
            "and numbers exactly as in the facts." if language == "ar" else "Write in clear, simple English.")
    alt_names = [a["plan_name"] for a in facts["alternatives"]]
    return (
        "You explain a factory recovery decision to a human who must approve, modify or reject it.\n"
        "Use ONLY the FACTS below. Do not invent numbers, orders, suppliers or plans. "
        "Write every number exactly as it appears in the facts (same digits, no rounding, no K/M shortcuts). "
        "final_score is lower = better; diff_vs_chosen is alternative minus chosen, so + penalty/late/unserved/"
        "lost_profit means the alternative is WORSE on that.\n"
        f"{lang}\n\n"
        f"FACTS:\n{json.dumps(facts, ensure_ascii=False, separators=(',', ':'))}\n\n"
        "Return ONLY one JSON object, no markdown, with exactly these keys:\n"
        '{"summary": "2-3 sentences: the situation and what the chosen plan does",\n'
        ' "why_chosen": ["2-3 short reasons, each with a number from the facts"],\n'
        ' "alternatives": [{"plan_name": "...", "trade_off": "one sentence: what it does better and worse '
        'than the chosen plan, with a number", "prefer_if": "one sentence: when a human might pick it instead"}],\n'
        ' "risks": ["2-4 short risks, use the warnings and objections"],\n'
        ' "reviewer_note": "one sentence: what the human should check before approving"}\n'
        f"alternatives must contain exactly these plan names, once each: {', '.join(alt_names)}."
    )


def _extract_json(raw: str) -> dict:
    text = re.sub(r"<think>.*?</think>", "", raw, flags=re.S).strip()
    text = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M).strip()
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end <= start:
        raise ValueError("no JSON object found")
    try:
        return json.loads(text[start:end + 1])
    except json.JSONDecodeError as err:
        raise ValueError(f"invalid JSON: {err}") from err


def _str_list(value: Any, key: str, lo: int, hi: int) -> list[str]:
    if not isinstance(value, list) or not all(isinstance(x, str) and x.strip() for x in value):
        raise ValueError(f"'{key}' must be a list of non-empty strings")
    if not lo <= len(value) <= hi:
        raise ValueError(f"'{key}' must have {lo}-{hi} items")
    return [x.strip() for x in value]


def parse_narrative(raw: str, valid_names: list[str]) -> dict[str, Any]:
    data = _extract_json(raw)
    out: dict[str, Any] = {}
    for key in ("summary", "reviewer_note"):
        if not isinstance(data.get(key), str) or not data[key].strip():
            raise ValueError(f"'{key}' must be a non-empty string")
        out[key] = data[key].strip()
    out["why_chosen"] = _str_list(data.get("why_chosen"), "why_chosen", 1, 5)
    out["risks"] = _str_list(data.get("risks"), "risks", 1, 6)

    alts = data.get("alternatives")
    if not isinstance(alts, list):
        raise ValueError("'alternatives' must be a list")
    by_name = {}
    for a in alts:
        if not isinstance(a, dict) or a.get("plan_name") not in valid_names:
            raise ValueError(f"alternative with unknown plan_name: {a.get('plan_name') if isinstance(a, dict) else a}")
        if not isinstance(a.get("trade_off"), str) or not a["trade_off"].strip():
            raise ValueError(f"alternative {a['plan_name']} needs a trade_off")
        by_name[a["plan_name"]] = {"trade_off": a["trade_off"].strip(),
                                   "prefer_if": str(a.get("prefer_if", "")).strip()}
    out["alternatives"] = by_name
    return out


_NUM_RE = re.compile(r"\d[\d,]*\.?\d*")


def _numbers(text: str) -> set[float]:
    found = set()
    for m in _NUM_RE.findall(text):
        try:
            found.add(float(m.rstrip(".,").replace(",", "")))
        except ValueError:
            pass
    return found


def find_unverified_numbers(narrative: dict[str, Any], facts: dict[str, Any]) -> list[str]:
    """Numbers the LLM wrote that are not in the facts (small counts <= 20 are always allowed)."""
    allowed = _numbers(json.dumps(facts)) | set(range(0, 21))
    text = " ".join([narrative["summary"], narrative["reviewer_note"], *narrative["why_chosen"], *narrative["risks"],
                     *(f"{v['trade_off']} {v['prefer_if']}" for v in narrative["alternatives"].values())])
    return sorted({m.rstrip(".,") for m in _NUM_RE.findall(text)
                   if float(m.rstrip(".,").replace(",", "")) not in allowed})


# ----------------------------------------------------------------------
# 3. Fallback (no LLM): same shape, plain template
# ----------------------------------------------------------------------
def fallback_narrative(facts: dict[str, Any]) -> dict[str, Any]:
    cm = facts["chosen_metrics"]
    summary = (f"For {facts['material_id']} under the '{facts['strategy']}' strategy, the system recommends "
               f"{facts['chosen_plan']}: total penalty USD {cm['total_penalty_usd']:,}, {cm['late_orders']} late orders, "
               f"{cm['unserved_orders']} not fully served.")
    why = [f"It has the best weighted score ({facts['chosen_score']}, lower is better).",
           f"Penalty USD {cm['total_penalty_usd']:,} and lost profit USD {cm['lost_profit_usd']:,}."]
    alts = {}
    for a in facts["alternatives"]:
        d = a["diff_vs_chosen"]
        alts[a["plan_name"]] = {
            "trade_off": (f"Penalty is USD {d['total_penalty_usd']:+,} and lost profit USD {d['lost_profit_usd']:+,} "
                          f"compared with the chosen plan."),
            "prefer_if": "",
        }
    return {"summary": summary, "why_chosen": why, "alternatives": alts,
            "risks": facts["warnings"][:4] or ["No warnings were reported."],
            "reviewer_note": "Check the warnings and the orders that are not fully served before approving."}


# ----------------------------------------------------------------------
# 4. Main entry points
# ----------------------------------------------------------------------
def _default_llm() -> tuple[LlmCall, str]:
    """B's Groq model. Imported lazily so this file also works without B's package on the path."""
    from shared.llm import MODELS, get_llm   # repo root must be on sys.path
    llm = get_llm("large", temperature=0.2)
    return (lambda prompt: str(llm.call([{"role": "user", "content": prompt}]))), MODELS["large"]


def generate_recovery_plan(pkg: dict[str, Any], language: str = "en", llm_call: Optional[LlmCall] = None,
                           model_name: str = "custom", use_llm: bool = True) -> dict[str, Any]:
    facts = build_facts(pkg)
    valid_names = [a["plan_name"] for a in facts["alternatives"]]
    narrative, generated_by, llm_error = None, "fallback_template", None

    if use_llm:
        try:
            if llm_call is None:
                llm_call, model_name = _default_llm()
            prompt, last_err = build_prompt(facts, language), None
            for attempt in range(2):   # one retry if the answer is not valid
                p = prompt if attempt == 0 else (prompt + f"\n\nYour previous answer was rejected: {last_err}. "
                                                          "Return ONLY the corrected JSON object.")
                try:
                    narrative = parse_narrative(llm_call(p), valid_names)
                    generated_by = f"llm:{model_name}"
                    break
                except ValueError as err:
                    last_err = str(err)
            if narrative is None:
                llm_error = f"invalid LLM answer after retry: {last_err}"
        except Exception as err:   # noqa: BLE001  (rate limit, missing key, no network...)
            llm_error = f"{type(err).__name__}: {err}"

    if narrative is None:
        narrative = fallback_narrative(facts)

    alternatives = []
    for a in facts["alternatives"]:
        words = narrative["alternatives"].get(a["plan_name"]) or fallback_narrative(facts)["alternatives"][a["plan_name"]]
        alternatives.append({**a, "trade_off": words["trade_off"], "prefer_if": words["prefer_if"]})

    return {
        "material_id": facts["material_id"],
        "strategy": facts["strategy"],
        "chosen_plan": facts["chosen_plan"],
        "plan_created_at": pkg.get("created_at"),
        "language": language,
        "generated_by": generated_by,          # for the Responsible AI section: say what is AI-written
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "llm_error": llm_error,
        "summary": narrative["summary"],
        "why_chosen": narrative["why_chosen"],
        "key_numbers": facts["chosen_metrics"],
        "actions": build_actions(pkg),         # Python-built: exactly what approving will do
        "alternatives": alternatives,          # numbers = Python, words = LLM
        "risks": narrative["risks"],
        "warnings": facts["warnings"],
        "reviewer_note": narrative["reviewer_note"],
        "unverified_numbers": find_unverified_numbers(narrative, facts) if generated_by.startswith("llm") else [],
    }


def get_or_generate(decision_id: str, pkg: dict[str, Any], language: str = "en", refresh: bool = False,
                    **kwargs) -> dict[str, Any]:
    """Cached per decision: Groq allows only ~8K tokens/minute, so do not call the LLM on every page load."""
    key = f"{decision_id}:{language}"
    if refresh or key not in _CACHE or _CACHE[key]["generated_by"] == "fallback_template":
        _CACHE[key] = generate_recovery_plan(pkg, language, **kwargs)
    return _CACHE[key]


if __name__ == "__main__":
    # run from backend/:  python -m app.services.recovery_plan_service path/to/sample_decision.json [--no-llm] [--ar]
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))   # repo root, so `shared.llm` is importable
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    package = json.loads(Path(args[0] if args else "sample_decision.json").read_text(encoding="utf-8"))
    result = generate_recovery_plan(package, language="ar" if "--ar" in sys.argv else "en",
                                    use_llm="--no-llm" not in sys.argv)
    print(json.dumps(result, ensure_ascii=False, indent=2))
