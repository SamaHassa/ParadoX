let currentDecision = store.decision, decisionBusy = false, editing = false;
const sel = $("material-select");
const reviewDefault = "Select “Generate decision”";

function onMaterialChosen(m) {
  store.material = m || null;
  $("decision-material").textContent = m || "No material selected";
  $("generate-btn").disabled = !m || decisionBusy;
  $("audit-link").href = m ? "audit.html" : "audit.html";
  if (currentDecision && currentDecision.material_id !== m) clearDecision();
}
function clearDecision() {
  currentDecision = null; store.decision = null;
  $("decision-body").hidden = true;
  setStatus("decision-status", "Choose a material, then select “Generate decision” to start the agent negotiation.");
  setStatus("review-status", "");
  $("reason").value = "";
}

const alertMaterial = new URLSearchParams(location.search).get("alert");   // set when opened from an alert

async function generateDecision() {
  const material = sel.value;
  const fromAlert = alertMaterial && alertMaterial === material;
  if (!material || decisionBusy) return;
  decisionBusy = true; $("generate-btn").disabled = true; $("decision-body").hidden = true;
  setStatus("decision-status", `Agents are negotiating over ${material}… this calls the LLM and can take up to a minute.`, "loading");
  try {
    const url = fromAlert ? `${API_ALERTS}/${encodeURIComponent(material)}/start-recovery`
                          : `${API_DEC}/${encodeURIComponent(material)}/generate`;
    const data = await api(url, {
      method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({strategy: $("strategy").value, with_votes: $("with-votes").checked, reuse_round1: false})
    });
    if (sel.value !== material) return;
    currentDecision = data.decision; store.decision = currentDecision;
    renderDecision(currentDecision);
    setStatus("decision-status", `Decision generated for ${material} (strategy: ${currentDecision.strategy}). Review it below, then approve or reject.`);
  } catch (e) {
    setStatus("decision-status", "Could not generate decision: " + e.message, "error");
  } finally {
    decisionBusy = false; $("generate-btn").disabled = !sel.value;
  }
}

function renderDecision(d) {
  editing = false; $("modify-btn").textContent = "Modify"; $("cancel-modify-btn").style.display = "none";
  const hl = d.headline || {};
  const grid = $("headline"); grid.replaceChildren();
  [["Total penalty", money(hl.total_penalty_usd)], ["Late orders", number(hl.late_orders)], ["Unserved orders", number(hl.unserved_orders)],
   ["Profit served", money(hl.profit_served_usd)], ["Lost profit", money(hl.lost_profit_usd)], ["Supplier cost", money(hl.supplier_cost_usd)]]
    .forEach(([label, value]) => {
      const m = h("div", "mini"); m.appendChild(h("span", "", label));
      m.appendChild(h("strong", /profit/i.test(label) ? "profit" : "", value)); grid.appendChild(m);
    });
  $("chosen-plan").textContent = "chosen: " + d.chosen_plan;
  fillTable("ranking", ["Plan", "Score ↓", "Votes"], (d.ranking || []).map(r => [r.plan_name, Number(r.final_score).toFixed(4), String(r.votes)]), [1, 2], true);
  fillTable("allocation", ["Order", "Units"], (d.allocation || []).filter(a => a.units > 0).map(a => [a.order_id, number(a.units)]), [1]);
  fillTable("suppliers", ["Supplier", "Qty"], (d.supplier_actions || []).map(s => [s.supplier_id, number(s.qty)]), [1]);
  const w = $("warnings"); w.replaceChildren();
  (d.warnings || []).forEach(x => w.appendChild(h("div", "pill warn", "⚠ " + x)));
  const chat = $("conversation"); chat.replaceChildren();
  (d.conversation || []).forEach(e => {
    const m = h("div", "msg " + e.speaker), who = h("div", "who");
    who.appendChild(h("span", "", e.speaker + " · " + e.type)); who.appendChild(h("em", "", e.round));
    m.appendChild(who); m.appendChild(h("div", "txt", e.message)); chat.appendChild(m);
  });
  if (!(d.conversation || []).length) chat.appendChild(h("div", "message", "No conversation log returned for this run."));
  setStatus("plan-box", "Select “Explain recovery plan” for a plain-language explanation of this decision.");
  $("plan-box").classList.add("plan"); $("plan-box").removeAttribute("dir");
  $("decision-body").hidden = false;
}

function setEditing(on) {
  if (!on) { if (currentDecision) renderDecision(currentDecision); return; }   // re-render = back to a read-only table
  editing = true; $("modify-btn").textContent = "Save modification"; $("cancel-modify-btn").style.display = "";
  document.querySelectorAll("#allocation tbody tr").forEach(tr => {
    const cell = tr.children[1], input = h("input");
    input.type = "number"; input.min = "0"; input.className = "alloc-input";
    input.value = Number(cell.textContent.replace(/,/g, "")); input.dataset.order = tr.children[0].textContent;
    input.style.cssText = "width:110px;text-align:right";
    cell.replaceChildren(input);
  });
  setStatus("review-status", "Change the units in the allocation table, write a reason, then select “Save modification”. The total cannot be higher than the original.");
}

async function submitReview(action) {
  if (!currentDecision) return;
  const reason = $("reason").value.trim(), reviewer = $("reviewer").value.trim();
  if (!reviewer) return setStatus("review-status", "Reviewer ID is required.", "error");
  if (action === "reject" && !reason) return setStatus("review-status", "A reason is required to reject a decision.", "error");
  if (action === "modify" && !reason) return setStatus("review-status", "A reason is required to modify a decision.", "error");
  let modified = null;
  if (action === "modify") {
    modified = [...document.querySelectorAll("#allocation input.alloc-input")]
      .map(i => ({order_id: i.dataset.order, units: Math.round(Number(i.value))})).filter(x => x.units > 0);
    if (!modified.length) return setStatus("review-status", "Give at least one order more than 0 units.", "error");
  }
  const material = currentDecision.material_id, buttons = ["approve-btn", "modify-btn", "reject-btn"];
  buttons.forEach(id => $(id).disabled = true);
  setStatus("review-status", "Saving review…", "loading");
  try {
    const data = await api(`${API_DEC}/${encodeURIComponent(material)}/review`, {
      method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({action, reviewer_id: reviewer, reason: reason || null, decision_data: currentDecision, modified_allocation: modified})
    });
    if (action === "modify") {                       // the server returns the decision with the new allocation
      currentDecision = data.review.decision_data; store.decision = currentDecision;
      renderDecision(currentDecision);
    }
    setStatus("review-status", "✓ " + data.message + " You can see it in the audit log.", "ok-text");
    $("reason").value = "";
  } catch (e) {
    setStatus("review-status", "Review failed: " + e.message, "error");
  } finally {
    buttons.forEach(id => $(id).disabled = false);
  }
}

async function loadRecoveryPlan() {
  if (!currentDecision) return;
  const material = currentDecision.material_id, lang = $("plan-lang").value;
  $("plan-btn").disabled = true;
  setStatus("plan-box", "Generating explanation…", "loading");
  try {
    const data = await api(`${API_DEC}/${encodeURIComponent(material)}/recovery-plan`, {
      method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({decision_data: currentDecision, language: lang, use_llm: $("use-llm").checked})
    });
    renderPlan(data.recovery_plan, lang);
  } catch (e) {
    setStatus("plan-box", "Could not build recovery plan: " + e.message, "error");
  } finally { $("plan-btn").disabled = false; }
}

function renderPlan(p, lang) {
  const box = $("plan-box");
  box.replaceChildren(); box.className = "plan message"; box.setAttribute("dir", lang === "ar" ? "rtl" : "ltr");
  const list = items => { const ul = h("ul"); (items || []).forEach(x => ul.appendChild(h("li", "", x))); return ul; };
  const llm = String(p.generated_by).startsWith("llm");
  box.appendChild(h("span", "pill " + (llm ? "ok" : "warn"), llm ? "AI-written · " + p.generated_by : "Template explanation (no LLM)"));
  box.appendChild(h("div", "sub", "Summary")); box.appendChild(h("p", "", p.summary));
  box.appendChild(h("div", "sub", "Why this plan")); box.appendChild(list(p.why_chosen));
  box.appendChild(h("div", "sub", "What approving will do")); box.appendChild(list((p.actions || []).map(a => a.detail)));
  box.appendChild(h("div", "sub", "Alternatives"));
  const alts = h("ul"); (p.alternatives || []).forEach(a => alts.appendChild(h("li", "", `${a.plan_name}: ${a.trade_off} ${a.prefer_if}`))); box.appendChild(alts);
  box.appendChild(h("div", "sub", "Risks")); box.appendChild(list(p.risks));
  box.appendChild(h("div", "sub", "Reviewer note")); box.appendChild(h("p", "", p.reviewer_note));
  if (p.llm_error) box.appendChild(h("p", "error", "LLM fallback reason: " + p.llm_error));
  if ((p.unverified_numbers || []).length) box.appendChild(h("p", "error", "Numbers not verified against the data: " + p.unverified_numbers.join(", ")));
}

function showDecisionFor(d, message) {
  currentDecision = d; store.decision = d;
  sel.value = d.material_id; onMaterialChosen(d.material_id);
  currentDecision = d; store.decision = d;
  renderDecision(d); setStatus("decision-status", message);
}

async function loadSavedDecision() {
  try {
    const data = await api(API_DASH + "/decision/latest");
    showDecisionFor(data.decision, `Saved decision for ${data.decision.material_id} (strategy: ${data.decision.strategy}). Review it below, then approve or reject.`);
  } catch (e) { setStatus("decision-status", "Could not load saved decision: " + e.message, "error"); }
}

async function replanOn(eventId, button) {
  if (!currentDecision) return setStatus("decision-status", "Load or generate a decision first, then replan.", "error");
  button.disabled = true;
  setStatus("decision-status", `Replanning after ${eventId}… agents re-open the meeting.`, "loading");
  window.scrollTo({top: 0, behavior: "smooth"});
  try {
    const data = await api(`${API_DASH}/replan/${encodeURIComponent(eventId)}`, {
      method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({fast: true, decision_data: currentDecision})
    });
    showDecisionFor(data.decision, `Replan after ${eventId} finished (replaces run ${data.decision.replanned_from || "—"}). Review the new decision.`);
  } catch (e) { setStatus("decision-status", "Replan failed: " + e.message, "error"); }
  button.disabled = false;
}

async function loadEvents() {
  const ev = await api(API_DASH + "/events");
  const box = $("events"); box.replaceChildren();
  ev.items.forEach(e => {
    const row = h("div", "row"), left = h("span", "", `Day ${e.day} · ${e.event_id} · ${e.description}`), right = h("span", "");
    right.appendChild(h("span", "pill " + (e.triggers_replan ? "warn" : ""), e.triggers_replan ? "triggers replan" : "log only"));
    if (e.triggers_replan && e.day > 0) {
      const b = h("button", "btn small", "Replan"); b.style.marginLeft = "10px";
      b.onclick = () => replanOn(e.event_id, b); right.appendChild(b);
    }
    row.append(left, right); box.appendChild(row);
  });
  $("ev-count").textContent = ev.total + " events";
}

$("generate-btn").addEventListener("click", generateDecision);
$("approve-btn").addEventListener("click", () => submitReview("approve"));
$("reject-btn").addEventListener("click", () => submitReview("reject"));
$("modify-btn").addEventListener("click", () => editing ? submitReview("modify") : (currentDecision && setEditing(true)));
$("cancel-modify-btn").addEventListener("click", () => { setEditing(false); setStatus("review-status", ""); });
$("plan-btn").addEventListener("click", loadRecoveryPlan);
$("saved-btn").addEventListener("click", loadSavedDecision);
sel.addEventListener("change", () => onMaterialChosen(sel.value));

(async function init() {
  try { await fillMaterialSelect(sel, currentDecision ? currentDecision.material_id : store.material); }
  catch (e) { setStatus("decision-status", "Could not load materials: " + e.message, "error"); }
  onMaterialChosen(sel.value);
  if (alertMaterial) {
    sel.value = alertMaterial; onMaterialChosen(alertMaterial);
    if (sel.value === alertMaterial) await generateDecision();   // alert -> agents start right away
  }
  else if (new URLSearchParams(location.search).get("saved")) await loadSavedDecision();
  else if (currentDecision && currentDecision.material_id === sel.value) {
    renderDecision(currentDecision);
    setStatus("decision-status", `Showing your last decision for ${sel.value}. Review it below, then approve or reject.`);
  }
  loadEvents().catch(e => { $("events").textContent = e.message; });
})();
