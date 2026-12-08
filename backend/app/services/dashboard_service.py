"""c8: read-only data for the dashboard. Reads B's shared data + A's saved decisions; changes nothing of theirs."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]          # repo root
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from shared.data import sheet                         # noqa: E402

DATA = ROOT / "data"
DECISION_FILES = {"latest": DATA / "sample_decision.json", "replan": DATA / "replan_decision.json"}


def _clean(df):
    return df.astype(object).where(df.notna(), None).to_dict(orient="records")


def inventory_rows() -> list[dict]:
    rows = []
    for r in _clean(sheet("Inventory")):
        short = r["Net Shortage after Incoming"] or 0
        rows.append({
            "material_id": r["Material ID"], "name": r["Material"], "unit": r["Unit"],
            "stock_on_hand": r["Stock On Hand"], "safety_stock": r["Safety Stock"],
            "usable_stock": r["Usable Stock (above safety)"], "open_demand": r["Open Order Demand"],
            "days_of_cover": round(float(r["Days of Cover"]), 1), "shortage": r["Shortage vs Demand"],
            "net_shortage": short, "status": r["Status"],
        })
    return rows


def crisis_events() -> list[dict]:
    return [{"event_id": r["Event ID"], "day": r["Day"], "type": r["Event Type"], "target": r["Target ID"],
             "value": r["Value"], "description": r["Description"],
             "triggers_replan": str(r["Triggers Replanning?"]).strip().upper() == "YES"}
            for r in _clean(sheet("Events"))]


def load_decision(which: str = "latest"):
    path = DECISION_FILES.get(which)
    if path is None or not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def summary() -> dict:
    inv = inventory_rows()
    at_risk = [i for i in inv if i["status"] != "OK"]
    dec = load_decision("latest")
    h = (dec or {}).get("headline", {})
    return {
        "materials_total": len(inv), "materials_at_risk": len(at_risk),
        "critical_events": sum(e["triggers_replan"] for e in crisis_events()),
        "has_decision": dec is not None, "material_id": (dec or {}).get("material_id"),
        "chosen_plan": (dec or {}).get("chosen_plan"),
        "penalty_usd": h.get("total_penalty_usd"), "lost_profit_usd": h.get("lost_profit_usd"),
        "late_orders": h.get("late_orders"), "unserved_orders": h.get("unserved_orders"),
    }
