from pathlib import Path
import json

import networkx as nx
from fastapi import APIRouter, HTTPException

from engine.impact_analysis import (
    analyze_material_impact,
    analyze_order_impact,
)

router = APIRouter()

PROJECT_ROOT = Path(__file__).resolve().parents[5]
GRAPH_PATH = (
    PROJECT_ROOT
    / "engine"
    / "artifacts"
    / "paradox_x_dependency_graph.graphml"
)
WORKBOOK_PATH = (
    PROJECT_ROOT
    / "data"
    / "PARADOX_X_Factory_Data.xlsx"
)


def load_graph():
    if not GRAPH_PATH.exists():
        raise HTTPException(
            status_code=500,
            detail="Dependency graph file not found",
        )

    return nx.read_graphml(GRAPH_PATH)


@router.get("/")
async def get_dependency_graph():
    graph = load_graph()

    nodes = [
        {
            "id": node_id,
            "type": data.get("node_type"),
            "name": data.get("name"),
            "unit": data.get("unit"),
            "category": data.get("category"),
        }
        for node_id, data in graph.nodes(data=True)
    ]

    edges = [
        {
            "source": source,
            "target": target,
            "required_qty": data.get("required_qty_per_product_unit"),
            "unit": data.get("unit"),
        }
        for source, target, data in graph.edges(data=True)
    ]

    return {
        "status": "success",
        "summary": {
            "total_nodes": graph.number_of_nodes(),
            "total_edges": graph.number_of_edges(),
            "materials": sum(
                1 for _, data in graph.nodes(data=True)
                if data.get("node_type") == "material"
            ),
            "products": sum(
                1 for _, data in graph.nodes(data=True)
                if data.get("node_type") == "product"
            ),
        },
        "nodes": nodes,
        "edges": edges,
    }


@router.get("/{material_id}/impact")
async def get_material_impact(material_id: str):
    graph = load_graph()

    if material_id not in graph:
        raise HTTPException(
            status_code=404,
            detail=f"Material {material_id} was not found",
        )

    if graph.nodes[material_id].get("node_type") != "material":
        raise HTTPException(
            status_code=400,
            detail=f"{material_id} is not a material node",
        )

    if not WORKBOOK_PATH.exists():
        raise HTTPException(
            status_code=500,
            detail="Factory workbook not found",
        )

    try:
        affected_products = analyze_material_impact(
            GRAPH_PATH,
            material_id,
        )

        impacted_orders, total_units, total_profit = analyze_order_impact(
            affected_products,
            WORKBOOK_PATH,
        )

        return {
            "status": "success",
            "material_id": material_id,
            "affected_products": affected_products,
            "impacted_orders": json.loads(
                impacted_orders.to_json(orient="records")
            ),
            "impact_summary": {
                "affected_products_count": len(affected_products),
                "impacted_orders_count": len(impacted_orders),
                "total_units_at_risk": int(total_units),
                "total_profit_at_risk": float(total_profit),
            },
        }

    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Impact analysis failed: {str(exc)}",
        ) from exc
