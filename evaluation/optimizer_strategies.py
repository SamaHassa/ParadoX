
"""Compare the three OR-Tools strategies (balanced / customer_first / profit_first) on MAT-009.

Run from the repo root:  python -m evaluation.optimizer_strategies
"""
from pathlib import Path
import pandas as pd
from ortools.sat.python import cp_model

REPO = Path(__file__).resolve().parent.parent
WORKBOOK = REPO / "data" / "PARADOX_X_Factory_Data.xlsx"
MATERIAL_ID = "MAT-009"


def evaluate_strategies():
    orders = pd.read_excel(WORKBOOK, sheet_name="Orders")
    bom = pd.read_excel(WORKBOOK, sheet_name="BOM Records")
    inventory = pd.read_excel(WORKBOOK, sheet_name="Inventory")
    strategies = pd.read_excel(WORKBOOK, sheet_name="Strategy Weights")

    # Available material above safety stock
    stock = inventory.loc[
        inventory["Material ID"] == MATERIAL_ID
    ].iloc[0]

    available = int(
        stock["Stock On Hand"] - stock["Safety Stock"]
    )

    # Material requirement for each product
    requirements = bom[
        bom["Material ID"] == MATERIAL_ID
    ][["Product ID", "Required Qty per Product Unit"]]

    data = orders.merge(requirements, on="Product ID")

    qty_col = "Qty (units)"
    profit_col = "Order Profit (USD)"
    due_col = "Due In (days)"
    req_col = "Required Qty per Product Unit"

    data["Profit Per Unit"] = (
        data[profit_col] / data[qty_col]
    )

    max_profit = data["Profit Per Unit"].max()
    results = []

    for _, strategy in strategies.iterrows():
        name = strategy["Strategy"]
        delay_weight = float(strategy["Weight: Delay"])
        cost_weight = float(strategy["Weight: Cost"])

        model = cp_model.CpModel()
        allocated = []

        for i in range(len(data)):
            requested = int(data.iloc[i][qty_col])
            variable = model.NewIntVar(
                0, requested, f"allocated_{i}"
            )
            allocated.append(variable)

        # Material availability constraint
        model.Add(
            sum(
                int(data.iloc[i][req_col]) * allocated[i]
                for i in range(len(data))
            ) <= available
        )

        # Weighted objective
        scores = []

        for i in range(len(data)):
            order = data.iloc[i]

            due = max(1, int(order[due_col]))
            urgency_score = 1 / due
            profit_score = (
                order["Profit Per Unit"] / max_profit
            )

            score = int(
                1000 * (
                    delay_weight * urgency_score
                    + cost_weight * profit_score
                )
            )
            scores.append(score)

        model.Maximize(
            sum(
                scores[i] * allocated[i]
                for i in range(len(allocated))
            )
        )

        solver = cp_model.CpSolver()
        solver.parameters.max_time_in_seconds = 30
        status = solver.Solve(model)

        if status not in (
            cp_model.OPTIMAL,
            cp_model.FEASIBLE
        ):
            print(f"{name}: No solution")
            continue

        units = [
            solver.Value(variable)
            for variable in allocated
        ]

        requested_total = int(data[qty_col].sum())
        fulfilled_total = sum(units)

        # Estimated profit associated with allocated units
        protected_profit = sum(
            units[i] * data.iloc[i]["Profit Per Unit"]
            for i in range(len(units))
        )

        fully_served = 0
        partially_served = 0
        unserved = 0

        for i, allocated_units in enumerate(units):
            requested_units = int(data.iloc[i][qty_col])

            if allocated_units == requested_units:
                fully_served += 1
            elif allocated_units > 0:
                partially_served += 1
            else:
                unserved += 1

        material_used = sum(
            units[i] * int(data.iloc[i][req_col])
            for i in range(len(units))
        )

        results.append({
            "Strategy": name,
            "Solver": solver.StatusName(status),
            "Allocated Units": fulfilled_total,
            "Fulfillment %": round(
                100 * fulfilled_total / requested_total, 2
            ),
            "Protected Profit (USD)": round(
                protected_profit, 2
            ),
            "Fully Served Orders": fully_served,
            "Partially Served Orders": partially_served,
            "Unserved Orders": unserved,
            "Material Used": material_used,
            "Remaining Material": available - material_used,
        })

    report = pd.DataFrame(results)

    print("\n=== PARADOX X: STRATEGY EVALUATION ===")
    print(report.to_string(index=False))

    output = REPO / "evaluation" / "optimizer_strategies.csv"
    output.parent.mkdir(parents=True, exist_ok=True)
    report.to_csv(output, index=False)

    print(f"\nReport saved to: {output}")


if __name__ == "__main__":
    evaluate_strategies()
