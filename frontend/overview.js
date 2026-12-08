/* Shortage alerts (Member A's monitor) -> "Start recovery" opens the agents' meeting on the Decisions page */
async function loadAlerts() {
  const box = $("alert-banner");
  try {
    const data = await api(API_ALERTS + "/");
    const hot = data.alerts.filter(a => a.severity !== "NORMAL");
    if (!hot.length) { box.hidden = true; return; }
    box.replaceChildren(h("h3", "", `⚠ ${data.summary.critical} critical · ${data.summary.warning} warning shortage alert(s)`));
    hot.forEach(a => {
      const row = h("div", "alert-row"), left = h("div", "txt");
      left.append(h("span", "pill " + (a.severity === "CRITICAL" ? "bad" : "warn"), a.severity), document.createTextNode(
        ` ${a.material_id} · ${a.material}: needs ${number(a.open_demand)} ${a.unit}, usable ${number(a.usable_stock)}, ` +
        `incoming ${number(a.incoming_qty)} → still missing ${number(a.projected_gap)}`));
      const btn = h("a", "btn small primary", "Start recovery");
      btn.href = "decisions.html?alert=" + encodeURIComponent(a.material_id);
      row.append(left, btn); box.appendChild(row);
    });
    box.hidden = false;
  } catch (e) { box.hidden = true; }
}
loadAlerts();

(async function () {
  try {
    const [g, sum, inv] = await Promise.all([api(API_GRAPH + "/"), api(API_DASH + "/summary"), api(API_DASH + "/inventory")]);
    $("s-materials").textContent = number(g.summary.materials);
    $("s-products").textContent = number(g.summary.products);
    $("s-risk").textContent = number(sum.materials_at_risk);
    $("s-events").textContent = number(sum.critical_events);

    const risky = inv.items.filter(i => i.status !== "OK").sort((a, b) => a.days_of_cover - b.days_of_cover).slice(0, 8);
    fillTable("risk-tbl", ["Material", "Cover (days)", "Status"],
      risky.map(i => [i.material_id + " · " + i.name, String(i.days_of_cover), statusPill(i.status)]), [1]);

    const box = $("latest");
    box.replaceChildren();
    if (!sum.has_decision) { box.appendChild(h("div", "message", "No saved decision yet. Generate one on the Decisions page.")); return; }
    [["Material", sum.material_id], ["Chosen plan", sum.chosen_plan], ["Total penalty", money(sum.penalty_usd)],
     ["Lost profit", money(sum.lost_profit_usd)], ["Late orders", number(sum.late_orders)], ["Unserved orders", number(sum.unserved_orders)]]
      .forEach(([k, v]) => { const r = h("div", "row"); r.append(h("span", "", k), h("strong", "", v)); box.appendChild(r); });
    const a = h("a", "btn primary", "Review this decision"); a.href = "decisions.html?saved=1"; a.style.marginTop = "14px";
    box.appendChild(a);
  } catch (e) {
    $("latest").replaceChildren(h("div", "message error", "Could not load data: " + e.message));
  }
})();
