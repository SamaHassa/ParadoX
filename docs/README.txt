PARADOX X - NetworkX Dependency Graph

What is included:
- build_dependency_graph.py: builds the graph from the Excel workbook.
- paradox_x_dependency_graph.graphml: graph file for NetworkX / Gephi / other graph tools.
- paradox_x_dependency_graph.png: visual overview of material-to-product dependencies.
- PARADOX_X_Synthetic_BOM_Matrix.xlsx: source workbook used by the script.

Graph design:
- 12 material nodes and 18 product nodes.
- Directed edges go from MATERIAL -> PRODUCT.
- Each edge stores Required Qty per Product Unit and its unit.
- 168 product-material dependency edges, sourced from the BOM Records sheet.

Run:
  pip install pandas openpyxl networkx matplotlib
  python build_dependency_graph.py

Example query in Python:
  import networkx as nx
  G = nx.read_graphml("paradox_x_dependency_graph.graphml")
  affected = list(G.successors("MAT-006"))
  print(affected)

Note: This is a synthetic hackathon planning model, not Samsung internal manufacturing data.
