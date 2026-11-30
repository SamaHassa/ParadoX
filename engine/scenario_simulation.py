from pathlib import Path
import pandas as pd


def simulate_shipment_delay(workbook_path, material_id, delay_days):
    inventory = pd.read_excel(workbook_path, sheet_name="Inventory")
    shipments = pd.read_excel(workbook_path, sheet_name="Incoming Shipments")
    orders = pd.read_excel(workbook_path, sheet_name="Orders")
    bom = pd.read_excel(workbook_path, sheet_name="BOM Records")

    material = inventory[inventory["Material ID"] == material_id]
    if material.empty:
        raise ValueError(f"Material {material_id} not found")

    stock = material.iloc[0]
    starting_stock = float(stock["Usable Stock (above safety)"])
    daily_usage = float(stock["Daily Usage"])

    pending = shipments[
        (shipments["Material ID"] == material_id)
        & (~shipments["Status"].astype(str).str.lower().isin(["received"]))
    ].copy()

    pending["Simulated ETA"] = (
        pd.to_numeric(pending["ETA (day)"]) + delay_days
    )
    pending["Qty"] = pd.to_numeric(pending["Qty"])

    requirements = bom[
        bom["Material ID"] == material_id
    ][["Product ID", "Required Qty per Product Unit"]]

    affected_orders = orders.merge(requirements, on="Product ID")
    total_demand = (
        affected_orders["Qty (units)"]
        * affected_orders["Required Qty per Product Unit"]
    ).sum()

    total_incoming = pending["Qty"].sum()
    max_day = max(1, int(pending["Simulated ETA"].max())) if not pending.empty else 1

    stock_level = starting_stock
    stockout_day = None
    timeline = []

    for day in range(1, max_day + 1):
        before = stock_level

        if stock_level < daily_usage and stockout_day is None:
            stockout_day = day

        stock_level = max(0, stock_level - daily_usage)

        arrivals = pending.loc[
            pending["Simulated ETA"] == day, "Qty"
        ].sum()

        stock_level += arrivals

        timeline.append({
            "day": day,
            "consumption": daily_usage,
            "arrivals": int(arrivals),
            "ending_stock": round(stock_level, 2)
        })

    final_shortage = max(
        0, total_demand - starting_stock - total_incoming
    )

    return {
        "delay_days": delay_days,
        "starting_stock": starting_stock,
        "daily_usage": daily_usage,
        "first_shipment_day": (
            int(pending["Simulated ETA"].min())
            if not pending.empty else None
        ),
        "stockout_day": stockout_day,
        "total_demand": int(total_demand),
        "total_incoming": int(total_incoming),
        "final_shortage": round(final_shortage, 2),
        "timeline": timeline
    }


if __name__ == "__main__":
    root = Path(__file__).resolve().parent.parent
    workbook = root / "data" / "PARADOX_X_Factory_Data.xlsx"

    print("\n=== PARADOX X: SCENARIO COMPARISON ===")

    for delay in [0, 3, 5]:
        result = simulate_shipment_delay(workbook, "MAT-009", delay)

        print(f"\n--- Shipment delay: {delay} days ---")
        print(f"Starting usable stock: {result['starting_stock']}")
        print(f"Daily usage: {result['daily_usage']}")
        print(f"First shipment arrives: Day {result['first_shipment_day']}")
        print(f"Stockout day: {result['stockout_day']}")
        print(f"Open order demand: {result['total_demand']}")
        print(f"Total incoming shipments: {result['total_incoming']}")
        print(f"Final shortage: {result['final_shortage']}")
        print("Daily timeline:")

        for row in result["timeline"]:
            print(
                f"  Day {row['day']}: "
                f"consumed={row['consumption']}, "
                f"arrivals={row['arrivals']}, "
                f"ending stock={row['ending_stock']}"
            )
