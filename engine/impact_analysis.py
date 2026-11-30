
from pathlib import Path
import networkx as nx
import pandas as pd


def analyze_material_impact(graph_path, material_id):
    graph = nx.read_graphml(graph_path)

    if material_id not in graph:
        print(f"Material {material_id} was not found.")
        return []

    if graph.nodes[material_id].get("node_type") != "material":
        print(f"{material_id} is not a material node.")
        return []

    affected_products = []

    for product_id in graph.successors(material_id):
        product = graph.nodes[product_id]
        edge = graph.edges[material_id, product_id]

        affected_products.append({
            "product_id": product_id,
            "product_name": product.get("name"),
            "required_qty": edge.get("required_qty_per_product_unit"),
            "unit": edge.get("unit")
        })

    return affected_products


def analyze_order_impact(affected_products, workbook_path):
    orders = pd.read_excel(workbook_path, sheet_name="Orders")

    affected_ids = {
        product["product_id"]
        for product in affected_products
    }

    impacted_orders = orders[
        orders["Product ID"].isin(affected_ids)
    ].copy()

    total_units = impacted_orders["Qty (units)"].sum()
    total_profit = impacted_orders["Order Profit (USD)"].sum()

    return impacted_orders, total_units, total_profit

def analyze_production_allocation(workbook_path, material_id, strategy="balanced"):
    orders = pd.read_excel(workbook_path, sheet_name="Orders")
    bom = pd.read_excel(workbook_path, sheet_name="BOM Records")
    economics = pd.read_excel(workbook_path, sheet_name="Product Economics")
    inventory = pd.read_excel(workbook_path, sheet_name="Inventory")
    strategies = pd.read_excel(workbook_path, sheet_name="Strategy Weights")

    # Get available material without consuming safety stock
    material = inventory[inventory["Material ID"] == material_id]

    if material.empty:
        raise ValueError(f"{material_id} not found in Inventory")

    remaining_stock = int(material.iloc[0]["Usable Stock (above safety)"])

    # Get strategy weights
    selected_strategy = strategies[strategies["Strategy"] == strategy]

    if selected_strategy.empty:
        raise ValueError(f"Strategy {strategy} not found")

    delay_weight = float(selected_strategy.iloc[0]["Weight: Delay"])
    profit_weight = float(selected_strategy.iloc[0]["Weight: Cost"])

    # Get material requirements per product
    requirements = bom[bom["Material ID"] == material_id][
        ["Product ID", "Required Qty per Product Unit"]
    ]

    # Combine orders, requirements, and production capacity
    allocation = orders.merge(requirements, on="Product ID")
    allocation = allocation.merge(
        economics[["Product ID", "Line Capacity (units/day)"]],
        on="Product ID"
    )

    # Normalize urgency and profit scores
    max_penalty = allocation["Penalty per Day Late (USD)"].max()
    max_profit = allocation["Order Profit (USD)"].max()

    allocation["priority_score"] = (
        delay_weight * allocation["Penalty per Day Late (USD)"] / max_penalty
        + profit_weight * allocation["Order Profit (USD)"] / max_profit
    )

    # Prioritize high-impact orders
    allocation = allocation.sort_values(
        ["priority_score", "Due In (days)"],
        ascending=[False, True]
    )

    allocated_units = []
    chips_used_list = []

    for _, order in allocation.iterrows():
        required_chips = int(order["Required Qty per Product Unit"])

        capacity_until_due = int(
            order["Line Capacity (units/day)"] * order["Due In (days)"]
        )

        possible_units = remaining_stock // required_chips

        units_to_produce = min(
            int(order["Qty (units)"]),
            capacity_until_due,
            possible_units
        )

        chips_used = units_to_produce * required_chips
        remaining_stock -= chips_used

        allocated_units.append(units_to_produce)
        chips_used_list.append(chips_used)

    allocation["Units Allocated"] = allocated_units
    allocation["Chips Allocated"] = chips_used_list
    allocation["Units Not Covered"] = (
        allocation["Qty (units)"] - allocation["Units Allocated"]
    )

    return allocation, remaining_stock


if __name__ == "__main__":
    project_root = Path(__file__).resolve().parent.parent

    graph_path = (
        project_root
        / "engine"
        / "artifacts"
        / "paradox_x_dependency_graph.graphml"
    )

    workbook_path = (
        project_root
        / "data"
        / "PARADOX_X_Factory_Data.xlsx"
    )

    material_id = "MAT-009"

    # Step 1: Find affected products
    results = analyze_material_impact(graph_path, material_id)

    print(f"\nProducts affected by {material_id}: {len(results)}")

    for product in results:
        print(
            f"- {product['product_id']} | "
            f"{product['product_name']} | "
            f"Required: {product['required_qty']} {product['unit']}"
        )

    # Step 2: Calculate order exposure
    impacted_orders, total_units, total_profit = analyze_order_impact(
        results, workbook_path
    )

    print("\n=== ORDER IMPACT ===")
    print(f"Impacted orders: {len(impacted_orders)}")
    print(f"Total units at risk: {total_units}")
    print(f"Total order profit at risk: ${total_profit:,.2f}")
