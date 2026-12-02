import json
import math
import sys
from pathlib import Path

import pandas as pd

HORIZON_DAYS = 30
RESPECT_SAFETY = True
APPLY_EVENTS = True
RUSH_PENALTY = None

ENGINE_DIR = Path(__file__).resolve().parents[1]          # engine/
REPO = ENGINE_DIR.parent                                  # repo root
DEFAULT_WORKBOOK = REPO / "data" / "PARADOX_X_Factory_Data.xlsx"
OUTPUT_FILE = ENGINE_DIR / "artifacts" / "fcfs_plan.json"  # generated output, next to the other artifacts

def load_data(path):
    x = pd.ExcelFile(path)
    d = {
        "orders": x.parse("Orders"),
        "bom": x.parse("BOM Records"),
        "inv": x.parse("Inventory"),
        "ship": x.parse("Incoming Shipments"),
        "econ": x.parse("Product Economics"),
        "events": x.parse("Events"),
    }
    return d


def build_state(d, apply_events=APPLY_EVENTS, rush_penalty=RUSH_PENALTY):
    econ = d["econ"].set_index("Product ID")

    orders = []
    for _, r in d["orders"].iterrows():
        orders.append({
            "order_id": r["Order ID"], "product_id": r["Product ID"],
            "customer": r["Customer"], "qty": int(r["Qty (units)"]),
            "due_day": int(r["Due In (days)"]),
            "penalty_per_day": float(r["Penalty per Day Late (USD)"]),
            "profit_per_unit": float(econ.loc[r["Product ID"], "Profit per Unit (USD)"]),
            "arrival_day": 0,
        })

    bom = {}
    for _, r in d["bom"].iterrows():
        bom.setdefault(r["Product ID"], {})[r["Material ID"]] = float(r["Required Qty per Product Unit"])

    inv = d["inv"].set_index("Material ID")
    stock = {}
    for m, r in inv.iterrows():
        s = float(r["Stock On Hand"])
        if RESPECT_SAFETY:
            s -= float(r["Safety Stock"])
        stock[m] = max(0.0, s)
    unit_cost = {m: float(r["Std Unit Cost (USD)"]) for m, r in inv.iterrows()}
    cap = {p: int(r["Line Capacity (units/day)"]) for p, r in econ.iterrows()}

    shipments = [{
        "id": r["Shipment ID"], "supplier_id": r["Supplier ID"], "supplier": r["Supplier"],
        "material": r["Material ID"], "qty": float(r["Qty"]), "eta": int(r["ETA (day)"]),
    } for _, r in d["ship"].iterrows()]

    applied = []
    if apply_events:
        ev = d["events"]
        ev = ev[ev["Triggers Replanning?"].astype(str).str.upper() == "YES"]
        for _, e in ev.iterrows():
            t, tgt, val, desc = e["Event Type"], e["Target ID"], e["Value"], str(e["Description"])
            if t == "supplier_delay":          # shipments of that supplier arrive later
                for s in shipments:
                    if s["supplier_id"] == tgt:
                        s["eta"] += int(val)
                applied.append(f'{e["Event ID"]}: {t} {tgt} +{int(val)}d')
            elif t == "rush_order":            # new order arrives on the event day -> goes to the back of the queue
                src = next(o for o in orders if o["product_id"] == tgt)
                orders.append({
                    "order_id": f"ORD-{len(orders) + 1:03d}-RUSH", "product_id": tgt,
                    "customer": src["customer"], "qty": int(val), "due_day": 6,
                    "penalty_per_day": rush_penalty if rush_penalty is not None else src["penalty_per_day"],
                    "profit_per_unit": src["profit_per_unit"], "arrival_day": int(e["Day"]),
                })
                applied.append(f'{e["Event ID"]}: rush order {int(val)} x {tgt} on day {int(e["Day"])}')
            elif t == "quality_reject":        # bad parts are removed from the shipment of the supplier named in the description
                for s in shipments:
                    if s["material"] == tgt and s["supplier"] in desc:
                        s["qty"] = max(0.0, s["qty"] - float(val))
                applied.append(f'{e["Event ID"]}: {t} {tgt} -{int(val)}')
            elif t == "supplier_outage":       # FCFS never re-orders, so this has no effect on the baseline
                applied.append(f'{e["Event ID"]}: {t} {tgt} (no effect: baseline does not re-order)')
    return orders, bom, stock, unit_cost, cap, shipments, applied


def run_fcfs(path, horizon=HORIZON_DAYS, apply_events=APPLY_EVENTS):
    d = load_data(path)
    orders, bom, stock, unit_cost, cap, shipments, applied = build_state(d, apply_events)

    # queue = order of arrival, then Order ID  (this IS the "first come, first served" rule)
    queue = sorted(orders, key=lambda o: (o["arrival_day"], o["order_id"]))
    for o in queue:
        o.update(produced=0, produced_by_due=0, completion_day=None, mat_used={}, daily=[])

    daily_log = []
    for day in range(horizon):
        # shipments arriving today become usable today
        for s in shipments:
            if s["eta"] == day:
                stock[s["material"]] += s["qty"]

        cap_left = dict(cap)
        for o in queue:
            if o["arrival_day"] > day or o["completion_day"] is not None:
                continue
            p, remaining = o["product_id"], o["qty"] - o["produced"]
            by_mat = min(math.floor(stock[m] / r) for m, r in bom[p].items() if r > 0)
            units = int(max(0, min(remaining, cap_left[p], by_mat)))
            if units == 0:
                continue
            for m, r in bom[p].items():
                stock[m] -= units * r
                o["mat_used"][m] = o["mat_used"].get(m, 0.0) + units * r
            cap_left[p] -= units
            o["produced"] += units
            if day + 1 <= o["due_day"]:
                o["produced_by_due"] += units
            o["daily"].append({"day": day, "units": units})
            daily_log.append({"day": day, "order_id": o["order_id"], "units": units})
            if o["produced"] >= o["qty"]:
                o["completion_day"] = day + 1       # finished at the end of this day

    return make_plan(queue, unit_cost, horizon, applied, daily_log, stock)


# ----------------------------------------------------------------------
# 3. Metrics  (agree on these definitions with A & B so c6 compares fairly)
# ----------------------------------------------------------------------
def make_plan(queue, unit_cost, horizon, applied, daily_log, final_stock):
    rows, tot = [], dict(penalty=0.0, lost_profit=0.0, waste=0.0, profit=0.0,
                         qty=0, produced=0, on_time_units=0, late_orders=0,
                         on_time_orders=0, unfinished=0, delay_days=0)
    for o in queue:
        done = o["completion_day"] is not None
        end = o["completion_day"] if done else horizon
        late = max(0, end - o["due_day"])
        penalty = late * o["penalty_per_day"]
        unproduced = o["qty"] - o["produced"]
        lost = unproduced * o["profit_per_unit"]
        # waste = material value consumed by orders that never completed (stranded WIP)
        waste = 0.0 if done else sum(q * unit_cost[m] for m, q in o["mat_used"].items())

        rows.append({
            "order_id": o["order_id"], "product_id": o["product_id"], "customer": o["customer"],
            "qty": o["qty"], "produced": o["produced"], "due_day": o["due_day"],
            "completion_day": o["completion_day"], "delay_days": late,
            "status": "on_time" if done and late == 0 else ("late" if done else "unfinished"),
            "penalty_usd": round(penalty, 2), "lost_profit_usd": round(lost, 2),
            "waste_usd": round(waste, 2),
        })
        tot["penalty"] += penalty; tot["lost_profit"] += lost; tot["waste"] += waste
        tot["profit"] += o["produced"] * o["profit_per_unit"]
        tot["qty"] += o["qty"]; tot["produced"] += o["produced"]
        tot["on_time_units"] += o["produced_by_due"]
        tot["delay_days"] += late
        if done and late == 0: tot["on_time_orders"] += 1
        elif done: tot["late_orders"] += 1
        else: tot["unfinished"] += 1

    n = len(queue)
    metrics = {
        "total_delay_days": tot["delay_days"],
        "avg_delay_days": round(tot["delay_days"] / n, 2),
        "penalty_cost_usd": round(tot["penalty"], 2),
        "lost_profit_usd": round(tot["lost_profit"], 2),
        "total_cost_usd": round(tot["penalty"] + tot["lost_profit"], 2),   # penalty + lost profit
        "waste_usd": round(tot["waste"], 2),
        "profit_earned_usd": round(tot["profit"], 2),
        "units_fulfilment_pct": round(100 * tot["produced"] / tot["qty"], 1),
        "on_time_fulfilment_pct": round(100 * tot["on_time_units"] / tot["qty"], 1),
        "orders_on_time": tot["on_time_orders"], "orders_late": tot["late_orders"],
        "orders_unfinished": tot["unfinished"], "orders_total": n,
    }
    return {
        "strategy": "fcfs_baseline",
        "assumptions": {"horizon_days": horizon, "respect_safety_stock": RESPECT_SAFETY,
                        "queue_order": "arrival_day, then Order ID", "events_applied": applied},
        "metrics": metrics,
        "orders": rows,
        "daily_production": daily_log,
        "final_stock": {m: round(v, 1) for m, v in final_stock.items()},
    }


# ----------------------------------------------------------------------
if __name__ == "__main__":
    path = sys.argv[1] if len(sys.argv) > 1 else str(DEFAULT_WORKBOOK)
    plan = run_fcfs(path)

    print("Events applied:", *plan["assumptions"]["events_applied"], sep="\n  - ")
    print("\n=== FCFS METRICS ===")
    for k, v in plan["metrics"].items():
        print(f"{k:26s} {v}")
    print("\n=== PER ORDER ===")
    print(pd.DataFrame(plan["orders"]).drop(columns=["customer"]).to_string(index=False))

    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        json.dump(plan, f, ensure_ascii=False, indent=2)
    print(f"\nSaved {OUTPUT_FILE}")