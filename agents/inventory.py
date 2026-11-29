"""Inventory agent: measures the shortage, sees who it hurts, and protects the safety stock."""
import json
from crewai import Agent, Crew, Task
from crewai.tools import tool
from shared.data import sheet
from shared.llm import get_llm
from shared.schemas import Position
from shared.tools import make_get_orders, orders_needing
from shared.formatter import build_formatter_agent, build_format_task, parse_with_retry

# ---------- tools (Python does the math) ----------
@tool("get_stock")
def get_stock(material_id: str) -> str:
    """Stock situation of one material: on hand, safety stock, daily usage, days of cover and what is in transit.
    material_id: e.g. "MAT-009"."""
    inv = sheet("Inventory")
    row = inv[inv["Material ID"] == material_id]
    if row.empty:
        return json.dumps({"error": f"Unknown material {material_id}"})
    r = row.iloc[0]
    return json.dumps({
        "material_id": material_id,
        "material": r["Material"],
        "stock_on_hand": float(r["Stock On Hand"]),
        "safety_stock": float(r["Safety Stock"]),
        "usable_now": float(r["Stock On Hand"] - r["Safety Stock"]),
        "daily_usage": float(r["Daily Usage"]),
        "days_of_cover": round(float(r["Days of Cover"]), 1),
        "incoming_in_transit": float(r["Incoming (in transit)"]),
    })


@tool("calc_shortage")
def calc_shortage(material_id: str) -> str:
    """How big the gap is between what open orders need and what we have, before and after incoming shipments.
    material_id: e.g. "MAT-009"."""
    inv = sheet("Inventory")
    r = inv[inv["Material ID"] == material_id].iloc[0]
    needed = int(orders_needing(material_id)["units_needed"].sum())
    on_hand = float(r["Stock On Hand"])
    incoming = float(r["Incoming (in transit)"])
    return json.dumps({
        "material_id": material_id,
        "needed_by_open_orders": needed,
        "on_hand": on_hand,
        "shortage_now": max(0, needed - on_hand),
        "shortage_pct": round(100 * max(0, needed - on_hand) / needed, 1) if needed else 0,
        "incoming_in_transit": incoming,
        "shortage_after_incoming": max(0, needed - on_hand - incoming),
    })


@tool("get_affected_products")
def get_affected_products(material_id: str) -> str:
    """Which products use this material and how many units each product needs (from the BOM / dependency graph).
    material_id: e.g. "MAT-009"."""
    bom = sheet("BOM Records")
    rows = bom[bom["Material ID"] == material_id]
    return json.dumps({
        "material_id": material_id,
        "affected_products": [
            {"product_id": r["Product ID"], "product": r["Product"], "units_per_product": float(r["Required Qty per Product Unit"])}
            for _, r in rows.iterrows()
        ],
    })


# ---------- agent ----------
def build_inventory_agent() -> Agent:
    return Agent(
        role="Inventory Controller",
        goal=(
            "Keep the factory from running out of materials. Measure exactly how big a shortage is, "
            "who it hurts, and never spend the safety stock unless resupply is close."
        ),
        backstory=(
            "You have run the materials warehouse of a Xiaomi electronics factory for 10 years. "
            "You have seen lines stop because someone used the last units on one rush order, "
            "so you are careful and you always protect the safety buffer. You trust numbers from your tools, never guesses."
        ),
        tools=[get_stock, calc_shortage, get_affected_products, make_get_orders("due_date")],
        llm=get_llm("large"),
        max_iter=8,
        max_execution_time=180,
        verbose=True,
    )


# ---------- task: plain text on purpose (no output_pydantic here, the Formatter does that) ----------
def build_inventory_task(agent: Agent, material_id: str) -> Task:
    return Task(
        description=(
            f"A shortage of material {material_id} has been detected.\n"
            "1. Use your tools to measure the stock, the shortage and the orders that need this material.\n"
            "2. Propose how to split ONLY the usable stock (stock on hand minus safety stock) across the orders.\n"
            "   The total units you allocate must not be more than usable_now.\n"
            "3. Use only order IDs returned by get_orders. Orders you cannot serve get 0 units.\n"
            "4. Give your reasoning from an inventory point of view, and list your red lines.\n"
            "5. Do not propose supplier orders. Ordering from suppliers is the Supplier agent's job.\n"
            "6. Write your final answer as plain text, NOT JSON:\n"
            "   material_id, then one line per order 'ORD-xxx: units', then reasoning, red lines, confidence (0-1)."
        ),
        expected_output="Plain text: material_id, allocation lines 'ORD-xxx: units', reasoning, red lines, confidence.",
        agent=agent,
    )


if __name__ == "__main__":
    from shared.formatter import build_formatter_agent, build_format_task
    from shared.tools import check_position

    agent = build_inventory_agent()
    task = build_inventory_task(agent, "MAT-009")
    formatter = build_formatter_agent()
    fmt_task = build_format_task(formatter, task, "inventory")

    result = Crew(agents=[agent, formatter], tasks=[task, fmt_task]).kickoff()
    position: Position = parse_with_retry(result, formatter, "inventory")
    print(position.model_dump_json(indent=2))
    print("Total allocated:", sum(line.units for line in position.allocation))
    print("Problems:", check_position(position, "MAT-009", 17800))
