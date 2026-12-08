"""The TOOLS agents can use. Python does the math, the LLM only reads results."""
import json
from crewai.tools import tool
from shared.data import sheet

PRIORITY_RANK = {"launch": 0, "high": 1, "medium": 2, "low": 3}


def orders_needing(material_id: str):
    """All open orders that use this material, with units_needed already calculated."""
    bom = sheet("BOM Records")
    need = bom[bom["Material ID"] == material_id][["Product ID", "Required Qty per Product Unit"]]
    econ = sheet("Product Economics")[["Product ID", "Priority", "Profit per Unit (USD)"]]
    df = sheet("Orders").merge(need, on="Product ID").merge(econ, on="Product ID")
    df["units_needed"] = (df["Qty (units)"] * df["Required Qty per Product Unit"]).round().astype(int)
    return df


def _orders_json(material_id: str, sort_by: str) -> str:
    df = orders_needing(material_id)
    if df.empty:
        return json.dumps({"error": f"No orders use {material_id}"})
    if sort_by == "profit":
        df = df.sort_values("Order Profit (USD)", ascending=False)
    elif sort_by == "priority":
        df = df.assign(rank=df["Priority"].map(PRIORITY_RANK)).sort_values(["rank", "Due In (days)"])
    else:
        df = df.sort_values("Due In (days)")
    rows = [
        {
            "order_id": r["Order ID"],
            "product": r["Product"],
            "priority": r["Priority"],
            "qty": int(r["Qty (units)"]),
            "units_needed": int(r["units_needed"]),
            "due_in_days": int(r["Due In (days)"]),
            "order_profit": int(r["Order Profit (USD)"]),
            "penalty_per_day": int(r["Penalty per Day Late (USD)"]),
        }
        for _, r in df.iterrows()
    ]
    return json.dumps({"material_id": material_id, "sorted_by": sort_by, "orders": rows})


def make_get_orders(sort_by: str):
    """Build a get_orders tool with a fixed sort order: "due_date", "profit" or "priority"."""
    def get_orders(material_id: str) -> str:
        return _orders_json(material_id, sort_by)

    get_orders.__doc__ = (
        f"List the open customer orders that need a material, sorted by {sort_by}, "
        'with how many units of it each order needs. material_id: e.g. "MAT-009".'
    )
    return tool("get_orders")(get_orders)


# ---------- checks (Python, not a tool: the agent never calls this) ----------
def check_position(position, material_id: str, usable: int) -> list[str]:
    """Return a list of problems. Empty list = Position is OK."""
    problems = []
    df = orders_needing(material_id)
    valid_ids = set(df["Order ID"])
    needed = dict(zip(df["Order ID"], df["units_needed"]))

    # check 1: every order_id must be a real order that uses this material
    for line in position.allocation:
        if line.order_id not in valid_ids:
            problems.append(f"Unknown order {line.order_id}")

    # check 2: never give out more than the usable stock
    total = sum(line.units for line in position.allocation)
    if total > usable:
        problems.append(f"Allocated {total} but only {usable} usable")

    # check 3: no order gets more than it needs
    for line in position.allocation:
        if line.order_id in needed and line.units > needed[line.order_id]:
            problems.append(f"{line.order_id} gets {line.units} but needs only {needed[line.order_id]}")

    return problems
