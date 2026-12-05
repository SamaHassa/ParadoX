const svgNS = "http://www.w3.org/2000/svg";
let graphData = null, selectedMaterial = null, impactRequest = 0;

function svgElement(tag, attrs = {}) {
  const el = document.createElementNS(svgNS, tag);
  Object.entries(attrs).forEach(([k, v]) => el.setAttribute(k, v));
  return el;
}

function drawGraph(data, selectedId = null) {
  const svg = $("graph");
  svg.replaceChildren();
  const materials = data.nodes.filter(n => n.type === "material").sort((a, b) => a.id.localeCompare(b.id));
  const products = data.nodes.filter(n => n.type === "product").sort((a, b) => a.id.localeCompare(b.id));
  const pos = new Map();
  materials.forEach((n, i) => pos.set(n.id, {x: 145, y: 65 + i * (625 / Math.max(materials.length - 1, 1))}));
  products.forEach((n, i) => pos.set(n.id, {x: 895, y: 35 + i * (690 / Math.max(products.length - 1, 1))}));

  const related = new Set();
  if (selectedId) data.edges.filter(e => e.source === selectedId).forEach(e => related.add(e.target));

  data.edges.forEach(edge => {
    const a = pos.get(edge.source), b = pos.get(edge.target);
    if (!a || !b) return;
    const active = !selectedId || edge.source === selectedId;
    const path = svgElement("path", {
      d: `M ${a.x + 13} ${a.y} C 390 ${a.y}, 650 ${b.y}, ${b.x - 13} ${b.y}`,
      class: "edge" + (selectedId && active ? " active" : "")
    });
    if (selectedId && !active) path.style.opacity = ".06";
    svg.appendChild(path);
  });

  [...materials, ...products].forEach(node => {
    const p = pos.get(node.id), isM = node.type === "material", isSel = node.id === selectedId;
    const g = svgElement("g", {
      class: "node " + (isM ? "material" : "product") + (isSel ? " selected" : "") + (selectedId && !isSel && !related.has(node.id) ? " dim" : ""),
      tabindex: isM ? "0" : "-1", role: isM ? "button" : "img", "aria-label": node.name + " " + node.id
    });
    g.appendChild(svgElement("circle", {cx: p.x, cy: p.y, r: isM ? 11 : 8}));
    const t = svgElement("text", {x: isM ? p.x + 20 : p.x - 20, y: p.y - 3, "text-anchor": isM ? "start" : "end"});
    t.textContent = node.name || node.id; g.appendChild(t);
    const t2 = svgElement("text", {x: isM ? p.x + 20 : p.x - 20, y: p.y + 10, "text-anchor": isM ? "start" : "end", class: "node-id"});
    t2.textContent = node.id; g.appendChild(t2);
    if (isM) {
      g.addEventListener("click", () => selectMaterial(node.id));
      g.addEventListener("keydown", e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); selectMaterial(node.id); } });
    }
    svg.appendChild(g);
  });
}

function resetImpact() {
  ["affected-products", "impacted-orders", "units-risk", "profit-risk"].forEach(id => $(id).textContent = "—");
  $("product-list").textContent = "Choose a material to run impact analysis.";
  $("product-list").className = "message";
  $("go-decide").hidden = true;
}

async function selectMaterial(materialId) {
  if (!graphData) return;
  selectedMaterial = materialId;
  store.material = materialId;
  $("material-select").value = materialId;
  drawGraph(graphData, materialId);
  const req = ++impactRequest;
  $("product-list").textContent = "Loading impact analysis…";
  $("product-list").className = "message loading";
  ["affected-products", "impacted-orders", "units-risk", "profit-risk"].forEach(id => $(id).textContent = "…");
  try {
    const result = await api(`${API_GRAPH}/${encodeURIComponent(materialId)}/impact`);
    if (req !== impactRequest) return;
    const s = result.impact_summary;
    $("affected-products").textContent = number(s.affected_products_count);
    $("impacted-orders").textContent = number(s.impacted_orders_count);
    $("units-risk").textContent = number(s.total_units_at_risk);
    $("profit-risk").textContent = money(s.total_profit_at_risk);
    const list = $("product-list");
    list.replaceChildren(); list.className = "";
    result.affected_products.forEach(p => {
      const row = h("div", "row");
      row.append(h("span", "", p.product_name || p.product_id), h("span", "", p.required_qty + " " + (p.unit || "")));
      list.appendChild(row);
    });
    $("go-decide").hidden = false;
    $("go-decide").textContent = `Decide what to do about ${materialId}`;
    $("system-info").textContent = `Selected ${materialId}. Impact analysis completed. Data returned by the PARADOX X backend.`;
  } catch (error) {
    if (req !== impactRequest) return;
    resetImpact();
    $("product-list").textContent = error.message;
    $("product-list").className = "message error";
    $("system-info").textContent = "Impact analysis could not be completed.";
  }
}

async function loadGraph() {
  setStatus("graph-message", "Loading dependency graph…", "loading");
  $("material-select").disabled = true;
  try {
    graphData = await fillMaterialSelect($("material-select"), null);
    const d = graphData;
    $("graph-count").textContent = `${number(d.summary.total_nodes)} nodes · ${number(d.summary.total_edges)} edges`;
    $("material-select").disabled = false;
    $("material-select").onchange = () => {
      const v = $("material-select").value;
      if (v) selectMaterial(v);
      else { selectedMaterial = null; store.material = null; drawGraph(graphData); resetImpact(); }
    };
    drawGraph(d);
    setStatus("graph-message", "Graph loaded. Click a material node to explore its product dependencies.");
    $("system-info").textContent = "Connected to the PARADOX X API. Dependency graph is live.";
    if (store.material && d.nodes.some(n => n.id === store.material)) selectMaterial(store.material);
  } catch (error) {
    setStatus("graph-message", error.message, "error");
    $("system-info").textContent = "Could not load graph data. Make sure the PARADOX X backend is running.";
    $("graph-count").textContent = "Unavailable";
  }
}
$("refresh").addEventListener("click", loadGraph);
loadGraph();
