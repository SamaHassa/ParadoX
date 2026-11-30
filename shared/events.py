"""b9: events change the world. Python applies them to the in-memory data, so every tool,
the scoring ruler and the optimizer all see the same new world. The Excel file is never changed."""
from pathlib import Path

import pandas as pd

from shared.data import DATA_FILE, SHEETS, load_data

WORLD_FILE = Path(__file__).resolve().parent.parent / "data" / "_world_now.xlsx"  # temp copy for the optimizer


def all_events() -> pd.DataFrame:
    return pd.read_excel(DATA_FILE, sheet_name="Events")


def get_event(event_id: str) -> dict:
    ev = all_events()
    row = ev[ev["Event ID"] == event_id]
    if row.empty:
        raise ValueError(f"Unknown event: {event_id}")
    return row.iloc[0].to_dict()


def needs_replan(event: dict) -> bool:
    return str(event["Triggers Replanning?"]).strip().upper() == "YES"


def apply_event(event: dict) -> str:
    """Change the live data. Returns one sentence saying exactly what changed (for the log)."""
    world = load_data()                     # the cached dict itself, NOT a copy: changes are seen everywhere
    kind, target, value = event["Event Type"], event["Target ID"], event["Value"]

    if kind == "supplier_delay":            # shipments from this supplier arrive later
        ships = world["Incoming Shipments"]
        mask = ships["Supplier ID"] == target
        ships.loc[mask, "ETA (day)"] += int(value)
        return f"Shipments from {target} now arrive {int(value)} days later."

    if kind == "shipment_early":
        ships = world["Incoming Shipments"]
        mask = ships["Supplier ID"] == target
        ships.loc[mask, "ETA (day)"] += int(value)        # value is negative
        return f"Shipments from {target} now arrive {abs(int(value))} day(s) earlier."

    if kind == "rush_order":                # a new urgent order for a product
        orders, econ = world["Orders"], world["Product Economics"]
        p = econ[econ["Product ID"] == target].iloc[0]
        new_id = f"ORD-{len(orders) + 1:03d}"
        world["Orders"] = pd.concat([orders, pd.DataFrame([{
            "Order ID": new_id, "Product ID": target, "Product": p["Product"], "Customer": "RetailCo",
            "Qty (units)": int(value), "Due In (days)": 6,
            "Penalty per Day Late (USD)": 8000,
            "Order Profit (USD)": int(value * p["Profit per Unit (USD)"]),
        }])], ignore_index=True)
        return f"New rush order {new_id}: {int(value)} x {target}, due day 6."

    if kind == "quality_reject":            # chips already in stock fail inspection
        inv = world["Inventory"]
        mask = inv["Material ID"] == target
        inv.loc[mask, "Stock On Hand"] -= int(value)
        inv.loc[mask, "Usable Stock (above safety)"] -= int(value)
        return f"{int(value):,} units of {target} rejected: usable stock drops by {int(value):,}."

    if kind == "supplier_outage":           # supplier accepts no new orders
        sup = world["Suppliers"]
        sup.loc[sup["Supplier ID"] == target, "Max Order Qty"] = 0
        return f"{target} is offline: it accepts no new orders."

    if kind == "demand_drop":
        orders = world["Orders"]
        mask = orders["Product ID"] == target
        old_qty = orders.loc[mask, "Qty (units)"]
        new_qty = (old_qty + int(value)).clip(lower=0)
        orders.loc[mask, "Order Profit (USD)"] = (orders.loc[mask, "Order Profit (USD)"] * new_qty / old_qty).astype(int)
        orders.loc[mask, "Qty (units)"] = new_qty
        return f"Orders for {target} cut by {abs(int(value))} units."

    if kind == "price_increase":
        sup = world["Suppliers"]
        mask = sup["Material ID"] == target
        sup.loc[mask, "Unit Price (USD)"] = (sup.loc[mask, "Unit Price (USD)"] * (1 + float(value))).round(2)
        return f"{target} prices up {float(value):.0%} at every supplier."

    return f"Event type '{kind}' has no effect on the data."


def save_world(path: Path = WORLD_FILE) -> Path:
    """Write the changed world to a temp workbook, because Member A's optimizer reads Excel directly."""
    world = load_data()
    with pd.ExcelWriter(path, engine="openpyxl") as xl:
        for name in SHEETS:
            world[name].to_excel(xl, sheet_name=name, index=False)
    return path
