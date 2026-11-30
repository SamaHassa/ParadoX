"""score_plan: one fair ruler to compare any plan (agents or optimizer). Python only, no LLM."""
from pydantic import BaseModel
from shared.data import sheet
from shared.schemas import Position
from shared.tools import orders_needing

HORIZON_DAY = 14  # planning window: an order never fully served counts as late until this day


class OrderOutcome(BaseModel):
    order_id: str
    due_day: int
    chips_needed: int
    chips_now: int
    finish_day: int | None   # None = never fully served
    days_late: int
    penalty_usd: int


class PlanScore(BaseModel):
    plan_name: str
    profit_served_usd: int
    lost_profit_usd: int
    supplier_cost_usd: int
    total_penalty_usd: int
    late_orders: int
    unserved_orders: int
    safety_stock_ok: bool
    delay_badness: int    # = total_penalty_usd
    cost_badness: int     # = lost_profit_usd + supplier_cost_usd
    orders: list[OrderOutcome]


def _arrivals(material_id: str, position: Position) -> list[list[int]]:
    """Every future batch of chips as [day, qty], earliest first."""
    ships = sheet("Incoming Shipments")
    ships = ships[(ships["Material ID"] == material_id)
                  & (ships["Status"].str.lower() != "received")]
    batches = [[int(r["ETA (day)"]), int(r["Qty"])] for _, r in ships.iterrows()]

    sup = sheet("Suppliers").set_index("Supplier ID")
    for action in position.supplier_actions:
        if action.qty > 0 and action.supplier_id in sup.index:
            qty = min(action.qty, int(sup.loc[action.supplier_id, "Max Order Qty"]))  # 0 if the supplier is offline
            if qty > 0:
                batches.append([int(sup.loc[action.supplier_id, "Lead Time (days)"]), qty])

    return sorted(batches)


def _supplier_cost(position: Position) -> int:
    """Fix 2: new chips are not free. qty x unit price for every new supplier order."""
    sup = sheet("Suppliers").set_index("Supplier ID")
    return int(sum(min(a.qty, int(sup.loc[a.supplier_id, "Max Order Qty"])) * float(sup.loc[a.supplier_id, "Unit Price (USD)"])
                   for a in position.supplier_actions if a.supplier_id in sup.index))


def score_plan(position: Position, plan_name: str) -> PlanScore:
    material_id = position.material_id
    orders = orders_needing(material_id).sort_values("Due In (days)")
    now = {line.order_id: line.units for line in position.allocation}

    usable = int(sheet("Inventory").set_index("Material ID").loc[material_id, "Usable Stock (above safety)"])
    safety_ok = sum(now.values()) <= usable

    batches = _arrivals(material_id, position)
    outcomes = []
    profit_served = lost_profit = 0

    for _, r in orders.iterrows():
        need = int(r["units_needed"])
        got_now = min(now.get(r["Order ID"], 0), need)
        missing = need - got_now
        finish_day = 0

        for batch in batches:
            if missing == 0:
                break
            take = min(missing, batch[1])
            if take > 0:
                batch[1] -= take
                missing -= take
                finish_day = batch[0]

        if missing > 0:
            finish_day = None

        due = int(r["Due In (days)"])
        # Fix 1: never served is NOT free. It is late at least until the end of the planning window.
        end_day = finish_day if finish_day is not None else HORIZON_DAY
        days_late = max(0, end_day - due)
        penalty = days_late * int(r["Penalty per Day Late (USD)"])

        served_share = (need - missing) / need
        profit_served += int(r["Order Profit (USD)"] * served_share)
        lost_profit += int(r["Order Profit (USD)"] * (1 - served_share))

        outcomes.append(OrderOutcome(
            order_id=r["Order ID"], due_day=due, chips_needed=need, chips_now=got_now,
            finish_day=finish_day, days_late=days_late, penalty_usd=penalty,
        ))

    total_penalty = sum(o.penalty_usd for o in outcomes)
    supplier_cost = _supplier_cost(position)
    return PlanScore(
        plan_name=plan_name,
        profit_served_usd=profit_served,
        lost_profit_usd=lost_profit,
        supplier_cost_usd=supplier_cost,
        total_penalty_usd=total_penalty,
        late_orders=sum(1 for o in outcomes if o.days_late > 0),
        unserved_orders=sum(1 for o in outcomes if o.finish_day is None),
        safety_stock_ok=safety_ok,
        delay_badness=total_penalty,
        cost_badness=lost_profit + supplier_cost,
        orders=outcomes,
    )


if __name__ == "__main__":
    import contextlib, io
    from engine.optimizer import optimize_allocation
    from shared.schemas import AllocationLine, SupplierAction

    with contextlib.redirect_stdout(io.StringIO()):
        df = optimize_allocation("MAT-009", "balanced")
    plan = Position(
        agent="optimizer", material_id="MAT-009",
        allocation=[AllocationLine(order_id=r["Order ID"], units=int(r["Material Used"]))
                    for _, r in df.iterrows() if r["Material Used"] > 0],
        reasoning="optimizer test", confidence=1,
    )

    for name, actions in [("optimizer, no new order", []),
                          ("optimizer + ChipRush 10,200", [SupplierAction(supplier_id="SUP-19", qty=10200)])]:
        plan.supplier_actions = actions
        s = score_plan(plan, name)
        print(f"\n=== {s.plan_name} ===")
        print(f"Profit served: ${s.profit_served_usd:,}   Lost: ${s.lost_profit_usd:,}   Supplier cost: ${s.supplier_cost_usd:,}")
        print(f"Penalty: ${s.total_penalty_usd:,}   Late: {s.late_orders}   Unserved: {s.unserved_orders}")
        print(f"Delay badness: ${s.delay_badness:,}   Cost badness: ${s.cost_badness:,}   Safety stock OK: {s.safety_stock_ok}")
