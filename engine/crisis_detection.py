
from pathlib import Path

import openpyxl


def detect_inventory_crises(workbook_path: str) -> list[dict]:
    """
    Detect inventory crises using the factory workbook.

    Net shortage after incoming shipments is the authoritative
    shortage measure. Existing AT RISK status is preserved.
    """

    workbook = openpyxl.load_workbook(
        workbook_path,
        read_only=True,
        data_only=True,
    )

    try:
        sheet = workbook["Inventory"]

        rows = sheet.iter_rows(values_only=True)
        headers = next(rows)

        records = []

        for row in rows:
            data = dict(zip(headers, row))

            material_id = data["Material ID"]
            status = str(data["Status"] or "").strip().upper()

            net_shortage = float(
                data["Net Shortage after Incoming"] or 0
            )

            shortage_vs_demand = float(
                data["Shortage vs Demand"] or 0
            )

            if net_shortage > 0 or status == "SHORTAGE":
                crisis_type = "SHORTAGE"

            elif status == "AT RISK":
                crisis_type = "AT_RISK"

            else:
                continue

            records.append({
                "material_id": material_id,
                "material": data["Material"],
                "crisis_type": crisis_type,
                "stock_on_hand": data["Stock On Hand"],
                "open_order_demand": data["Open Order Demand"],
                "shortage_vs_demand": shortage_vs_demand,
                "incoming": data["Incoming (in transit)"],
                "net_shortage": net_shortage,
                "days_of_cover": data["Days of Cover"],
            })

        return records

    finally:
        workbook.close()


def detect_shipment_risks(workbook_path: str) -> list[dict]:
    """Detect shipment delay risks from incoming shipments."""

    workbook = openpyxl.load_workbook(
        workbook_path,
        read_only=True,
        data_only=True,
    )

    try:
        sheet = workbook["Incoming Shipments"]
        rows = sheet.iter_rows(values_only=True)
        headers = next(rows)

        risks = []

        for row in rows:
            data = dict(zip(headers, row))

            status = str(data["Status"] or "").strip().upper()

            # Ignore shipments that are already received or cancelled.
            if status in {"RECEIVED", "CANCELLED"}:
                continue

            delay_risk = float(
                data["Delay Risk (1 - reliability)"] or 0
            )

            if delay_risk >= 0.25:
                risk_level = "HIGH_RISK"
            elif delay_risk >= 0.15:
                risk_level = "MEDIUM_RISK"
            else:
                risk_level = "LOW_RISK"

            if risk_level != "LOW_RISK":
                risks.append({
                    "shipment_id": data["Shipment ID"],
                    "supplier": data["Supplier"],
                    "material_id": data["Material ID"],
                    "quantity": data["Qty"],
                    "eta_days": data["ETA (day)"],
                    "delay_risk": delay_risk,
                    "risk_level": risk_level,
                })

        return risks

    finally:
        workbook.close()


def detect_demand_spikes(workbook_path: str) -> list[dict]:
    """Detect unusual demand increases using weekly order history."""

    workbook = openpyxl.load_workbook(
        workbook_path,
        read_only=True,
        data_only=True,
    )

    try:
        sheet = workbook["Demand History"]
        rows = sheet.iter_rows(values_only=True)
        headers = next(rows)

        product_history = {}

        for row in rows:
            data = dict(zip(headers, row))

            product_id = data["Product ID"]
            week = str(data["Week"])
            quantity = float(data["Units Ordered"] or 0)

            product_history.setdefault(product_id, {})[week] = quantity

        spikes = []

        for product_id, history in product_history.items():
            if "W-1" not in history:
                continue

            previous_weeks = ["W-2", "W-3", "W-4", "W-5"]

            if not all(week in history for week in previous_weeks):
                continue

            baseline = sum(
                history[week] for week in previous_weeks
            ) / len(previous_weeks)

            current_demand = history["W-1"]

            if baseline <= 0:
                continue

            increase_pct = (
                (current_demand - baseline) / baseline
            ) * 100

            if increase_pct >= 30:
                spikes.append({
                    "product_id": product_id,
                    "current_demand": current_demand,
                    "previous_average": round(baseline, 2),
                    "increase_percentage": round(increase_pct, 2),
                    "crisis_type": "DEMAND_SPIKE",
                })

        return spikes

    finally:
        workbook.close()


if __name__ == "__main__":
    project_root = Path(__file__).resolve().parent.parent

    workbook_path = (
        project_root / "data" / "PARADOX_X_Factory_Data.xlsx"
    )

    # 1. Inventory crises
    crises = detect_inventory_crises(str(workbook_path))

    print("\n=== INVENTORY CRISIS REPORT ===")
    for crisis in crises:
        print(crisis)

    print(f"\nTotal inventory crises: {len(crises)}")

    # 2. Shipment risks
    shipment_risks = detect_shipment_risks(str(workbook_path))

    print("\n=== SHIPMENT RISK REPORT ===")
    for risk in shipment_risks:
        print(risk)

    print(f"\nTotal shipment risks: {len(shipment_risks)}")

    # 3. Demand spikes
    demand_spikes = detect_demand_spikes(str(workbook_path))

    print("\n=== DEMAND SPIKE REPORT ===")
    for spike in demand_spikes:
        print(spike)

    print(f"\nTotal demand spikes: {len(demand_spikes)}")

    