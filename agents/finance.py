"""Finance agent: protects profit by giving scarce material to the orders that earn the most per unit."""
import json
from crewai import Agent, Crew, Task
from crewai.tools import tool
from shared.data import sheet
from shared.llm import get_llm
from shared.schemas import Position
from shared.tools import orders_needing, check_position
from shared.formatter import build_formatter_agent, build_format_task, parse_with_retry


@tool("get_profit_per_chip")
def get_profit_per_chip(material_id: str) -> str:
    """Every order that needs this material, best value first: order profit (USD), units of material needed,
    profit per unit of material (profit / units needed) and penalty per day late.
    When material is scarce, profit per unit is the number that matters most.
    material_id: e.g. "MAT-009"."""
    df = orders_needing(material_id)
    df["profit_per_unit"] = df["Order Profit (USD)"] / df["units_needed"]
    df = df.sort_values("profit_per_unit", ascending=False)
    return json.dumps({
        "material_id": material_id,
        "orders": [
            {
                "order_id": r["Order ID"],
                "product": r["Product"],
                "order_profit": int(r["Order Profit (USD)"]),
                "units_needed": int(r["units_needed"]),
                "profit_per_unit": round(float(r["profit_per_unit"]), 1),
                "penalty_per_day": int(r["Penalty per Day Late (USD)"]),
            }
            for _, r in df.iterrows()
        ],
    })


@tool("get_supplier_costs")
def get_supplier_costs(material_id: str) -> str:
    """What it costs to buy more of this material from each supplier: unit price, and the real cost per GOOD unit
    (unit price / reliability, because some units fail). If an order's profit_per_unit is higher than this cost,
    buying more material for it still makes money.
    material_id: e.g. "MAT-009"."""
    sup = sheet("Suppliers")
    rows = sup[sup["Material ID"] == material_id]
    return json.dumps({
        "material_id": material_id,
        "suppliers": [
            {
                "supplier_id": r["Supplier ID"],
                "supplier": r["Supplier"],
                "unit_price": float(r["Unit Price (USD)"]),
                "reliability": float(r["Reliability (0-1)"]),
                "cost_per_good_unit": round(float(r["Unit Price (USD)"]) / float(r["Reliability (0-1)"]), 2),
                "lead_time_days": int(r["Lead Time (days)"]),
            }
            for _, r in rows.iterrows()
        ],
    })


def build_finance_agent() -> Agent:
    return Agent(
        role="Finance Controller",
        goal=(
            "Get the most profit out of every unit of scarce material by serving the orders that earn the most per unit, "
            "without ignoring late penalties that can wipe that profit out."
        ),
        backstory=(
            "You have been the finance controller of a Xiaomi electronics factory for 12 years. "
            "You once approved shipping a high-profit product that used a lot of material and took a long time, "
            "and because of it the factory lost several smaller orders that needed less work and material and together earned more. "
            "Since then you always check both sides before deciding: how much profit an order makes, and how much material it eats. "
            "You trust numbers from your tools, never guesses."
        ),
        tools=[get_profit_per_chip, get_supplier_costs],
        llm=get_llm("medium"),
        max_iter=8,
        max_execution_time=180,
        verbose=True,
    )


def build_finance_task(agent: Agent, material_id: str, usable: int) -> Task:
    return Task(
        description=(
            f"A shortage of material {material_id} has been detected. Only {usable} units can be used now.\n"
            "1. Use your tools to see the profit per unit of material for every order, and what buying more material costs.\n"
            "2. Propose how to split the usable units across the orders so that the total profit is as high as possible.\n"
            f"   The total units you allocate must not be more than {usable}. Use all of them unless you explain why you keep some.\n"
            "3. Use only order IDs returned by get_profit_per_chip. Orders you cannot serve get 0 units.\n"
            "4. Do not propose supplier orders. That is the Supplier agent's job, but you may say in your reasoning "
            "if buying more material is worth the cost.\n"
            "5. Give your reasoning from a money point of view (profit per unit, penalties, cost), and list your red lines.\n"
            "6. Write your final answer as plain text, NOT JSON, with ALL of these parts:\n"
            "   Material: ...\n   Allocation: one line per order 'ORD-xxx: units'\n"
            "   Reasoning: 2-4 sentences\n   Red lines: 1-3 items\n   Confidence: a number from 0 to 1"
        ),
        expected_output="Plain text: material, allocation lines 'ORD-xxx: units', reasoning, red lines, confidence.",
        agent=agent,
    )


if __name__ == "__main__":
    agent = build_finance_agent()
    task = build_finance_task(agent, "MAT-009", 17800)
    formatter = build_formatter_agent()
    fmt_task = build_format_task(formatter, task, "finance")

    result = Crew(agents=[agent, formatter], tasks=[task, fmt_task]).kickoff()
    position: Position = parse_with_retry(result, formatter, "finance")
    print(position.model_dump_json(indent=2))
    print("Total allocated:", sum(line.units for line in position.allocation))
    print("Problems:", check_position(position, "MAT-009", 17800))
