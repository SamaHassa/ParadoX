"""Shortage alerts: CRITICAL / WARNING / NORMAL for every material (used by the API and the agents)."""
from pathlib import Path

import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parents[1]

WORKBOOK_PATH = (
    PROJECT_ROOT
    / "data"
    / "PARADOX_X_Factory_Data.xlsx"
)


def get_material_alerts(workbook_path=WORKBOOK_PATH):
    """Generate deterministic shortage alerts for all materials."""

    if not workbook_path.exists():
        raise FileNotFoundError(
            f"Factory workbook not found: {workbook_path}"
        )

    inventory = pd.read_excel(
        workbook_path,
        sheet_name="Inventory"
    )

    shipments = pd.read_excel(
        workbook_path,
        sheet_name="Incoming Shipments"
    )

    alerts = []

    for _, material in inventory.iterrows():
        material_id = material["Material ID"]

        usable_stock = float(
            material["Usable Stock (above safety)"]
        )

        open_demand = float(
            material["Open Order Demand"]
        )

        daily_usage = float(
            material["Daily Usage"]
        )

        material_shipments = shipments[
            (shipments["Material ID"] == material_id)
            & (
                shipments["Status"].astype(str).str.lower()
                .isin(["in transit", "confirmed"])
            )
        ]

        incoming_qty = float(material_shipments["Qty"].sum())

        current_gap = max(0, open_demand - usable_stock)

        projected_gap = max(
            0,
            open_demand - usable_stock - incoming_qty
        )

        days_of_cover = (
            usable_stock / daily_usage
            if daily_usage > 0
            else None
        )

        if projected_gap > 0:
            severity = "CRITICAL"
        elif current_gap > 0:
            severity = "WARNING"
        elif days_of_cover is not None and days_of_cover <= 3:
            severity = "WARNING"
        else:
            severity = "NORMAL"

        alerts.append({
            "material_id": material_id,
            "material": material["Material"],
            "unit": material["Unit"],
            "severity": severity,
            "stock_on_hand": float(material["Stock On Hand"]),
            "safety_stock": float(material["Safety Stock"]),
            "usable_stock": usable_stock,
            "open_demand": open_demand,
            "daily_usage": daily_usage,
            "days_of_cover": (
                round(days_of_cover, 2)
                if days_of_cover is not None
                else None
            ),
            "incoming_qty": incoming_qty,
            "current_gap": current_gap,
            "projected_gap": projected_gap,
            "incoming_shipments_count": len(material_shipments),
        })

    priority = {
        "CRITICAL": 0,
        "WARNING": 1,
        "NORMAL": 2,
    }

    alerts.sort(
        key=lambda alert: (
            priority[alert["severity"]],
            -alert["projected_gap"],
        )
    )

    return alerts
