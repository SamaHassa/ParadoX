
from pathlib import Path
import pandas as pd
from ortools.sat.python import cp_model


ROOT = Path(__file__).resolve().parent.parent
WORKBOOK = ROOT / "data" / "PARADOX_X_Factory_Data.xlsx"


def get_column(df, candidates):
    columns = {
        str(col).strip().lower(): col
        for col in df.columns
    }

    for candidate in candidates:
        key = candidate.strip().lower()
        if key in columns:
            return columns[key]

    raise ValueError(
        f"Missing column. Expected: {candidates}. "
        f"Available: {list(df.columns)}"
    )


def optimize_allocation(
    material_id="MAT-009",
    strategy="balanced",
    workbook_path=WORKBOOK
):
    orders = pd.read_excel(workbook_path, sheet_name="Orders")
    bom = pd.read_excel(workbook_path, sheet_name="BOM Records")
    inventory = pd.read_excel(workbook_path, sheet_name="Inventory")
    weights = pd.read_excel(
        workbook_path, sheet_name="Strategy Weights"
    )

    # Orders
    order_id_col = get_column(orders, ["Order ID"])
    product_col = get_column(orders, ["Product ID"])
    qty_col = get_column(orders, ["Qty (units)"])
    profit_col = get_column(orders, ["Order Profit (USD)"])
    due_col = get_column(orders, ["Due In (days)"])

    # BOM
    bom_material_col = get_column(bom, ["Material ID"])
    bom_product_col = get_column(bom, ["Product ID"])
    bom_qty_col = get_column(
        bom, ["Required Qty per Product Unit"]
    )

    # Inventory
    inv_material_col = get_column(inventory, ["Material ID"])
    stock_col = get_column(inventory, ["Stock On Hand"])
    safety_col = get_column(inventory, ["Safety Stock"])

    # Strategy weights
    strategy_col = get_column(weights, ["Strategy"])
    delay_weight_col = get_column(weights, ["Weight: Delay"])
    cost_weight_col = get_column(weights, ["Weight: Cost"])

    # Available stock above safety stock
    material_rows = inventory[
        inventory[inv_material_col] == material_id
    ]

    if material_rows.empty:
        raise ValueError(f"Material {material_id} not found")

    available = max(
        0,
        int(
            material_rows.iloc[0][stock_col]
            - material_rows.iloc[0][safety_col]
        )
    )

    # Material requirements per product
    material_bom = bom[
        bom[bom_material_col] == material_id
    ]

    material_requirements = dict(
        zip(
            material_bom[bom_product_col],
            material_bom[bom_qty_col]
        )
    )

    # Affected orders
    orders = orders[
        orders[product_col].isin(material_requirements)
    ].copy()

    if orders.empty:
        raise ValueError("No affected orders found")

    # Selected strategy
    selected = weights[
        weights[strategy_col].astype(str).str.lower()
        == strategy.lower()
    ]

    if selected.empty:
        raise ValueError(f"Unknown strategy: {strategy}")

    delay_weight = float(selected.iloc[0][delay_weight_col])
    cost_weight = float(selected.iloc[0][cost_weight_col])

    # CP-SAT optimization model
    model = cp_model.CpModel()

    variables = []
    material_terms = []
    objective_terms = []

    max_profit_per_unit = max(
        1,
        max(
            float(row[profit_col]) / max(1, int(row[qty_col]))
            for _, row in orders.iterrows()
        )
    )

    for index, row in orders.iterrows():
        requested = max(0, int(row[qty_col]))
        product_id = row[product_col]
        required = int(material_requirements[product_id])

        if requested == 0 or required <= 0:
            continue

        allocated = model.new_int_var(
            0, requested, f"allocated_{index}"
        )

        due_days = max(1, int(row[due_col]))
        profit_per_unit = (
            float(row[profit_col]) / max(1, requested)
        )

        urgency_score = 1 / due_days
        profit_score = profit_per_unit / max_profit_per_unit

        score = max(
            1,
            int(
                1000 * (
                    delay_weight * urgency_score
                    + cost_weight * profit_score
                )
            )
        )

        variables.append((row, allocated, required))
        material_terms.append(required * allocated)
        objective_terms.append(score * allocated)

    if not variables:
        raise ValueError("No valid allocation variables")

    model.add(sum(material_terms) <= available)
    model.maximize(sum(objective_terms))

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = 10

    status = solver.solve(model)

    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        print("No feasible solution found.")
        return None

    # Results
    results = []
    total_units = 0
    total_material = 0

    for row, allocated, required in variables:
        allocated_units = solver.value(allocated)
        requested_units = int(row[qty_col])
        used_material = allocated_units * required

        results.append({
            "Order ID": row[order_id_col],
            "Product ID": row[product_col],
            "Requested Units": requested_units,
            "Allocated Units": allocated_units,
            "Material Used": used_material,
            "Unallocated Units": requested_units - allocated_units
        })

        total_units += allocated_units
        total_material += used_material

    result_df = pd.DataFrame(results)

    print("\n=== PARADOX X: OPTIMIZED ALLOCATION ===")
    print(f"Material: {material_id}")
    print(f"Strategy: {strategy}")
    print(f"Available material: {available:,}")
    print(f"Allocated product units: {total_units:,}")
    print(f"Material consumed: {total_material:,}")
    print(f"Remaining material: {available - total_material:,}")
    print(f"Solver status: {solver.status_name(status)}")

    print("\nAllocation by order:")
    print(result_df.to_string(index=False))

    return result_df


if __name__ == "__main__":
    optimize_allocation(
        material_id="MAT-009",
        strategy="balanced"
    )
