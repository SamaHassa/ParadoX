"""Supplier agent: finds the fastest safe way to get the missing material back."""
import json
from crewai import Agent, Crew, Task
from crewai.tools import tool
from shared.data import sheet
from shared.llm import get_llm
from shared.schemas import Position
from shared.tools import orders_needing


def gap_after_incoming(material_id: str) -> int:
    """Units still missing after stock on hand and all incoming shipments (plain Python helper, not a tool)."""
    inv = sheet("Inventory")
    r = inv[inv["Material ID"] == material_id].iloc[0]
    needed = int(orders_needing(material_id)["units_needed"].sum())
    return int(max(0, needed - r["Stock On Hand"] - r["Incoming (in transit)"]))


# ---------- tools (Python does the math) ----------
@tool("get_suppliers")
def get_suppliers(material_id: str) -> str:
    """All suppliers that sell this material: lead time (days), reliability (0-1), unit price (USD) and max order qty.
    material_id: e.g. "MAT-009"."""
    sup = sheet("Suppliers")
    rows = sup[sup["Material ID"] == material_id]
    if rows.empty:
        return json.dumps({"error": f"No suppliers for {material_id}"})
    return json.dumps({
        "material_id": material_id,
        "suppliers": [
            {
                "supplier_id": r["Supplier ID"],
                "supplier": r["Supplier"],
                "country": r["Country"],
                "lead_time_days": int(r["Lead Time (days)"]),
                "reliability": float(r["Reliability (0-1)"]),
                "unit_price": float(r["Unit Price (USD)"]),
                "max_order_qty": int(r["Max Order Qty"]),
            }
            for _, r in rows.iterrows()
        ],
    })


@tool("get_incoming")
def get_incoming(material_id: str) -> str:
    """Shipments of this material already on the way: quantity, ETA day, status and delay risk.
    material_id: e.g. "MAT-009"."""
    shp = sheet("Incoming Shipments")
    rows = shp[shp["Material ID"] == material_id].sort_values("ETA (day)")
    return json.dumps({
        "material_id": material_id,
        "total_incoming": int(rows["Qty"].sum()),
        "shipments": [
            {
                "shipment_id": r["Shipment ID"],
                "supplier_id": r["Supplier ID"],
                "qty": int(r["Qty"]),
                "eta_day": int(r["ETA (day)"]),
                "status": r["Status"],
                "delay_risk": float(r["Delay Risk (1 - reliability)"]),
            }
            for _, r in rows.iterrows()
        ],
    })


@tool("compare_suppliers")
def compare_suppliers(material_id: str) -> str:
    """For the units still missing after incoming shipments (the gap), compare every supplier:
    arrival day, total cost, expected good units (qty x reliability) and whether it can cover the whole gap alone.
    material_id: e.g. "MAT-009"."""
    gap = gap_after_incoming(material_id)
    sup = sheet("Suppliers")
    rows = sup[sup["Material ID"] == material_id]
    options = []
    for _, r in rows.iterrows():
        qty = min(gap, int(r["Max Order Qty"]))
        options.append({
            "supplier_id": r["Supplier ID"],
            "supplier": r["Supplier"],
            "qty_if_ordered": qty,
            "arrival_day": int(r["Lead Time (days)"]),
            "total_cost": round(qty * float(r["Unit Price (USD)"]), 2),
            "expected_good_units": int(qty * float(r["Reliability (0-1)"])),
            "covers_full_gap": qty >= gap,
        })
    options.sort(key=lambda o: o["arrival_day"])
    return json.dumps({"material_id": material_id, "gap_after_incoming": gap, "options": options})


# ---------- agent ----------
def build_supplier_agent() -> Agent:
    return Agent(
        role="Procurement Manager",
        goal=(
            "Get the missing material back into the factory as fast as possible, "
            "but never bet the whole gap on a supplier that is likely to fail."
        ),
        backstory=(
            "You have managed chip and component purchasing for a Xiaomi electronics factory for 8 years. "
            "Once you rushed a whole order to the fastest, cheapest supplier and a third of it failed inspection, "
            "so the line stopped anyway. Since then you move fast, but you check reliability and you are not afraid "
            "to split an order across suppliers to reduce risk. You trust numbers from your tools, never guesses."
        ),
        tools=[get_suppliers, get_incoming, compare_suppliers],
        llm=get_llm("groq"),
        max_iter=8,
        max_execution_time=180,
        verbose=True,
    )


# ---------- task: plain text on purpose (the Formatter makes the Position) ----------
def build_supplier_task(agent: Agent, material_id: str) -> Task:
    return Task(
        description=(
            f"A shortage of material {material_id} has been detected.\n"
            "1. Use your tools to see the suppliers, the shipments already on the way, and the gap still missing.\n"
            "2. Decide which supplier(s) to order from now and how many units from each, to close the gap.\n"
            "   You may split the order across suppliers to reduce risk. Never order more than a supplier's max_order_qty.\n"
            "3. Use only supplier IDs returned by get_suppliers.\n"
            "4. Do not split the current stock across orders. That is the Inventory agent's job, so your allocation is empty.\n"
            "5. Speed is your main concern: say on which day the material arrives. Cost is the Finance agent's concern, not yours.\n"
            "6. Give your reasoning from a supply point of view (speed vs reliability vs cost), and list your red lines.\n"
            "7. Write your final answer as plain text, NOT JSON:\n"
            "   material_id, then one line per supplier order 'SUP-xx: qty', then reasoning, red lines, confidence (0-1)."
        ),
        expected_output="Plain text: material_id, supplier order lines 'SUP-xx: qty', reasoning, red lines, confidence.",
        agent=agent,
    )

def check_supplier_actions(position, material_id: str) -> list[str]:
    """Return a list of problems. Empty list = OK."""
    problems = []
    sup = sheet("Suppliers")
    rows = sup[sup["Material ID"] == material_id]
    max_qty = dict(zip(rows["Supplier ID"], rows["Max Order Qty"]))
    # max_qty looks like: {"SUP-18": 62700, "SUP-19": 18300, "SUP-20": 31400}

    for action in position.supplier_actions:
        # check 1: is this a real supplier of this material?
        if action.supplier_id not in max_qty:
            problems.append(f"Unknown supplier {action.supplier_id}")
        # check 2: not more than this supplier can deliver
        elif action.qty > max_qty[action.supplier_id]:
            problems.append(f"{action.supplier_id}: ordered {action.qty} but max is {max_qty[action.supplier_id]}")

    return problems


if __name__ == "__main__":
    from shared.formatter import build_formatter_agent, build_format_task, parse_position

    agent = build_supplier_agent()
    task = build_supplier_task(agent, "MAT-009")
    formatter = build_formatter_agent()
    fmt_task = build_format_task(formatter, task, "supplier")

    result = Crew(agents=[agent, formatter], tasks=[task, fmt_task]).kickoff()
    position: Position = parse_position(result.raw)  # Formatter's JSON text -> Position (Python)
    print(position.model_dump_json(indent=2))
    print("Gap was:", gap_after_incoming("MAT-009"))
    print("Total ordered:", sum(a.qty for a in position.supplier_actions))
    print("Problems:", check_supplier_actions(position, "MAT-009"))
