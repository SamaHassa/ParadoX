"""Build PARADOX X's product-material dependency graph from the BOM workbook."""
from pathlib import Path
import pandas as pd
import networkx as nx
import matplotlib.pyplot as plt

BASE_DIR = Path(__file__).resolve().parent
WORKBOOK = BASE_DIR.parent / "data" / "PARADOX_X_Factory_Data.xlsx"
OUTPUT_GRAPH = BASE_DIR / "paradox_x_dependency_graph.graphml"
OUTPUT_IMAGE = BASE_DIR / "paradox_x_dependency_graph.png"

# Use normalized BOM records as the single source of truth.
bom = pd.read_excel(WORKBOOK, sheet_name="BOM Records")
required = {
    "Product ID", "Product", "Category", "Material ID", "Material",
    "Unit", "Required Qty per Product Unit"
}
missing = required - set(bom.columns)
if missing:
    raise ValueError(f"Missing required BOM columns: {sorted(missing)}")

bom = bom.dropna(subset=["Product ID", "Material ID"])
bom["Required Qty per Product Unit"] = pd.to_numeric(
    bom["Required Qty per Product Unit"], errors="raise"
)
if (bom["Required Qty per Product Unit"] <= 0).any():
    raise ValueError("BOM contains zero or negative quantities; review before graph creation.")
if bom.duplicated(["Product ID", "Material ID"]).any():
    raise ValueError("Duplicate product-material pairs found in BOM Records.")

# Direction: material -> product, so a material disruption can be traced to products.
G = nx.DiGraph(name="PARADOX X Product-Material Dependency Graph")

for _, row in bom[["Material ID", "Material", "Unit"]].drop_duplicates().iterrows():
    G.add_node(
        row["Material ID"], node_type="material", name=row["Material"], unit=row["Unit"]
    )

for _, row in bom[["Product ID", "Product", "Category"]].drop_duplicates().iterrows():
    G.add_node(
        row["Product ID"], node_type="product", name=row["Product"], category=row["Category"]
    )

for _, row in bom.iterrows():
    G.add_edge(
        row["Material ID"], row["Product ID"],
        required_qty_per_product_unit=float(row["Required Qty per Product Unit"]),
        unit=row["Unit"]
    )

# Save a portable graph file for later use by the simulation/backend.
nx.write_graphml(G, OUTPUT_GRAPH)

# Draw a readable two-column bipartite view.
materials = sorted(n for n, d in G.nodes(data=True) if d["node_type"] == "material")
products = sorted(n for n, d in G.nodes(data=True) if d["node_type"] == "product")
pos = {}
for i, node in enumerate(materials):
    pos[node] = (0, len(materials) - i)
for i, node in enumerate(products):
    pos[node] = (1, len(products) - i)

fig, ax = plt.subplots(figsize=(18, 12))
nx.draw_networkx_edges(G, pos, ax=ax, arrows=True, arrowsize=8, width=0.8, alpha=0.25)
nx.draw_networkx_nodes(G, pos, nodelist=materials, node_color="#4C91D8", node_size=1500, ax=ax)
nx.draw_networkx_nodes(G, pos, nodelist=products, node_color="#54A879", node_size=1150, ax=ax)
labels = {n: f"{n}\n{G.nodes[n]['name']}" for n in G.nodes}
nx.draw_networkx_labels(G, pos, labels=labels, font_size=7, ax=ax)
ax.text(0, len(materials) + 0.25, "MATERIALS", ha="center", fontsize=13, weight="bold")
ax.text(1, len(products) + 0.25, "PRODUCTS", ha="center", fontsize=13, weight="bold")
ax.set_title("PARADOX X — Product-Material Dependency Graph\nArrow: material is required to manufacture product", fontsize=15)
ax.axis("off")
fig.tight_layout()
fig.savefig(OUTPUT_IMAGE, dpi=180, bbox_inches="tight")

print(f"Nodes: {G.number_of_nodes()} ({len(materials)} materials + {len(products)} products)")
print(f"Edges: {G.number_of_edges()} product-material dependencies")
print("Most shared materials:")
for material in sorted(materials, key=lambda n: G.out_degree(n), reverse=True)[:5]:
    print(f"  {material} — {G.nodes[material]['name']}: affects {G.out_degree(material)} products")
print(f"Saved graph: {OUTPUT_GRAPH}")
print(f"Saved image: {OUTPUT_IMAGE}")

# Example query: products affected by a shortage of MAT-006.
example_material = "MAT-006"
if example_material in G:
    affected = [G.nodes[n]["name"] for n in G.successors(example_material)]
    print(f"\nProducts affected by {example_material}: {len(affected)}")
    for name in affected:
        print(f"  - {name}")
