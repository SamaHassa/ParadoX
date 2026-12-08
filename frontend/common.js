/* PARADOX X – shared helpers for all pages */
const $ = id => document.getElementById(id);
const number = v => Number(v || 0).toLocaleString("en-US");
const money = v => "$" + Number(v || 0).toLocaleString("en-US", {maximumFractionDigits: 2});
const API_GRAPH = "/api/v1/graph", API_DEC = "/api/v1/decisions", API_DASH = "/api/v1/dashboard", API_ALERTS = "/api/v1/alerts";

function errMsg(body, fallback) {
  if (!body) return fallback;
  if (body.error && body.error.message) return body.error.message + (body.error.details ? " — " + body.error.details : "");
  if (typeof body.detail === "string") return body.detail;
  if (Array.isArray(body.detail)) return body.detail.map(d => d.msg).join("; ");
  return fallback;
}
async function api(path, options) {
  const res = await fetch(path, options);
  let body = null;
  try { body = await res.json(); } catch (e) { /* non-JSON */ }
  if (!res.ok) throw new Error(errMsg(body, `Request failed (${res.status})`));
  return body;
}
function h(tag, cls, text) {
  const el = document.createElement(tag);
  if (cls) el.className = cls;
  if (text !== undefined && text !== null) el.textContent = text;
  return el;
}
function setStatus(id, text, kind) {
  const el = $(id);
  el.textContent = text;
  el.className = "message" + (kind ? " " + kind : "");
}
function fillTable(id, headers, rows, numCols = [], bestFirst = false) {
  const t = $(id);
  t.replaceChildren();
  const thead = h("thead"), hr = h("tr");
  headers.forEach((x, i) => hr.appendChild(h("th", numCols.includes(i) ? "num" : "", x)));
  thead.appendChild(hr); t.appendChild(thead);
  const tb = h("tbody");
  rows.forEach((r, ri) => {
    const tr = h("tr", bestFirst && ri === 0 ? "best" : "");
    r.forEach((c, i) => {
      const td = h("td", numCols.includes(i) ? "num" : "");
      if (c instanceof Node) td.appendChild(c); else td.textContent = c;
      tr.appendChild(td);
    });
    tb.appendChild(tr);
  });
  if (!rows.length) { const tr = h("tr"), td = h("td", "", "—"); td.colSpan = headers.length; tr.appendChild(td); tb.appendChild(tr); }
  t.appendChild(tb);
}
function statusPill(status) {
  const s = String(status || "").toUpperCase();
  const kind = s === "OK" ? "ok" : (/CRIT|SHORT|OUT|PHANTOM/.test(s) ? "bad" : "warn");
  return h("span", "pill " + kind, status || "—");
}

/* Selected material survives page changes */
const store = {
  get material() { try { return localStorage.getItem("px.material") || null; } catch (e) { return null; } },
  set material(v) { try { v ? localStorage.setItem("px.material", v) : localStorage.removeItem("px.material"); } catch (e) {} },
  get decision() { try { return JSON.parse(sessionStorage.getItem("px.decision")); } catch (e) { return null; } },
  set decision(v) { try { v ? sessionStorage.setItem("px.decision", JSON.stringify(v)) : sessionStorage.removeItem("px.decision"); } catch (e) {} }
};

/* Fill a <select> with materials from the graph API */
async function fillMaterialSelect(select, selected) {
  const data = await api(API_GRAPH + "/");
  select.replaceChildren();
  const ph = h("option", "", "Choose a material…"); ph.value = "";
  select.appendChild(ph);
  data.nodes.filter(n => n.type === "material").sort((a, b) => a.id.localeCompare(b.id)).forEach(n => {
    const o = h("option", "", `${n.id} — ${n.name}`); o.value = n.id; select.appendChild(o);
  });
  if (selected) select.value = selected;
  return data;
}

/* Top navigation bar (same on every page) */
const PAGES = [
  ["index.html", "Overview"],
  ["graph.html", "Dependency graph"],
  ["inventory.html", "Inventory"],
  ["decisions.html", "Decisions"],
  ["audit.html", "Audit log"]
];
function renderHeader() {
  const here = (location.pathname.split("/").pop() || "index.html");
  const host = $("app-header");
  host.className = "topbar";
  host.innerHTML = `<div class="topbar-in">
    <a class="brand" href="index.html" aria-label="PARADOX X home"><img src="logo-mark.svg" alt=""><b>PARADOX <i>X</i></b></a>
    <nav class="nav" aria-label="Main">${PAGES.map(([f, l]) => `<a href="${f}"${f === here ? ' class="active" aria-current="page"' : ""}>${l}</a>`).join("")}</nav>
    <div class="conn"><span class="dot" id="dot"></span><span id="connection">Connecting…</span></div>
  </div>`;
  api(API_DASH + "/summary").then(
    () => { $("dot").className = "dot on"; $("connection").textContent = "API connected"; },
    () => { $("dot").className = "dot off"; $("connection").textContent = "API offline"; });
}
document.addEventListener("DOMContentLoaded", renderHeader);
