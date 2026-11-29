"""Production agent: keeps the lines running and delivers orders on time (avoids late penalties)."""
import json
import math
from crewai import Agent, Crew, Task
from crewai.tools import tool
from shared.data import sheet
from shared.llm import get_llm
from shared.schemas import Position
from shared.tools import orders_needing


def _orders_with_lines(material_id: str):
    """Plain Python helper: orders that need this material + their line, capacity and build days."""
    econ = sheet("Product Economics")[["Product ID", "Line ID", "Line Capacity (units/day)"]]
    df = orders_needing(material_id).merge(econ, on="Product ID")
    df["build_days"] = (df["Qty (units)"] / df["Line Capacity (units/day)"]).apply(math.ceil)
    df["latest_start_day"] = df["Due In (days)"] - df["build_days"]
    # urgency order (least slack first): who must start soonest, then who costs most per day late
    return df.sort_values(["latest_start_day", "Penalty per Day Late (USD)"], ascending=[True, False])


# ---------- tools (Python does the math) ----------
@tool("get_orders_by_urgency")
def get_orders_by_urgency(material_id: str) -> str:
    """Orders that need this material, most urgent first (least slack): units of material needed, production line,
    line capacity (units/day), build days, due day, penalty per day late, and the latest day production can start
    and still be on time. A negative latest_start_day means the order will be late no matter what.
    material_id: e.g. "MAT-009"."""
    df = _orders_with_lines(material_id)
    return json.dumps({
        "material_id": material_id,
        "orders": [
            {
                "order_id": r["Order ID"],
                "product": r["Product"],
                "line_id": r["Line ID"],
                "line_capacity_per_day": int(r["Line Capacity (units/day)"]),
                "qty": int(r["Qty (units)"]),
                "units_needed": int(r["units_needed"]),
                "penalty_per_day": int(r["Penalty per Day Late (USD)"]),
                "build_days": int(r["build_days"]),
                "due_in_days": int(r["Due In (days)"]),
                "latest_start_day": int(r["latest_start_day"]),
            }
            for _, r in df.iterrows()
        ],
    })


@tool("estimate_delay")
def estimate_delay(material_id: str) -> str:
    """Cost of waiting. For every order that needs this material: the total late penalty (USD) if production
    starts on each day in start_days (day 0 = today, the other days = when incoming shipments arrive).
    Example: "penalty_if_start_on": [0, 8000, 20000] means 0 if it starts today, 8000 if it waits until the 2nd day, etc.
    material_id: e.g. "MAT-009"."""
    df = _orders_with_lines(material_id)
    shp = sheet("Incoming Shipments")
    start_days = [0] + sorted(int(d) for d in shp[shp["Material ID"] == material_id]["ETA (day)"].unique())
    rows = []
    for _, r in df.iterrows():
        penalties = [
            max(0, start + int(r["build_days"]) - int(r["Due In (days)"])) * int(r["Penalty per Day Late (USD)"])
            for start in start_days
        ]
        rows.append({"order_id": r["Order ID"], "penalty_if_start_on": penalties})
    # compact on purpose: fewer tokens = cheaper and stays under Groq's tokens-per-minute limit
    return json.dumps({"material_id": material_id, "start_days": start_days, "orders": rows})


# ---------- agent ----------
def build_production_agent() -> Agent:
    return Agent(
        role="Production Planner",
        goal=(
            "Deliver as many orders on time as possible and avoid big late penalties by serving the most urgent orders first, "
            "without wasting material on orders that will be late no matter what."
        ),
        backstory=(
            "You have planned the production lines of a Xiaomi electronics factory for 12 years. "
            "You once kept a line idle waiting for parts while a big customer's order missed its date, "
            "and the factory paid a huge penalty and lost the customer. Since then you think in days: "
            "which line must start today, how long each order takes to build, and what every day of waiting costs. "
            "You trust numbers from your tools, never guesses."
        ),
        tools=[get_orders_by_urgency, estimate_delay],
        llm=get_llm("large"),
        max_iter=8,
        max_execution_time=180,
        verbose=True,
    )


# ---------- task: plain text on purpose (the Formatter makes the Position) ----------
def build_production_task(agent: Agent, material_id: str, usable: int) -> Task:
    return Task(
        description=(
            f"A shortage of material {material_id} has been detected. Only {usable} units can be used now.\n"
            "1. Use your tools to see the orders by urgency (lines, build days) and how much each order costs if it waits.\n"
            "2. Propose how to split the usable units across the orders so that the late penalties are as small as possible.\n"
            f"   The total units you allocate must not be more than {usable}. Use all of them unless you explain why you keep some.\n"
            "3. Do not waste material on an order that will be late no matter what, unless its penalty is very high.\n"
            "4. Use only order IDs returned by get_orders_by_urgency. Orders you cannot serve get 0 units.\n"
            "5. Do not propose supplier orders. That is the Supplier agent's job.\n"
            "6. Give your reasoning from a production point of view (lines, build days, penalties), and list your red lines.\n"
            "7. Write your final answer as plain text, NOT JSON, with ALL of these parts:\n"
            "   Material: ...\n   Allocation: one line per order 'ORD-xxx: units'\n"
            "   Reasoning: 2-4 sentences\n   Red lines: 1-3 items\n   Confidence: a number from 0 to 1"
        ),
        expected_output="Plain text: material_id, allocation lines 'ORD-xxx: units', reasoning, red lines, confidence.",
        agent=agent,
    )


if __name__ == "__main__":
    from shared.formatter import build_formatter_agent, build_format_task, parse_with_retry
    from shared.tools import check_position

    agent = build_production_agent()
    task = build_production_task(agent, "MAT-009", 17800)
    formatter = build_formatter_agent()
    fmt_task = build_format_task(formatter, task, "production")

    result = Crew(agents=[agent, formatter], tasks=[task, fmt_task]).kickoff()
    position: Position = parse_with_retry(result, formatter, "production")
    print(position.model_dump_json(indent=2))
    print("Total allocated:", sum(line.units for line in position.allocation))
    print("Problems:", check_position(position, "MAT-009", 17800))
