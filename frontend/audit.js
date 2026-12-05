const HEAD = ["Time", "Action", "Reviewer", "Reason"];
const sel = $("material-select");
async function loadAudit(m) {
  store.material = m || null;
  if (!m) { fillTable("audit", HEAD, []); $("audit-count").textContent = "0 entries"; setStatus("audit-msg", "Choose a material to see its audit log."); return; }
  setStatus("audit-msg", "Loading…", "loading");
  try {
    const data = await api(`${API_DEC}/${encodeURIComponent(m)}/audit-log`);
    if (sel.value !== m) return;
    const logs = data.audit_logs || [];
    $("audit-count").textContent = logs.length + (logs.length === 1 ? " entry" : " entries");
    fillTable("audit", HEAD, logs.slice().reverse().map(l => {
      const kind = String(l.action).toLowerCase().startsWith("approv") ? "ok" : (String(l.action).toLowerCase().startsWith("reject") ? "bad" : "");
      return [new Date(l.timestamp).toLocaleString(), h("span", "pill " + kind, l.action), l.reviewer_id, l.reason || "—"];
    }));
    setStatus("audit-msg", logs.length ? "" : "No reviews yet for this material. Approve or reject a decision to create the first entry.");
  } catch (e) { fillTable("audit", HEAD, []); setStatus("audit-msg", "Could not load audit log: " + e.message, "error"); }
}
sel.addEventListener("change", () => loadAudit(sel.value));
fillMaterialSelect(sel, store.material).then(() => loadAudit(sel.value))
  .catch(e => setStatus("audit-msg", "Could not load materials: " + e.message, "error"));
