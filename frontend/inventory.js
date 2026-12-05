let items = [];
function render() {
  const only = $("only-risk").checked;
  const rows = items.filter(i => !only || i.status !== "OK");
  fillTable("inv", ["Material", "On hand", "Usable", "Open demand", "Cover (days)", "Status"],
    rows.map(i => [i.material_id + " · " + i.name, number(i.stock_on_hand), number(i.usable_stock), number(i.open_demand), String(i.days_of_cover), statusPill(i.status)]),
    [1, 2, 3, 4]);
  $("inv-count").textContent = `${rows.length} of ${items.length} materials`;
}
$("only-risk").addEventListener("change", render);
api(API_DASH + "/inventory").then(d => { items = d.items; render(); })
  .catch(e => { $("inv-msg").hidden = false; setStatus("inv-msg", "Could not load inventory: " + e.message, "error"); });
