"""
Evaluate the chosen Member-C decision package against the FCFS baseline.

Both policies use the same production simulation, workbook, stock above safety stock,
incoming shipments, product capacities, BOM, and 30-day horizon. Events are disabled
because the current allocation optimizer/scoring path does not model them consistently.

The decision package does not contain a production schedule. For the AI policy, planned
orders are prioritized by allocated MAT-009 quantity (largest first), then due date;
remaining orders follow due date / Order ID. Supplier actions are added at supplier lead
time. This assumption is recorded in the output.
"""
from __future__ import annotations

import importlib.util
import json
import math
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent          # evaluation/  (outputs are saved here)
REPO = ROOT.parent                              # repo root
WORKBOOK = REPO / "data" / "PARADOX_X_Factory_Data.xlsx"
FCFS_FILE = REPO / "engine" / "baseline" / "fcfs_strategy.py"
DECISION_FILE = REPO / "data" / "sample_decision.json"
HORIZON_DAYS = 30


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load module: {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def simulate(fcfs, decision=None):
    data = fcfs.load_data(str(WORKBOOK))
    # Use the same no-event scenario for both policies.
    orders, bom, stock, unit_cost, cap, shipments, applied = fcfs.build_state(
        data, apply_events=False
    )

    policy = "fcfs_baseline"
    allocated = {}
    supplier_cost = 0.0
    material_id = None

    if decision:
        policy = f"ai_decision_{decision.get('chosen_plan', 'chosen_plan')}"
        material_id = decision["material_id"]
        allocated = {
            str(line["order_id"]): int(line["units"])
            for line in decision.get("allocation", [])
        }

        suppliers = pd.read_excel(WORKBOOK, sheet_name="Suppliers").set_index("Supplier ID")
        for action in decision.get("supplier_actions", []):
            supplier_id = action["supplier_id"]
            qty = int(action["qty"])
            if qty <= 0:
                continue
            if supplier_id not in suppliers.index:
                raise ValueError(f"Supplier not found: {supplier_id}")
            supplier = suppliers.loc[supplier_id]
            shipments.append({
                "id": f"AI-ORDER-{supplier_id}",
                "supplier_id": supplier_id,
                "supplier": supplier["Supplier"],
                "material": material_id,
                "qty": float(qty),
                "eta": int(supplier["Lead Time (days)"]),
            })
            supplier_cost += qty * float(supplier["Unit Price (USD)"])

    # Determine production order.
    if decision:
        due = {str(o["order_id"]): int(o["due_day"]) for o in orders}
        ai_order_ids = sorted(
            allocated,
            key=lambda oid: (-allocated[oid], due.get(oid, 10**9), oid)
        )
        ai_rank = {oid: i for i, oid in enumerate(ai_order_ids)}
        queue = sorted(
            orders,
            key=lambda o: (
                0 if str(o["order_id"]) in ai_rank else 1,
                ai_rank.get(str(o["order_id"]), 10**9),
                o["arrival_day"], o["order_id"]
            )
        )
    else:
        queue = sorted(orders, key=lambda o: (o["arrival_day"], o["order_id"]))

    for order in queue:
        order.update(
            produced=0, produced_by_due=0, completion_day=None,
            mat_used={}, daily=[]
        )

    daily_log = []
    for day in range(HORIZON_DAYS):
        for shipment in shipments:
            if int(shipment["eta"]) == day:
                stock[shipment["material"]] += shipment["qty"]

        cap_left = dict(cap)
        for order in queue:
            if order["arrival_day"] > day or order["completion_day"] is not None:
                continue

            product = order["product_id"]
            remaining = order["qty"] - order["produced"]
            if remaining <= 0:
                continue

            by_material = min(
                (math.floor(stock[m] / requirement)
                 for m, requirement in bom[product].items() if requirement > 0),
                default=0,
            )
            units = int(max(0, min(remaining, cap_left[product], by_material)))
            if units <= 0:
                continue

            for material, requirement in bom[product].items():
                stock[material] -= units * requirement
                order["mat_used"][material] = (
                    order["mat_used"].get(material, 0.0) + units * requirement
                )

            cap_left[product] -= units
            order["produced"] += units
            if day + 1 <= order["due_day"]:
                order["produced_by_due"] += units
            order["daily"].append({"day": day, "units": units})
            daily_log.append({"day": day, "order_id": order["order_id"], "units": units})

            if order["produced"] >= order["qty"]:
                order["completion_day"] = day + 1

    result = fcfs.make_plan(queue, unit_cost, HORIZON_DAYS, applied, daily_log, stock)
    result["strategy"] = policy
    result["assumptions"]["events_disabled_for_fair_comparison"] = True
    result["assumptions"]["ai_ordering"] = (
        "allocated MAT-009 quantity descending, then due day; non-allocated orders follow due day"
        if decision else "arrival day, then Order ID"
    )
    result["metrics"]["incremental_supplier_cost_usd"] = round(supplier_cost, 2)
    result["metrics"]["total_economic_cost_usd"] = round(
        result["metrics"]["total_cost_usd"] + supplier_cost, 2
    )
    return result


def main():
    for required in (WORKBOOK, FCFS_FILE, DECISION_FILE):
        if not required.exists():
            raise FileNotFoundError(f"Required input missing: {required}")

    fcfs = load_module("fcfs_eval", FCFS_FILE)
    decision = json.loads(DECISION_FILE.read_text(encoding="utf-8"))

    baseline = simulate(fcfs)
    ai = simulate(fcfs, decision)

    summary = pd.DataFrame([
        {"strategy": baseline["strategy"], **baseline["metrics"]},
        {"strategy": ai["strategy"], **ai["metrics"]},
    ])
    summary_path = ROOT / "ai_vs_fcfs_metrics.csv"
    details_path = ROOT / "ai_vs_fcfs_details.json"
    summary.to_csv(summary_path, index=False)

    details = {
        "comparison_scope": {
            "horizon_days": HORIZON_DAYS,
            "events": "disabled for both",
            "production_simulation": "same simulator and same workbook",
            "ai_schedule_assumption": ai["assumptions"]["ai_ordering"],
            "waste_definition": "material value consumed by orders that did not complete",
            "cost_definition": "penalty + lost profit; total economic cost adds incremental supplier purchase cost",
        },
        "baseline": baseline,
        "ai_decision": ai,
        "delta_ai_minus_fcfs": {
            metric: round(ai["metrics"][metric] - baseline["metrics"][metric], 2)
            for metric in [
                "total_delay_days", "avg_delay_days", "total_cost_usd",
                "waste_usd", "profit_earned_usd", "units_fulfilment_pct",
                "on_time_fulfilment_pct", "total_economic_cost_usd"
            ]
        },
    }
    details_path.write_text(json.dumps(details, ensure_ascii=False, indent=2), encoding="utf-8")

    print("\n=== AI decision vs FCFS (shared simulation) ===")
    print(summary.to_string(index=False))
    print("\n=== Delta (AI - FCFS) ===")
    for key, value in details["delta_ai_minus_fcfs"].items():
        print(f"{key:32s} {value}")
    print(f"\nSaved: {summary_path}")
    print(f"Saved detailed results: {details_path}")


if __name__ == "__main__":
    main()