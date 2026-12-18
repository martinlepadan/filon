"use strict";

/* ==========================================================================
   Filon : client
   ========================================================================== */

/** Each step is a hall of the catalogue: its letter prefixes the code of every card in it (A1, A2…). */
const COLUMNS = [
  { id: "nouveau", hall: "A", title: "Nouveau", desc: "Ajouté par la veille" },
  { id: "a_faire", hall: "B", title: "À faire", desc: "Postuler ou écrire" },
  { id: "envoye", hall: "C", title: "Envoyé", desc: "En attente de réponse" },
  { id: "relance", hall: "D", title: "Relancé", desc: "Deuxième message parti" },
  { id: "discussion", hall: "E", title: "En discussion", desc: "Réponse, entretien" },
  { id: "clos", hall: "F", title: "Clos", desc: "Refus, sans suite, écarté, accepté" },
];
const COLUMN_BY_ID = Object.fromEntries(COLUMNS.map((c) => [c.id, c]));
const FOLLOW_UP_DAYS = 10;
const AGENDA_DAYS = 7;
const VIEWS = ["board", "entretiens", "digests", "stats", "profil", "setup"];

const state = {
  data: null,          // server state
  prevVisit: null,     // last visit before this session (for "new" dots)
  kind: "all",
  pay: "all",          // "all", "ok" (at least the threshold), "inconnue"
  query: "",
  showClosed: false,
  layout: ["table", "orgs"].includes(localStorage.getItem("filon-layout")) ? localStorage.getItem("filon-layout") : "kanban",
  sort: localStorage.getItem("filon-sort") || "auto",
  sortDir: 1,
  foldedGroups: new Set(["reserve"]),
  openId: null,
  view: "board",
  digest: null,
  watchOpen: false,    // Veille view: the followed companies instead of a digest
  todayOpen: false,    // the whole list under the route of the day
  codes: {},           // id -> catalogue code (A1…), set by each board render
};

/* ---------- utils ---------- */
const $ = (sel, root = document) => root.querySelector(sel);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
/** French typography: no line break before an en dash. */
const typo = (s) => String(s ?? "").replace(/ – /g, " – ");

function todayISO() { return state.data?.today || new Date().toISOString().slice(0, 10); }
function addDays(iso, n) {
  const d = new Date(iso + "T12:00:00");
  d.setDate(d.getDate() + n);
  return d.toISOString().slice(0, 10);
}
function daysBetween(fromISO, toISO) {
  return Math.round((new Date(toISO + "T12:00:00") - new Date(fromISO + "T12:00:00")) / 86400000);
}
const fmtShort = new Intl.DateTimeFormat("fr-FR", { day: "numeric", month: "short" });
const fmtLong = new Intl.DateTimeFormat("fr-FR", { weekday: "long", day: "numeric", month: "long", year: "numeric" });
const fmtDay = new Intl.DateTimeFormat("fr-FR", { day: "numeric", month: "long", year: "numeric" });
function shortDate(iso) { return iso ? fmtShort.format(new Date(iso + "T12:00:00")) : ""; }
/** « 11 décembre 2026 » for an ISO day; anything else is shown as written, never thrown on. */
function dayLabel(iso) {
  const d = new Date(String(iso || "") + "T12:00:00");
  return /^\d{4}-\d{2}-\d{2}$/.test(String(iso || "")) && !isNaN(d) ? fmtDay.format(d) : String(iso || "");
}
function relative(iso) {
  const n = daysBetween(todayISO(), iso);
  if (n === 0) return "aujourd’hui";
  if (n === 1) return "demain";
  if (n === -1) return "hier";
  if (n < 0) return `en retard de ${-n} j`;
  if (n <= 14) return `dans ${n} j`;
  return `le ${shortDate(iso)}`;
}
function urgency(iso) {
  const n = daysBetween(todayISO(), iso);
  if (n <= 0) return "late";
  if (n <= 3) return "soon";
  return "";
}
const plural = (n, one, many) => `${n} ${n > 1 ? many : one}`;

/** Calls waiting for a pause in typing. flushSaves() runs them at once: Filon's window does before closing. */
const pending = new Set();
function debounce(fn, ms) {
  let t, args;
  const run = () => { clearTimeout(t); pending.delete(run); return fn(...args); };
  return (...a) => { args = a; clearTimeout(t); pending.add(run); t = setTimeout(run, ms); };
}
async function flushSaves() { await Promise.allSettled([...pending].map((run) => run())); }

/* ---------- toast with optional undo ---------- */
let toastTimer;
function toast(msg, undo) {
  const el = $("#toast");
  el.innerHTML = `<span>${esc(msg)}</span>${undo ? '<button type="button">Annuler</button>' : ""}`;
  if (undo) {
    el.querySelector("button").addEventListener("click", async () => {
      el.classList.remove("show");
      try { await undo(); toast("Annulé"); } catch (err) { toast(`Échec de l’annulation : ${err.message}`); }
    }, { once: true });
  }
  el.classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.remove("show"), undo ? 6000 : 2400);
}

async function api(path, body) {
  const opts = body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
  let res;
  try { res = await fetch(path, opts); } catch { throw new Error("serveur injoignable"); }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || `erreur ${res.status}`);
  return data;
}

const icons = {
  clock: '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/></svg>',
  flag: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 21V4m0 0h11l-2 4 2 4H5"/></svg>',
  link: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1"/><path d="M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1"/></svg>',
  ext: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5"/></svg>',
  close: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6 6 18"/></svg>',
  copy: '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="8" y="8" width="12" height="12" rx="2"/><path d="M16 8V5a1 1 0 0 0-1-1H5a1 1 0 0 0-1 1v10a1 1 0 0 0 1 1h3"/></svg>',
  file: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M14 3H7a1 1 0 0 0-1 1v16a1 1 0 0 0 1 1h10a1 1 0 0 0 1-1V7z"/><path d="M14 3v4h4"/></svg>',
  check: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="m5 12.5 4.5 4.5L19 7.5"/></svg>',
  auto: '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="8"/><path d="M12 4a8 8 0 0 1 0 16z" fill="currentColor" stroke="none"/></svg>',
  sun: '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="4"/><path d="M12 2.5v2M12 19.5v2M4.6 4.6l1.4 1.4M18 18l1.4 1.4M2.5 12h2M19.5 12h2M4.6 19.4 6 18M18 6l1.4-1.4"/></svg>',
  moon: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M19.5 14.5A8 8 0 0 1 9.5 4.5a8 8 0 1 0 10 10z"/></svg>',
};

/* ---------- model ---------- */
function entry(id) { return state.data.suivi.items[id] || {}; }
function items() { return state.data.items; }
function itemById(id) { return items().find((i) => i.id === id); }

function isNew(item) {
  if (!state.prevVisit || !item.seen) return false;
  return item.seen >= state.prevVisit.slice(0, 10) && item.status === "nouveau";
}

/** The most pressing dated action of a card: its own next action, or the offer deadline while still open. */
function nextAction(item) {
  if (item.status === "clos") return null;
  const e = entry(item.id);
  const out = [];
  if (e.nextAction?.date) out.push({ date: e.nextAction.date, label: e.nextAction.label || "Prochaine action", kind: "action" });
  if (item.kind === "offre" && item.deadline && ["nouveau", "a_faire"].includes(item.status)) {
    out.push({ date: item.deadline, label: "Date limite", kind: "deadline" });
  }
  out.sort((a, b) => a.date.localeCompare(b.date));
  return out[0] || null;
}

function linkedIds(item) {
  const ids = new Set();
  if (item.orgKey) items().forEach((o) => { if (o.id !== item.id && o.orgKey === item.orgKey) ids.add(o.id); });
  (entry(item.id).links || []).forEach((id) => ids.add(id));
  items().forEach((o) => { if ((entry(o.id).links || []).includes(item.id)) ids.add(o.id); });
  ids.delete(item.id);
  return [...ids].filter(itemById);
}

function orgShort(item) { return item.org.split(/[,(]/)[0].trim(); }
function placeShort(item) { return item.place.split(/[(,]/)[0].trim(); }

/** Remarks (the server already left out ethics and the « pay unknown » line), with readable dates. */
function humanDates(text) {
  return String(text || "").replace(/\b(\d{4}-\d{2}-\d{2})\b/g, (m) => dayLabel(m)).trim();
}

function payOk(item) {
  const min = state.data.reglages?.remuneration_min;
  return item.payMin != null && (!min || item.payMax >= min);
}
function matches(item) {
  if (state.kind !== "all" && item.kind !== state.kind) return false;
  if (state.pay !== "all" && (item.kind !== "offre" || (state.pay === "ok" ? !payOk(item) : item.payMin != null))) return false;
  if (!state.query) return true;
  const hay = [item.title, item.org, item.place, item.project, item.hook, item.paper, entry(item.id).notes].join(" ").toLowerCase();
  return state.query.toLowerCase().split(/\s+/).every((w) => hay.includes(w));
}

/* ---------- sorting and grouping ---------- */
function rank(item) { return item.kind === "offre" ? 5 - (item.score ?? 0) : (item.priority ?? 3) - 1; }
/** 0 = à regarder en premier, 1 = à examiner, 2 = en réserve. */
function tier(item) {
  if (item.kind === "offre") return item.score >= 4 ? 0 : item.score === 3 ? 1 : 2;
  return item.priority === 1 ? 0 : item.priority === 2 ? 1 : 2;
}
const GROUPS = [
  { id: "top", title: "À regarder en premier", hint: "offres notées 4 ou 5, contacts P1" },
  { id: "maybe", title: "À examiner", hint: "offres notées 3, contacts P2" },
  { id: "reserve", title: "En réserve", hint: "offres notées 1 ou 2, contacts P3" },
];
function payNum(item) { return item.kind !== "offre" ? -2 : item.payMin ?? -1; }
const kindLabel = (item) => (item.kind === "offre" ? "Offre" : "Contact");
const payHTML = (item) => (item.payMin == null ? '<span class="muted">inconnue</span>' : esc(item.pay));
function extLinkHTML(item, label, cls = "btn") {
  return /^https?:\/\//.test(item.url) ? `<a class="${cls}" href="${esc(item.url)}" target="_blank" rel="noopener noreferrer">${label} ${icons.ext}</a>` : "";
}
const nextDate = (i) => nextAction(i)?.date || "9999";
const stageIndex = (i) => COLUMNS.findIndex((c) => c.id === i.status);
const fr = (s) => String(s || "").toLocaleLowerCase("fr");
const collator = new Intl.Collator("fr");

/** Each sort returns the keys to compare, most important first. "auto": by note in Nouveau, by date elsewhere. */
const SORTS = {
  auto: { label: "Conseillé", keys: (i) => (i.status === "nouveau" ? [rank(i), nextDate(i)] : [nextDate(i), rank(i)]) },
  note: { label: "Note", keys: (i) => [rank(i), nextDate(i)] },
  echeance: { label: "Échéance", keys: (i) => [nextDate(i), rank(i)] },
  recent: { label: "Ajout récent", keys: (i) => [-Number((i.seen || "0").replace(/-/g, "")), rank(i)] },
  pay: { label: "Rémunération", keys: (i) => [-payNum(i), rank(i)] },
  org: { label: "Structure", keys: (i) => [fr(orgShort(i)), rank(i)] },
  lieu: { label: "Lieu", keys: (i) => [fr(placeShort(i)), rank(i)] },
  etape: { label: "Étape", keys: (i) => [stageIndex(i), rank(i), nextDate(i)] },
};
function compare(a, b) {
  const sort = SORTS[state.sort] || SORTS.auto;
  const ka = [...sort.keys(a), fr(a.title)], kb = [...sort.keys(b), fr(b.title)];
  for (let n = 0; n < ka.length; n++) {
    if (ka[n] < kb[n]) return n === 0 ? -state.sortDir : -1;
    if (ka[n] > kb[n]) return n === 0 ? state.sortDir : 1;
  }
  return 0;
}
/** Nouveau is split into groups when sorted by note, so a long list stays readable. */
function grouped(col) { return col === "nouveau" && (state.sort === "auto" || state.sort === "note") && state.sortDir === 1; }
function columnItems(colId, visible) {
  const list = visible.filter((i) => i.status === colId).sort(compare);
  return grouped(colId) ? list.sort((a, b) => tier(a) - tier(b) || compare(a, b)) : list;
}
function tableItems() {
  const list = items().filter((i) => matches(i) && (state.showClosed || i.status !== "clos"));
  return state.sort === "auto" ? list.sort((a, b) => stageIndex(a) - stageIndex(b) || compare(a, b)) : list.sort(compare);
}

function visibleOrder() {
  if (state.layout === "table") return tableItems();
  if (state.layout === "orgs") return orgGroups().flatMap((g) => g.list);
  const visible = items().filter(matches);
  return COLUMNS.flatMap((c) => (c.id === "clos" && !state.showClosed ? [] : columnItems(c.id, visible)));
}

/* ---------- board ---------- */
/** The veille's note, written as a figure: « 4/5 ». */
function pipsHTML(score) {
  return `<span class="score" title="Note de la veille : ${score} sur 5"><span aria-hidden="true">${score}/5</span><span class="visually-hidden">note ${score} sur 5</span></span>`;
}
function scoreHTML(item) {
  if (item.kind === "offre") return item.score == null ? "" : pipsHTML(item.score);
  if (item.priority == null) return "";
  return `<span class="prio" title="Priorité ${item.priority} (1 = à contacter en premier)">P${item.priority}</span>`;
}
/** A gap between two facts; the comma is only for screen readers. */
const SEP = '<span class="sep"><span class="visually-hidden">, </span></span>';

/** What the card says after its place and pay: the type (alternance, CDI…) and, once closed, why. */
function kindHTML(item) {
  const bits = [];
  if (item.type) bits.push(`<span>${esc(item.type)}</span>`);
  if (item.status === "clos" && entry(item.id).closeReason) bits.push(`<span>${esc(entry(item.id).closeReason)}</span>`);
  return bits.join(SEP);
}
const isLoved = (item) => item.kind === "offre" && state.data.gouts?.swipes?.[item.id]?.choice === "coeur";

/** A cell of the catalogue, always in the same order: a top line (code; « Contact » and the note
    on the right), the title, the structure, place and pay, the next thing to do.
    Affinity, links and the rest are in the panel. */
function cardHTML(item) {
  const n = nextAction(item);
  const facts = [esc(placeShort(item))];
  if (item.kind === "offre") facts.push(item.payMin == null ? "paie inconnue" : esc(item.pay));
  if (kindHTML(item)) facts.push(kindHTML(item));
  const flags = `${onlineHTML(item)}${item.doublons?.length ? `${SEP}<span class="dup-pill" title="Même offre vue ailleurs ? ${esc(item.doublons.join(", "))}">doublon ?</span>` : ""}${repostPillHTML(item)}`;
  const u = n ? urgency(n.date) : "";
  const nextHTML = n
    ? `<div class="next ${u ? "is-" + u : ""}"><span class="label" title="${esc(n.label)}">${esc(n.label)}</span><span class="when">${relative(n.date)}</span></div>`
    : "";
  const fresh = isNew(item) ? '<span class="new-dot" title="Nouveau depuis ta dernière visite"></span><span class="visually-hidden">, nouveau</span>' : "";
  const code = state.codes[item.id];
  return `
    <article class="card ${item.status === "clos" ? "closed" : ""} ${isLoved(item) ? "loved" : ""} ${state.openId === item.id ? "current" : ""}" data-id="${item.id}">
      <div class="card-top">
        ${code ? `<span class="card-code" aria-hidden="true">${code}</span>` : ""}${fresh}
        ${item.kind === "contact" ? '<span class="kind">Contact</span>' : ""}
        ${scoreHTML(item)}
      </div>
      <h3 class="card-title"><button class="card-open" type="button" aria-expanded="${state.openId === item.id}">${esc(typo(item.title))}</button>${isLoved(item) ? '<span class="visually-hidden">, coup de cœur</span>' : ""}</h3>
      <p class="card-org">${esc(item.org)}</p>
      <div class="card-meta">${facts.filter(Boolean).join(SEP)}${flags}</div>
      ${nextHTML}
    </article>`;
}

function groupsHTML(colItems) {
  const open = colItems.find((i) => i.id === state.openId);
  return GROUPS.map((g, n) => {
    const list = colItems.filter((i) => tier(i) === n);
    if (!list.length) return "";
    const isOpen = !state.foldedGroups.has(g.id) || (open && tier(open) === n);
    return `<details class="group" data-group="${g.id}" ${isOpen ? "open" : ""}>
      <summary class="group-head" title="${esc(g.hint)}"><span>${g.title}</span><span class="group-count">${list.length}</span></summary>
      <div class="group-body">${list.map(cardHTML).join("")}</div>
    </details>`;
  }).join("");
}

/** How many filters hide cards right now, written on the menu button. */
function renderFilterCount() {
  const n = (state.kind !== "all") + (state.pay !== "all") + state.showClosed + (state.sort !== "auto" || state.sortDir !== 1);
  $("#filters-count").textContent = n ? String(n) : "";
  $("#filters-reset").hidden = !n;
}

function renderBoard() {
  renderFilterCount();
  const table = state.layout === "table", orgs = state.layout === "orgs";
  $("#board").hidden = table || orgs;
  $("#table").hidden = !table;
  $("#orgs").hidden = !orgs;
  renderVeilleBanner();
  if (table) { renderTable(); renderAgenda(); return; }
  if (orgs) { renderOrgs(); renderAgenda(); return; }
  const board = $("#board");
  const visible = items().filter(matches);
  board.classList.toggle("closed-folded", !state.showClosed);
  const byCol = Object.fromEntries(COLUMNS.map((col) => [col.id, columnItems(col.id, visible)]));
  state.codes = {};
  COLUMNS.forEach((col) => byCol[col.id].forEach((i, n) => { state.codes[i.id] = `${col.hall}${n + 1}`; }));
  board.innerHTML = COLUMNS.map((col) => {
    const colItems = byCol[col.id];
    const fold = col.id === "clos" && !state.showClosed;
    let body;
    if (fold) {
      body = colItems.length
        ? `<p class="column-hidden-note">${plural(colItems.length, "fiche masquée", "fiches masquées")}. <button type="button" data-show-closed>Afficher</button></p>`
        : `<div class="column-empty">Glisse une carte ici pour la clore</div>`;
    } else if (!colItems.length) {
      body = `<div class="column-empty">${col.id === "nouveau" ? (state.query ? "Aucun résultat" : "Rien de neuf pour l’instant") : "Glisse une carte ici"}</div>`;
    } else if (grouped(col.id) && colItems.length > 6) {
      body = groupsHTML(colItems);
    } else {
      body = colItems.map(cardHTML).join("");
    }
    return `
      <section class="column" data-col="${col.id}" aria-labelledby="col-${col.id}">
        <header class="column-head" title="${esc(col.desc)}">
          <span class="hall" aria-hidden="true">${col.hall}</span>
          <h2 class="column-title" id="col-${col.id}">${col.title}</h2>
          <span class="column-count">${colItems.length}<span class="visually-hidden"> ${colItems.length > 1 ? "fiches" : "fiche"}</span></span>
        </header>
        <div class="column-body">${body}</div>
      </section>`;
  }).join("");
  renderAgenda();
  fitColumns();
}

/** Columns end at the bottom of the window, whatever wraps above them (agenda, toolbar on two lines):
    only the columns scroll, never the page. */
function fitColumns() {
  const col = document.querySelector("#board:not([hidden]) .column");
  if (!col) return;
  const top = col.getBoundingClientRect().top + window.scrollY;
  const pad = parseFloat(getComputedStyle($("main")).paddingBottom) || 0;
  const set = (h) => document.documentElement.style.setProperty("--col-h", `${Math.max(240, Math.floor(h))}px`);
  let h = window.innerHeight - top - pad - 2;
  set(h);
  const over = document.scrollingElement.scrollHeight - window.innerHeight;   // borders and padding under the columns
  if (over > 0) set(h - over);
}

const TABLE_COLS = [
  { sort: "note", label: "Note" },
  { sort: "org", label: "Intitulé et structure" },
  { sort: null, label: "Type", opt: true },
  { sort: "lieu", label: "Lieu" },
  { sort: "pay", label: "Rémunération" },
  { sort: null, label: "Durée", opt: true },
  { sort: "echeance", label: "Échéance" },
  { sort: "etape", label: "Étape" },
  { sort: "recent", label: "Vue le", opt: true },
];
const arrowUp = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 19V5m-6 6 6-6 6 6"/></svg>';
const arrowDown = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 5v14m-6-6 6 6 6-6"/></svg>';

function renderTable() {
  const rows = tableItems();
  const head = TABLE_COLS.map((c) => {
    const active = c.sort && state.sort === c.sort;
    const aria = active ? ` aria-sort="${state.sortDir === 1 ? "ascending" : "descending"}"` : "";
    const inner = c.sort
      ? `<button type="button" data-sort="${c.sort}">${c.label}${active ? (state.sortDir === 1 ? arrowDown : arrowUp) : ""}</button>`
      : c.label;
    return `<th scope="col" class="${c.opt ? "opt" : ""}"${aria}>${inner}</th>`;
  }).join("");
  const body = rows.map((i) => {
    const n = nextAction(i);
    const u = n ? urgency(n.date) : "";
    const score = scoreHTML(i) || '<span class="muted">—</span>';
    const pay = i.kind === "offre" ? payHTML(i) : '<span class="muted">—</span>';
    const when = n ? `<span class="${u ? "is-" + u : ""}" title="${esc(n.label)}">${relative(n.date)}</span>` : '<span class="muted">—</span>';
    return `<tr data-id="${i.id}" class="${state.openId === i.id ? "current" : ""} ${i.status === "clos" ? "closed" : ""}">
      <td class="t-score">${score}</td>
      <td class="t-title"><button class="row-open" type="button">${esc(typo(i.title))}</button>${isNew(i) ? '<span class="new-dot" title="Nouveau depuis ta dernière visite"></span>' : ""}<span class="t-org">${esc(i.org)}</span></td>
      <td class="opt"><span class="kind kind-${i.kind}">${kindLabel(i)}</span></td>
      <td>${esc(placeShort(i))}</td>
      <td class="t-nowrap">${pay}</td>
      <td class="opt t-small">${esc(i.duration || "") || '<span class="muted">—</span>'}</td>
      <td class="t-nowrap">${when}</td>
      <td class="t-nowrap">${COLUMN_BY_ID[i.status].title}</td>
      <td class="opt t-nowrap">${i.seen ? esc(shortDate(i.seen)) : ""}</td>
    </tr>`;
  }).join("");
  $("#table").innerHTML = rows.length
    ? `<table class="items-table"><caption class="visually-hidden">${plural(rows.length, "fiche", "fiches")}, triées par ${SORTS[state.sort].label.toLowerCase()}</caption><thead><tr>${head}</tr></thead><tbody>${body}</tbody></table>`
    : `<p class="column-empty">Aucune fiche ne correspond.</p>`;
}

function setSort(key, { toggle = false } = {}) {
  if (toggle && state.sort === key) state.sortDir = -state.sortDir;
  else { state.sort = key; state.sortDir = 1; }
  localStorage.setItem("filon-sort", state.sort);
  $("#sort-select").value = state.sort;
  renderBoard();
}
function setLayout(layout) {
  state.layout = layout;
  localStorage.setItem("filon-layout", layout);
  document.querySelectorAll("[data-layout]").forEach((x) => x.setAttribute("aria-checked", x.dataset.layout === layout));
  renderBoard();
}

/** The route of the day: the next three things to do, an interview always first, drawn as a pen line. */
const ROUTE_STOPS = 3;
const isInterview = ({ item, n }) => item.status === "discussion" || /entretien/i.test(n.label);
function renderAgenda() {
  const all = items().map((i) => ({ item: i, n: nextAction(i) })).filter(({ n }) => n)
    .sort((a, b) => isInterview(b) - isInterview(a) || a.n.date.localeCompare(b.n.date));
  const stop = ({ item, n }) => `
    <button class="stop ${daysBetween(todayISO(), n.date) < 0 ? "is-late" : ""}" type="button" data-open="${item.id}">
      <span class="stop-when">${esc(shortDate(n.date))}</span>
      <span class="stop-what">${esc(n.label)}</span>
      <span class="stop-who">${esc(orgShort(item))}, ${relative(n.date)}</span>
    </button>`;
  const el = $("#agenda");
  const head = `<h2 class="today-title" id="today-title">Aujourd’hui</h2>`;
  if (!all.length) {
    el.innerHTML = `${head}<p class="today-empty">Rien de prévu. Donne une date à une fiche, dans « Prochaine action », pour la voir ici.</p>`;
    return;
  }
  const rest = all.length - ROUTE_STOPS;
  el.innerHTML = `${head}
    <ol class="route">${all.slice(0, ROUTE_STOPS).map((s) => `<li>${stop(s)}</li>`).join("")}</ol>
    ${rest > 0 ? `<button class="btn ghost today-more" type="button" data-today-more aria-expanded="${state.todayOpen}">${state.todayOpen ? "Replier" : `Voir les ${rest} autres`}</button>` : ""}
    ${rest > 0 && state.todayOpen ? `<ol class="today-all">${all.slice(ROUTE_STOPS).map((s) => `<li>${stop(s)}</li>`).join("")}</ol>` : ""}`;
}

/* ---------- drag and drop ----------
   By hand rather than with the browser's drag: the card follows the pointer held by its middle,
   the same in every browser and in the Filon window, and the column under the pointer is the one
   it lands in. A press that moves less than a few pixels stays a click. */
function setupDnD() {
  const board = $("#board");
  const START = 6;
  let press = null;   // { card, id, x, y, ghost, col }
  let quietUntil = 0;
  window.addEventListener("click", (e) => { if (performance.now() < quietUntil) { e.stopPropagation(); e.preventDefault(); } }, true);
  /** A column is its whole strip of the board, top to bottom, gaps shared with its neighbours:
      not just the cards it holds, or a short column would only take a card dropped on its head. */
  const columnAt = (x, y) => {
    const r = board.getBoundingClientRect();
    if (y < r.top || x < r.left || x > r.right) return null;
    const gap = parseFloat(getComputedStyle(board).columnGap) || 0;
    return [...board.querySelectorAll(".column")].find((c) => {
      const cr = c.getBoundingClientRect();
      return x >= cr.left - gap / 2 && x <= cr.right + gap / 2;
    }) ?? null;
  };
  /** The column under the pointer gets an empty cell at its top, the size of the card in hand:
      that is where the card goes. Its own column gets nothing, dropping there changes nothing. */
  const mark = (col) => {
    if (col === press.home) col = null;
    if (press.col === col) return;
    press.col?.classList.remove("is-target");
    press.slot?.remove();
    press.col = col;
    press.slot = null;
    if (!col) return;
    col.classList.add("is-target");
    const slot = document.createElement("div");
    slot.className = "drop-slot";
    slot.style.minHeight = `${Math.min(press.h, 160)}px`;
    slot.textContent = `Déposer dans « ${col.querySelector(".column-title")?.textContent ?? ""} »`;
    col.querySelector(".column-body")?.prepend(slot);
    press.slot = slot;
  };
  const place = (x, y) => { press.ghost.style.transform = `translate(${x - press.w / 2}px, ${y - press.h / 2}px) rotate(-1.5deg)`; };
  const end = (drop) => {
    if (!press) return;
    const { card, id, ghost, col, slot } = press;
    window.removeEventListener("pointermove", onMove);
    window.removeEventListener("pointerup", onUp);
    window.removeEventListener("pointercancel", onCancel);
    window.removeEventListener("keydown", onKey, true);
    press = null;
    if (!ghost) return;
    ghost.remove();
    card.classList.remove("dragging");
    document.body.classList.remove("is-dragging");
    col?.classList.remove("is-target");
    slot?.remove();
    quietUntil = performance.now() + 250;   // the release after a drag must not open the card it started on
    if (drop && col) moveTo(id, col.dataset.col);
  };
  const onMove = (e) => {
    if (!press) return;
    if (!press.ghost) {
      if (Math.hypot(e.clientX - press.x, e.clientY - press.y) < START) return;
      const r = press.card.getBoundingClientRect();
      press.w = r.width; press.h = r.height;
      const ghost = press.card.cloneNode(true);
      ghost.classList.add("drag-ghost");
      ghost.removeAttribute("data-id");
      ghost.setAttribute("aria-hidden", "true");
      ghost.style.width = `${r.width}px`;
      document.body.append(ghost);
      press.ghost = ghost;
      press.card.classList.add("dragging");
      document.body.classList.add("is-dragging");
    }
    e.preventDefault();
    place(e.clientX, e.clientY);
    mark(columnAt(e.clientX, e.clientY));
  };
  const onUp = () => end(true);
  const onCancel = () => end(false);
  const onKey = (e) => { if (e.key === "Escape" && press?.ghost) { e.stopPropagation(); end(false); } };
  board.addEventListener("pointerdown", (e) => {
    if (e.button !== 0 || !e.isPrimary || press) return;
    const card = e.target.closest(".card[data-id]");
    if (!card || e.target.closest("input, select, textarea, a[href]")) return;
    press = { card, id: card.dataset.id, x: e.clientX, y: e.clientY, ghost: null, col: null, slot: null, home: card.closest(".column") };
    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", onUp);
    window.addEventListener("pointercancel", onCancel);
    window.addEventListener("keydown", onKey, true);
  });
  // no native drag of the text or the button inside a card
  board.addEventListener("dragstart", (e) => { if (e.target.closest?.(".card")) e.preventDefault(); });
}

/* ---------- saving ---------- */
async function saveItem(id, patch) {
  const res = await api(`/api/item/${id}`, patch);
  state.data.suivi.items[id] = res.entry;
  return res.entry;
}
/** Save, and say so when it fails instead of failing silently. */
async function trySave(id, patch, stateEl) {
  try {
    const e = await saveItem(id, patch);
    if (stateEl) stateEl.textContent = "Enregistré";
    return e;
  } catch (err) {
    if (stateEl) stateEl.textContent = `Échec : ${err.message}`;
    toast(`Échec de l’enregistrement : ${err.message}`);
    return null;
  }
}

/* ---------- status changes ---------- */
function askCloseReason() {
  const dlg = $("#close-dialog");
  return new Promise((resolve) => {
    dlg.returnValue = "";
    dlg.showModal();
    dlg.addEventListener("close", function onClose() {
      dlg.removeEventListener("close", onClose);
      resolve(dlg.returnValue === "ok" ? dlg.querySelector('input[name="reason"]:checked').value : null);
    });
  });
}

/** reason: a close reason known in advance (annonce retirée), so the dialog is not needed. */
async function moveTo(id, status, { reason: knownReason } = {}) {
  const item = itemById(id);
  if (!item || item.status === status) return;
  const today = todayISO();
  const before = { status: item.status, closeReason: entry(id).closeReason ?? null, nextAction: entry(id).nextAction ?? null };
  const patch = { status };
  let historyText = `Passé en « ${COLUMN_BY_ID[status].title} »`;
  let note = "";

  if (status === "clos") {
    const reason = knownReason || await askCloseReason();
    if (!reason) return;
    patch.closeReason = reason;
    patch.nextAction = null;
    historyText = `Clos : ${reason}`;
  } else if (status === "envoye") {
    historyText = item.kind === "offre" ? "Candidature envoyée" : "Premier message envoyé";
    if (!before.nextAction?.date || before.nextAction.date <= today) {
      patch.nextAction = { date: addDays(today, FOLLOW_UP_DAYS), label: "Relancer" };
      note = `, relance ${relative(patch.nextAction.date)}`;
    }
  } else if (status === "relance") {
    historyText = "Relance envoyée";
    patch.nextAction = { date: addDays(today, FOLLOW_UP_DAYS), label: "Clore si toujours sans réponse" };
    note = `, à clore ${relative(patch.nextAction.date)} sans réponse`;
  } else if (status === "discussion") {
    historyText = "Réponse reçue";
  }
  patch.historyAdd = { date: today, text: historyText };
  const auto = autoRequest(item, status);
  if (auto) { patch.demandes = auto.demandes; note += auto.note; }

  try {
    const e = await saveItem(id, patch);
    item.status = status;
    rerender(id);
    const historyIndex = (e.history || []).length - 1;
    toast(`${orgShort(item)} → ${COLUMN_BY_ID[status].title}${note}`, async () => {
      await saveItem(id, { status: before.status, closeReason: before.closeReason, nextAction: before.nextAction, historyRemove: historyIndex,
        ...(auto && { demandes: { [auto.kind]: null } }) });
      item.status = before.status;
      rerender(id);
    });
  } catch (err) {
    toast(`Échec : ${err.message}`);
  }
}

function rerender(id) {
  renderBoard();
  if (state.openId && (!id || state.openId === id)) renderPanel();
}

/* ---------- panel ---------- */
function openPanel(id) {
  state.openId = id;
  $("#panel").hidden = false;
  document.body.classList.add("panel-open");
  renderPanel();
  renderBoard();
  $("#panel .panel-close")?.focus({ preventScroll: true });
  // keep the card visible inside its own column, without scrolling the page
  const card = document.querySelector(`.card[data-id="${id}"]`);
  const body = card?.closest(".column-body");
  if (body) {
    const top = card.offsetTop - body.offsetTop;
    if (top < body.scrollTop || top + card.offsetHeight > body.scrollTop + body.clientHeight) body.scrollTop = top - 8;
  }
}
function closePanel() {
  const id = state.openId;
  state.openId = null;
  $("#panel").hidden = true;
  document.body.classList.remove("panel-open");
  renderBoard();
  if (id) document.querySelector(`.card[data-id="${id}"] .card-open`)?.focus();
}

/** Which sections a step brings forward; the rest waits in « Tout le dossier ». */
const PANEL_FRONT = {
  nouveau: ["fiche", "questions", "next", "notes"],
  a_faire: ["prep", "draft", "questions", "next", "notes"],
  envoye: ["next", "questions", "history", "notes"],
  relance: ["next", "questions", "history", "notes"],
  discussion: ["prep", "journal", "next", "notes", "history"],
  clos: ["notes", "history", "journal"],
};

function renderPanel() {
  const item = itemById(state.openId);
  if (!item) return closePanel();
  const e = entry(item.id);
  const facts = [], more = [];
  const fact = (k, v, list = facts) => v && list.push(`<dt>${k}</dt><dd>${v}</dd>`);
  const fiche = item.kind === "offre" ? ficheOf(item.id) : null;
  if (item.kind === "offre") {
    const key = ["Lieu", "Début", "Durée", "Rémunération", "Date limite"];
    ficheFacts(item).forEach(([k, v]) => fact(k, esc(v), key.includes(k) ? facts : more));
    fact("Note", item.score != null ? `${item.score} sur 5` : "");
    fact("Affinité", affinityFact(item), more);
    fact("Reste après loyer", restHTML(item), more);
    fact("Ancienneté", ageFactHTML(item), more);
    if (item.ethics) fact("Éthique", ethicsHTML(item.ethics), more);
    fact("À mettre en avant", esc(item.project), item.status === "a_faire" ? facts : more);
  } else {
    fact("Lieu", esc(item.place));
    fact("Priorité", item.priority != null ? `P${item.priority}${item.priority === 1 ? ", à contacter en premier" : ""}` : "");
    fact("Article", esc(item.paper));
    if (item.contactDate) fact("Contacté le", esc(dayLabel(item.contactDate)));
  }
  fact("Remarques", esc(humanDates(item.remarks)), item.kind === "offre" ? more : facts);

  const statusOptions = COLUMNS.map((c) => `<option value="${c.id}" ${c.id === item.status ? "selected" : ""}>${c.hall}. ${c.title}</option>`).join("");

  const history = (e.history || []).map((h, i) => ({ h, i })).sort((a, b) => String(a.h.date || "").localeCompare(String(b.h.date || "")) || a.i - b.i).map(({ h, i }) => `
    <li><span class="date">${esc(shortDate(h.date))}</span><span class="grow">${esc(h.text)}</span>
    <button class="btn ghost small remove" data-history-remove="${i}" aria-label="Supprimer « ${esc(h.text)} »" title="Supprimer">${icons.close}</button></li>`).reverse().join("");

  const pieces = (e.pieces || []).map((p, i) => `
    <li>${icons.file}<span class="grow">${esc(p)}</span>
    <button class="btn ghost small" data-open-file="${esc(p)}">Ouvrir</button>
    <button class="btn ghost small remove" data-piece-remove="${i}" aria-label="Retirer ${esc(p)}" title="Retirer">${icons.close}</button></li>`).join("");
  const pieceOptions = state.data.pieces.filter((p) => !(e.pieces || []).includes(p)).map((p) => `<option value="${esc(p)}">${esc(p)}</option>`).join("");

  const manual = new Set(e.links || []);
  const linked = linkedIds(item).map(itemById);
  const linkedHTML = linked.map((o) => `
    <li><button class="linked-btn grow" data-open="${o.id}">
      <span class="linked-name">${esc(typo(o.title))}</span><br><span class="linked-sub">${esc(orgShort(o))}, ${COLUMN_BY_ID[o.status].title.toLowerCase()}${o.kind === "contact" ? " (contact)" : ""}</span>
    </button>${manual.has(o.id) ? `<button class="btn ghost small remove" data-link-remove="${o.id}" aria-label="Retirer le lien avec ${esc(o.title)}" title="Retirer le lien">${icons.close}</button>` : ""}</li>`).join("");
  const linkOptions = items().filter((o) => o.id !== item.id && !linked.includes(o))
    .map((o) => [orgShort(o), o]).sort((a, b) => collator.compare(a[0], b[0])).map(([, o]) => o)
    .map((o) => `<option value="${o.id}">${esc(orgShort(o))} : ${esc(o.title)}</option>`).join("");

  const nHist = (e.history || []).length, nPieces = (e.pieces || []).length;
  const col = COLUMN_BY_ID[item.status];
  const code = state.codes[item.id];

  const sections = {
    fiche: fiche ? `<div class="fiche">${ficheSections(item)}</div>` : "",
    prep: prepSectionsHTML(item),
    questions: questionsSectionHTML(item),
    journal: journalSectionHTML(item),
    next: `
      <section class="panel-section">
        <h3>Prochaine action <span class="aside" id="next-state"></span></h3>
        <form class="next-form" id="next-form">
          <label class="visually-hidden" for="next-date">Date</label>
          <input type="date" id="next-date" value="${esc(e.nextAction?.date || "")}">
          <label class="visually-hidden" for="next-label">Action</label>
          <input type="text" id="next-label" placeholder="Relancer, préparer l’entretien…" value="${esc(e.nextAction?.label || "")}">
          <button class="btn small" type="button" id="next-done" ${e.nextAction ? "" : "disabled"}>${icons.check} Fait</button>
        </form>
      </section>`,
    draft: `
      <section class="panel-section">
        <h3>Brouillon <span class="aside" id="draft-state"></span></h3>
        <div id="draft-slot"><p class="empty">Chargement du brouillon…</p></div>
      </section>`,
    notes: `
      <section class="panel-section">
        <h3>Notes <span class="aside" id="notes-state"></span></h3>
        <label class="visually-hidden" for="notes">Notes</label>
        <textarea class="notes" id="notes" placeholder="Ce que tu as appris, à qui tu as parlé…">${esc(e.notes || "")}</textarea>
      </section>`,
    history: `
      <section class="panel-section">
        <h3>Historique <span class="count">${nHist || ""}</span></h3>
        ${history ? `<ul class="list">${history}</ul>` : `<p class="empty">Aucun échange noté. Ajoute une réponse reçue ou un appel prévu.</p>`}
        <form class="row add-row" id="history-form">
          <label class="visually-hidden" for="history-text">Nouvelle entrée</label>
          <input type="text" id="history-text" placeholder="Réponse reçue, appel prévu…">
          <button class="btn small" type="submit">Ajouter</button>
        </form>
      </section>`,
    pieces: `
      <section class="panel-section">
        <h3>Pièces envoyées <span class="count">${nPieces || ""}</span></h3>
        ${pieces ? `<ul class="list">${pieces}</ul>` : `<p class="empty">Aucune pièce jointe à cette fiche.</p>`}
        ${pieceOptions ? `<form class="row add-row" id="piece-form">
          <label class="visually-hidden" for="piece-select">Ajouter une pièce</label>
          <select id="piece-select"><option value="">Choisir un fichier…</option>${pieceOptions}</select>
          <button class="btn small" type="submit">Ajouter</button>
        </form>` : ""}
      </section>`,
    linked: `
      <section class="panel-section">
        <h3>Fiches liées <span class="count">${linked.length || ""}</span></h3>
        ${linkedHTML ? `<ul class="list">${linkedHTML}</ul>` : `<p class="empty">Aucune autre fiche de cette structure.</p>`}
        <form class="row add-row" id="link-form">
          <label class="visually-hidden" for="link-select">Lier une fiche</label>
          <select id="link-select"><option value="">Lier une autre fiche…</option>${linkOptions}</select>
          <button class="btn small" type="submit">Lier</button>
        </form>
      </section>`,
    ad: adSectionHTML(item),
    hook: item.kind === "contact" && item.hook ? `<section class="panel-section"><h3>Accroche</h3><p class="hook">${esc(item.hook)}</p></section>` : "",
    details: more.length ? `<section class="panel-section"><h3>Détails</h3><dl class="facts">${more.join("")}</dl></section>` : "",
  };
  const order = ["hook", "fiche", "prep", "draft", "questions", "journal", "next", "notes", "history", "details", "pieces", "linked", "ad"];
  const front = item.kind === "contact" ? ["hook", "next", "draft", "notes", "history"] : PANEL_FRONT[item.status] || PANEL_FRONT.nouveau;
  const rest = order.filter((k) => !front.includes(k) && sections[k]);

  $("#panel-inner").innerHTML = `
    <div class="panel-top">
      <div>
        <span class="panel-code ${isLoved(item) ? "loved" : ""}"><span class="hall" aria-hidden="true">${col.hall}</span>${code ? `<span class="code" aria-hidden="true">${code}</span>` : ""}<span class="visually-hidden">${col.title}${isLoved(item) ? ", coup de cœur" : ""}</span></span>
        <h2 class="panel-title" id="panel-title">${esc(typo(item.title))}</h2>
        <p class="panel-sub">${esc(item.org)}${item.kind === "contact" ? SEP + '<span class="kind">Contact</span>' : ""}${kindHTML(item) ? SEP + kindHTML(item) : ""}</p>
      </div>
      <button class="icon-btn panel-close" type="button" aria-label="Fermer la fiche (Échap)" title="Fermer (Échap)">${icons.close}</button>
    </div>

    ${onlineBannerHTML(item, { withClose: true })}
    ${fiche?.en_bref ? `<p class="fiche-lead">${esc(fiche.en_bref)}</p>` : ""}
    ${facts.length ? `<dl class="facts">${facts.join("")}</dl>` : ""}

    <div class="panel-actions">
      <label class="visually-hidden" for="status-select">Étape</label>
      <select class="status-select" id="status-select">${statusOptions}</select>
      ${extLinkHTML(item, item.kind === "offre" ? "Voir l’offre" : "Page publique")}
      ${item.kind === "offre" ? `<button class="btn" type="button" data-compare="${item.id}" aria-pressed="${compareHas(item.id)}">${compareHas(item.id) ? "Retirer de la comparaison" : "Comparer"}</button>` : ""}
    </div>

    ${duplicatesHTML(item)}
    ${front.map((k) => sections[k]).join("")}

    ${rest.length ? `<details class="panel-section dossier">
      <summary>Tout le dossier</summary>
      ${rest.map((k) => sections[k]).join("")}
    </details>` : ""}`;

  bindPanel(item);
  loadDraft(item);
  loadPrepDocs(item);
  loadAdText(item);
}

async function loadDraft(item) {
  let text = null, check = null;
  try { ({ text, controle: check } = await api(`/api/draft/${item.id}`)); } catch { /* shown as empty */ }
  if (state.openId !== item.id) return;
  const slot = $("#draft-slot");
  if (text == null) {
    slot.innerHTML = `<p class="empty">La veille rédige un brouillon pour les offres notées 4 ou 5 et les contacts P1.</p>
      <button class="btn small add-row" id="draft-create" type="button">Écrire un brouillon</button>`;
    $("#draft-create").addEventListener("click", () => { renderDraftEditor(item, ""); $("#draft").focus(); });
    return;
  }
  renderDraftEditor(item, text, check);
}

function renderDraftEditor(item, text, check = null) {
  $("#draft-slot").innerHTML = `
    <div id="draft-check">${controleHTML(check)}</div>
    <label class="visually-hidden" for="draft">Brouillon</label>
    <textarea class="draft" id="draft">${esc(text)}</textarea>
    <div class="row add-row"><button class="btn small" id="draft-copy" type="button">${icons.copy} Copier le brouillon</button></div>`;
  const ta = $("#draft");
  const save = debounce(async () => {
    try {
      const res = await api(`/api/draft/${item.id}`, { text: ta.value });
      $("#draft-state").textContent = "Enregistré";
      item.hasDraft = true;
      if (state.openId === item.id) $("#draft-check").innerHTML = controleHTML(res.controle);
    }
    catch (err) { $("#draft-state").textContent = `Échec : ${err.message}`; }
  }, 600);
  ta.addEventListener("input", () => { $("#draft-state").textContent = "Enregistrement…"; save(); });
  $("#draft-copy").addEventListener("click", async () => {
    try { await navigator.clipboard.writeText(ta.value); toast("Brouillon copié"); }
    catch { ta.select(); toast("Texte sélectionné : Ctrl+C pour copier"); }
  });
}

function bindPanel(item) {
  const id = item.id;
  $("#panel .panel-close").addEventListener("click", closePanel);

  $("#status-select").addEventListener("change", async (ev) => {
    const target = ev.target.value;
    ev.target.value = item.status;           // stays until the move succeeds
    await moveTo(id, target);
  });

  const saveNext = debounce(async () => {
    const date = $("#next-date").value, label = $("#next-label").value.trim();
    const ok = await trySave(id, { nextAction: date ? { date, label: label || "Prochaine action" } : null }, $("#next-state"));
    if (!ok) return;
    $("#next-done").disabled = !date;
    renderBoard();
  }, 500);
  $("#next-date").addEventListener("change", () => { $("#next-state").textContent = "Enregistrement…"; saveNext(); });
  $("#next-label").addEventListener("input", () => { $("#next-state").textContent = "Enregistrement…"; saveNext(); });
  $("#next-form").addEventListener("submit", (ev) => ev.preventDefault());
  $("#next-done").addEventListener("click", async () => {
    const prev = entry(id).nextAction;
    if (!prev) return;
    const e = await trySave(id, { nextAction: null, historyAdd: { date: todayISO(), text: `Fait : ${prev.label}` } });
    if (!e) return;
    const idx = e.history.length - 1;
    rerender(id);
    toast("Action terminée", async () => { await saveItem(id, { nextAction: prev, historyRemove: idx }); rerender(id); });
  });

  const notes = $("#notes");
  const saveNotes = debounce(() => trySave(id, { notes: notes.value }, $("#notes-state")), 600);
  notes.addEventListener("input", () => { $("#notes-state").textContent = "Enregistrement…"; saveNotes(); });

  $("#history-form").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const text = $("#history-text").value.trim();
    if (!text) return $("#history-text").focus();
    if (await trySave(id, { historyAdd: { date: todayISO(), text } })) { renderPanel(); $("#history-text")?.focus(); }
  });
  $("#piece-form")?.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const p = $("#piece-select").value;
    if (!p) return $("#piece-select").focus();
    if (await trySave(id, { pieces: [...(entry(id).pieces || []), p] })) renderPanel();
  });
  $("#link-form").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const other = $("#link-select").value;
    if (!other) return $("#link-select").focus();
    if (await trySave(id, { links: [...(entry(id).links || []), other] })) rerender(id);
  });
}

/** Delegated clicks inside the panel, bound once. */
function setupPanelClicks() {
  $("#panel-inner").addEventListener("click", async (ev) => {
    const id = state.openId;
    const t = ev.target.closest("button");
    if (!id || !t) return;
    const e = entry(id);
    if (t.dataset.historyRemove !== undefined) {
      const idx = Number(t.dataset.historyRemove);
      const removed = e.history[idx];
      if (!(await trySave(id, { historyRemove: idx }))) return;
      renderPanel();
      toast("Entrée supprimée", async () => {
        await saveItem(id, { historyAdd: removed });   // shown sorted by date, so the end of the list is fine
        renderPanel();
      });
    } else if (t.dataset.pieceRemove !== undefined) {
      const prev = [...(e.pieces || [])];
      const list = prev.filter((_, i) => i !== Number(t.dataset.pieceRemove));
      if (!(await trySave(id, { pieces: list }))) return;
      renderPanel();
      toast("Pièce retirée", async () => { await saveItem(id, { pieces: prev }); renderPanel(); });
    } else if (t.dataset.openFile) {
      try { await api("/api/open", { path: t.dataset.openFile }); toast("Ouverture du fichier…"); }
      catch (err) { toast(`Impossible d’ouvrir le fichier : ${err.message}`); }
    } else if (t.dataset.linkRemove) {
      const other = t.dataset.linkRemove;
      const prevMine = [...(e.links || [])], prevOther = [...(entry(other).links || [])];
      if (!(await trySave(id, { links: prevMine.filter((x) => x !== other) }))) return;
      if (prevOther.includes(id)) await trySave(other, { links: prevOther.filter((x) => x !== id) });
      rerender(id);
      toast("Lien retiré", async () => { await saveItem(id, { links: prevMine }); await saveItem(other, { links: prevOther }); rerender(id); });
    } else if (t.dataset.open) {
      openPanel(t.dataset.open);
    }
  });
}

/* ---------- markdown (the subset the veille writes) ---------- */
/** Emphasis and code inside a piece of text that holds no link (escaped first: only tags without attributes are added). */
function emphasis(text) {
  let s = esc(text);
  s = s.replace(/`([^`]+)`/g, "<code>$1</code>");
  s = s.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
  s = s.replace(/(^|[\s(])\*([^*\s][^*]*)\*/g, "$1<em>$2</em>");
  return s;
}
/** One pass over the raw text: links are cut out first and built from escaped parts, so no regex
    ever runs over HTML already made (the veille writes this text from web pages). */
const LINK = /\[([^\]]+)\]\((https?:\/\/[^\s()<>"'`]+)\)|(^|[\s(])(https?:\/\/[^\s()<>"'`]+)/g;
function inline(md) {
  const src = typo(md);
  const a = (url, label) => `<a href="${esc(url)}" target="_blank" rel="noopener noreferrer">${label}</a>`;
  let out = "", last = 0, m;
  LINK.lastIndex = 0;
  while ((m = LINK.exec(src))) {
    if (m[2]) {
      out += emphasis(src.slice(last, m.index)) + a(m[2], emphasis(m[1]));
    } else {
      const url = m[4].replace(/[.,;:!?]+$/, "");        // a full stop after a bare link is not part of it
      out += emphasis(src.slice(last, m.index) + m[3]) + a(url, esc(url)) + esc(m[4].slice(url.length));
    }
    last = LINK.lastIndex;
  }
  return out + emphasis(src.slice(last));
}
/** A table too wide to read (the veille's new offers: a dozen columns) becomes one entry per row:
    note and title first, the structure under it, then the other columns as labelled facts. */
function wideRows(head, rows) {
  const find = (re) => head.findIndex((h) => re.test(h.toLowerCase()));
  const iTitle = Math.max(0, find(/intitul|poste|titre|offre/));
  const iOrg = find(/structure|entreprise|organisation/);
  const iNote = find(/^note$/);
  const empty = (v) => !v || /^[-–—]$/.test(v);
  return `<div class="wide-rows">${rows.map((r) => {
    const facts = head.map((h, n) => [h, r[n], n]).filter(([, v, n]) => n !== iTitle && n !== iOrg && n !== iNote && !empty(v));
    return `<div class="wide-row">
      <p class="wide-head">${iNote >= 0 && !empty(r[iNote]) ? `<span class="wide-note">${inline(r[iNote])}</span>` : ""}<span><strong>${inline(r[iTitle] || "")}</strong>${iOrg >= 0 && !empty(r[iOrg]) ? `<br><span class="wide-org">${inline(r[iOrg])}</span>` : ""}</span></p>
      <dl class="wide-facts">${facts.map(([h, v]) => `<div class="${v.replace(/\[([^\]]*)\]\([^)]*\)/g, "$1").length > 48 ? "long" : ""}"><dt>${inline(h)}</dt><dd>${inline(v)}</dd></div>`).join("")}</dl>
    </div>`;
  }).join("")}</div>`;
}
function markdown(src) {
  const lines = src.replace(/\r/g, "").split("\n");
  const out = [];
  let i = 0;
  const isTable = (l) => /^\s*\|.*\|\s*$/.test(l);
  const isList = (l) => /^(\s*)([-*]|\d+\.)\s+/.test(l);
  while (i < lines.length) {
    const l = lines[i];
    if (!l.trim()) { i++; continue; }
    let m;
    if ((m = l.match(/^(#{1,4})\s+(.*)$/))) {
      out.push(`<h${m[1].length}>${inline(m[2])}</h${m[1].length}>`); i++; continue;
    }
    if (isTable(l)) {
      const rows = [];
      while (i < lines.length && isTable(lines[i])) rows.push(lines[i++]);
      const cells = (r) => r.trim().replace(/^\||\|$/g, "").split("|").map((c) => c.trim());
      const head = cells(rows[0]);
      const body = rows.slice(1).filter((r) => !/^\s*\|?\s*:?-{2,}/.test(r));
      if (head.length > 6) { out.push(wideRows(head, body.map(cells))); continue; }
      out.push(`<div class="table-wrap"><table><thead><tr>${head.map((c) => `<th>${inline(c)}</th>`).join("")}</tr></thead><tbody>${body.map((r) => `<tr>${cells(r).map((c) => `<td>${inline(c)}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`);
      continue;
    }
    if (isList(l)) {
      const stack = [];
      let html = "";
      while (i < lines.length && (isList(lines[i]) || (lines[i].trim() && /^\s{2,}/.test(lines[i]) && stack.length))) {
        const lm = lines[i].match(/^(\s*)([-*]|\d+\.)\s+(.*)$/);
        if (!lm) { html += " " + inline(lines[i].trim()); i++; continue; }
        const depth = Math.floor(lm[1].length / 2);
        const tag = /\d/.test(lm[2]) ? "ol" : "ul";
        while (stack.length > depth + 1) html += `</li></${stack.pop()}>`;
        if (stack.length === depth + 1) html += "</li>";
        while (stack.length < depth + 1) { html += `<${tag}>`; stack.push(tag); }
        html += `<li>${inline(lm[3])}`;
        i++;
      }
      while (stack.length) html += `</li></${stack.pop()}>`;
      out.push(html);
      continue;
    }
    const para = [];
    while (i < lines.length && lines[i].trim() && !/^#{1,4}\s/.test(lines[i]) && !isTable(lines[i]) && !isList(lines[i])) para.push(lines[i++].trim());
    out.push(`<p>${inline(para.join(" "))}</p>`);
  }
  return out.join("\n");
}

/* ---------- digests ---------- */
function digestDate(name) { return name.match(/(\d{4}-\d{2}-\d{2})/)?.[1] || null; }
/** Older digests carry marks and ISO dates in their titles: said in words here. */
const DIGEST_MARKS = { "✅": "rien à signaler", "⚠️": "à vérifier", "⚠": "à vérifier", "⛔": "problème", "🧭": "à découvrir" };
function plainDigest(text) {
  return text
    .replace(/✅|⚠️|⚠|⛔|🧭/g, (m) => DIGEST_MARKS[m])
    .replace(/\p{Extended_Pictographic}\uFE0F?\s?/gu, "")
    .replace(/^(#{1,3} .*?)(\d{4}-\d{2}-\d{2})/gm, (m, head, iso) => head + dayLabel(iso))
    .replace(/(?<![\w/.-])(\d{4}-\d{2}-\d{2})(?![\w/-]|\.\w)/g, (m, iso) => (iso.slice(0, 4) === todayISO().slice(0, 4) ? shortDate(iso) : dayLabel(iso)))
    .replace(/^(#{1,3} )Vérification express/gm, "$1Veille rapide");
}
/** The run that wrote a digest: same day, same kind (express digests end in « _express »). */
function digestRun(name) {
  const d = digestDate(name);
  const task = /express/.test(name) ? "express" : "complete";
  return [...veilleRuns()].reverse().find((r) => r.tache === task && (r.fin || r.debut || "").slice(0, 10) === d) || null;
}
const runBad = (r) => !(r.statut === "ok" || partialRun(r));
function runLine(r) {
  const what = r.tache === "express" ? "Veille rapide" : "Veille complète";
  if (r.statut === "en cours") return `${what}, interrompue`;
  if (runBad(r)) return `${what}, problème`;
  const bits = [what, r.nouvelles != null ? plural(r.nouvelles, "nouvelle fiche", "nouvelles fiches") : ""];
  if (r.erreurs?.length) bits.push(plural(r.erreurs.length, "remarque", "remarques"));
  return bits.filter(Boolean).join(", ");
}
/** Sections of a digest that are bookkeeping: folded under their heading, one click away. */
const DIGEST_SECONDARY = /doublon|écart|retiré|kits?\b|pages? carrière|illisible|erreur|problème|sources|vues mais|brouillons|entreprises suivies|autres changements|note éthique/i;
function foldDigest(body, run) {
  const sections = [];
  for (const h of body.querySelectorAll(":scope > h2")) {
    const part = [h];
    for (let el = h.nextElementSibling; el && el.tagName !== "H2"; el = el.nextElementSibling) part.push(el);
    sections.push(part);
  }
  for (const part of sections) {
    if (!DIGEST_SECONDARY.test(part[0].textContent)) continue;
    const fold = document.createElement("details");
    fold.className = "digest-fold";
    const sum = document.createElement("summary");
    part[0].replaceWith(fold);
    sum.append(part[0]);
    fold.append(sum, ...part.slice(1));
  }
  const told = sections.some((p) => /problème|illisible|erreur/i.test(p[0].textContent));
  if (run?.erreurs?.length && !told) {
    body.insertAdjacentHTML("beforeend", `<details class="digest-fold"><summary><h2>Remarques du passage (${run.erreurs.length})</h2></summary>
      <ul>${run.erreurs.map((e) => `<li>${esc(e)}</li>`).join("")}</ul></details>`);
  }
}
function renderDigestList() {
  const list = $("#digest-list");
  const names = state.data.digests;
  if (!names.length) {
    list.innerHTML = `<li><p class="hint">Aucun résumé pour l’instant.</p></li>`;
    $("#digest-body").innerHTML = `<p>Le premier résumé apparaîtra après le prochain passage de la veille.</p>`;
    return;
  }
  const prev = state.prevVisit?.slice(0, 10);
  list.innerHTML = names.map((n) => {
    const d = digestDate(n);
    const fresh = prev && d && d > prev;
    const run = digestRun(n);
    return `<li><button data-digest="${esc(n)}" aria-current="${state.digest === n}">
      <span class="digest-day">${d ? esc(fmtLong.format(new Date(d + "T12:00:00"))) : esc(n)}</span>${fresh ? '<span class="new">nouveau</span>' : ""}
      ${run ? `<span class="digest-run ${runBad(run) ? "is-late" : ""}">${esc(runLine(run))}</span>` : ""}</button></li>`;
  }).join("");
}
async function showDigest(name) {
  state.digest = name;
  state.watchOpen = false;
  renderWatchStatus();
  renderDigestList();
  const body = $("#digest-body");
  try {
    const res = await fetch(`/api/digest/${encodeURIComponent(name)}`);
    if (!res.ok) throw new Error();
    const text = await res.text();
    if (state.digest === name) {        // another digest, or the companies, may have been opened since
      body.innerHTML = markdown(plainDigest(text));
      foldDigest(body, digestRun(name));
    }
  } catch {
    if (state.digest === name) body.innerHTML = "<p>Impossible de lire ce résumé. Vérifie que Filon tourne toujours.</p>";
  }
}

/* ---------- stats ---------- */
/** Rows at zero are left out: a chart only draws what exists. */
function bars(rows) {
  rows = rows.filter((r) => r.value);
  const max = Math.max(1, ...rows.map((r) => r.value));
  return rows.map((r) => `
    <div class="bar-row">
      <span class="bar-label" title="${esc(r.label)}">${esc(r.label)}</span>
      <span class="bar-track" aria-hidden="true"><span class="bar-fill ${r.value ? "" : "zero"}" style="width:${(r.value / max) * 100}%"></span></span>
      <span class="bar-value">${r.value}</span>
    </div>`).join("");
}
/** A chart, or one sentence when everything in it is zero. */
function chartHTML(title, rows, empty) {
  const body = rows.some((r) => r.value) ? bars(rows) : `<p class="empty">${empty}</p>`;
  return `<section class="chart"><h2>${title}</h2>${body}</section>`;
}
function renderStats() {
  const all = items();
  const reasonOf = (i) => entry(i.id).closeReason;
  const sent = all.filter((i) => ["envoye", "relance", "discussion"].includes(i.status) || (i.status === "clos" && ["refus", "sans suite", "acceptée"].includes(reasonOf(i))));
  const answered = sent.filter((i) => i.status === "discussion" || (i.status === "clos" && ["refus", "acceptée"].includes(reasonOf(i))));
  const due = all.filter((i) => { const n = nextAction(i); return n && daysBetween(todayISO(), n.date) <= 0; });
  const offers = all.filter((i) => i.kind === "offre");
  const contacts = all.filter((i) => i.kind === "contact");
  const todo = all.filter((i) => i.status === "a_faire").length;

  // the summary, written: four figures in a sentence say more than four figures in boxes
  const split = !contacts.length ? (offers.length > 1 ? ", toutes des offres" : "") : !offers.length ? (contacts.length > 1 ? ", tous des contacts" : "")
    : ` : ${plural(offers.length, "offre", "offres")} et ${plural(contacts.length, "contact", "contacts")}`;
  const lead = [`Tu suis <strong>${plural(all.length, "fiche", "fiches")}</strong>${split}.`];
  lead.push(sent.length
    ? `<strong>${plural(sent.length, "envoi est parti", "envois sont partis")}</strong>${todo ? `, ${todo} ${todo > 1 ? "restent" : "reste"} à faire` : ""}.`
    : `Rien n’est encore parti${todo ? ` : ${plural(todo, "fiche attend", "fiches attendent")} dans « À faire »` : ""}.`);
  if (sent.length >= 3) lead.push(`Tu as eu ${plural(answered.length, "réponse", "réponses")}, soit <strong>${Math.round((answered.length / sent.length) * 100)} %</strong> des envois.`);
  else if (sent.length) lead.push("Le taux de réponse s’affichera à partir de trois envois.");
  lead.push(due.length ? `<strong class="is-late">${plural(due.length, "action est due", "actions sont dues")}</strong> aujourd’hui ou en retard.` : "Rien n’est en retard.");
  const later = sent.length && sent.length < BILAN_MIN
    ? `<p class="hint">À partir de ${BILAN_MIN} envois, Filon te montrera ce qui obtient des réponses (note, affinité, type de structure, site). Tu en es à ${sent.length}.</p>` : "";

  $("#stats").innerHTML = `
    <p class="stats-lead">${lead.join(" ")}</p>${later}
    <div class="charts">
      ${chartHTML("Où en sont les fiches", COLUMNS.map((c) => ({ label: `${c.hall}. ${c.title}`, value: all.filter((i) => i.status === c.id).length })), "Aucune fiche pour l’instant.")}
      ${chartHTML("Offres par note", [5, 4, 3, 2, 1].map((n) => ({ label: `${n} sur 5`, value: offers.filter((o) => o.score === n).length })), "Aucune offre notée par la veille pour l’instant.")}
      ${questionsChartHTML(offers)}
      ${contacts.length ? chartHTML("Contacts", [
        { label: "Privé", value: contacts.filter((c) => c.type === "privé").length },
        { label: "Académique", value: contacts.filter((c) => c.type === "académique").length },
        { label: "Priorité 1", value: contacts.filter((c) => c.priority === 1).length },
        { label: "Déjà contactés", value: contacts.filter((c) => !["nouveau", "a_faire"].includes(c.status)).length },
      ], "") : ""}
    </div>
    ${bilanHTML(sent, answered)}
    ${besoinsHTML()}
    ${tasteStatsHTML()}`;
}

function questionsChartHTML(offers) {
  const q = (o, k) => entry(o.id).questions?.[k];
  const asked = (k) => offers.filter((o) => q(o, k)).length;
  if (!asked("duree") && !asked("paie")) return "";
  return `<section class="chart"><h2>Questions aux recruteurs</h2>${bars([
    { label: "Durée demandée", value: asked("duree") },
    { label: "Durée acceptée", value: offers.filter((o) => q(o, "duree")?.etat === "oui").length },
    { label: "Durée refusée", value: offers.filter((o) => q(o, "duree")?.etat === "non").length },
    { label: "Rémunération demandée", value: asked("paie") },
    { label: "Montant obtenu", value: offers.filter((o) => q(o, "paie")?.montant != null).length },
  ])}</section>`;
}

/* ---------- what gets answers: do the veille's score and the sort's affinity predict them? ---------- */
const SENT_TEXT = /^(Candidature envoyée|Premier message envoyé)$/;
const ANSWER_TEXT = /^(Réponse reçue|Clos : (refus|acceptée))$/;
/** Days from the first sending to the first answer, from the history the app writes when a card moves. */
function answerDelay(item) {
  const h = [...(entry(item.id).history || [])].sort((a, b) => String(a.date).localeCompare(String(b.date)));
  const sent = h.find((x) => SENT_TEXT.test(x.text));
  const ans = sent && h.find((x) => ANSWER_TEXT.test(x.text) && x.date >= sent.date);
  return ans ? daysBetween(sent.date, ans.date) : null;
}
const BILAN_MIN = 6;
function bilanHTML(sent, answered) {
  if (sent.length < BILAN_MIN) {
    return "";      // said in one line under the summary, not as an empty section
  }
  const got = new Set(answered.map((i) => i.id));
  const interview = (i) => i.status === "discussion" || (entry(i.id).journal || []).length > 0 || entry(i.id).closeReason === "acceptée";
  const tagsOf = (i) => state.data.tags?.[i.id] || {};
  const site = (i) => (i.kind === "contact" ? "contact direct" : (hostOf(i.url).replace(/^(www|jobs|careers|apply|boards|job-boards)\./, "") || "sans lien"));
  const band = (i) => { const a = affinityOf(i.id); return !a?.known ? "affinité inconnue" : a.percent >= 60 ? "60 % et plus" : a.percent >= 45 ? "45 à 59 %" : "moins de 45 %"; };
  const groups = [
    ["Note de la veille", (i) => (i.kind !== "offre" ? null : i.score == null ? "sans note" : i.score >= 5 ? "5 sur 5" : i.score === 4 ? "4 sur 5" : "3 et moins")],
    ["Affinité du tri", (i) => (i.kind === "offre" ? band(i) : null)],
    ["Type de structure", (i) => (i.kind === "offre" ? (tagsOf(i).structure ? tagLabel(tagsOf(i).structure) : "non étiquetée") : i.type || "contact")],
    ["Canal", site],
  ];
  const table = ([title, keyOf]) => {
    const rows = new Map();
    sent.forEach((i) => {
      const k = keyOf(i);
      if (k == null) return;
      const r = rows.get(k) || { label: k, n: 0, rep: 0, ent: 0 };
      r.n += 1; r.rep += got.has(i.id) ? 1 : 0; r.ent += interview(i) ? 1 : 0;
      rows.set(k, r);
    });
    const list = [...rows.values()].filter((r) => r.n >= 2).sort((a, b) => b.n - a.n).slice(0, 6);
    if (list.length < 2) return "";
    return `<section class="chart"><h3>${title}</h3><table class="bilan-table">
      <thead><tr><th scope="col"><span class="visually-hidden">Groupe</span></th><th scope="col">Envois</th><th scope="col">Réponses</th><th scope="col">Entretiens</th></tr></thead>
      <tbody>${list.map((r) => `<tr><th scope="row">${esc(r.label)}</th><td>${r.n}</td>
        <td><span class="bilan-rate"><span class="bar-track" aria-hidden="true"><span class="bar-fill" style="width:${Math.round((r.rep / r.n) * 100)}%"></span></span><span>${r.rep}${r.n >= 3 ? ` <span class="muted">(${Math.round((r.rep / r.n) * 100)} %)</span>` : ""}</span></span></td>
        <td>${r.ent}</td></tr>`).join("")}</tbody></table></section>`;
  };
  // one sentence, only when the groups are big enough to say something
  const rate = (list) => (list.length ? list.filter((i) => got.has(i.id)).length / list.length : 0);
  const top = sent.filter((i) => i.kind === "offre" && i.score >= 5), rest = sent.filter((i) => i.kind === "offre" && i.score != null && i.score < 5);
  let verdict = "Il faut au moins trois envois par groupe pour comparer : pour l’instant, ces chiffres sont indicatifs.";
  if (top.length >= 3 && rest.length >= 3) {
    const a = Math.round(rate(top) * 100), b = Math.round(rate(rest) * 100);
    verdict = a > b + 10 ? `Les offres notées 5 obtiennent ${a} % de réponses, contre ${b} % pour les autres : la note de la veille vise juste.`
      : a + 10 < b ? `Les offres notées 5 obtiennent ${a} % de réponses, contre ${b} % pour les autres : la note ne prédit pas les réponses. Regarde ce qui marche ci-dessous, et dis-le dans ton profil pour que la veille ajuste son barème.`
        : `Les offres notées 5 et les autres obtiennent à peu près autant de réponses (${a} % et ${b} %).`;
  }
  const delays = sent.map(answerDelay).filter((d) => d != null).sort((a, b) => a - b);
  const median = delays.length ? delays[Math.floor((delays.length - 1) / 2)] : null;
  const tables = groups.map(table).join("");
  return `
    <section class="needs bilan">
      <h2>Ce qui obtient des réponses</h2>
      <p class="hint">Est-ce que la note de la veille et l’affinité du tri annoncent vraiment les réponses ? Une réponse, c’est un entretien, un refus ou une acceptation ; un entretien, une fiche passée « En discussion » ou avec un journal d’entretien.</p>
      <p class="needs-todo">${esc(verdict)}${median != null ? ` Délai de réponse médian : ${plural(median, "jour", "jours")} (sur ${plural(delays.length, "réponse", "réponses")}), la relance automatique part à ${FOLLOW_UP_DAYS} jours.` : ""}</p>
      ${tables ? `<div class="bilan-grid">${tables}</div>` : ""}
    </section>`;
}

/* ---------- profil ---------- */
let profilDirty = false;
async function loadProfil() {
  try {
    const { text } = await api("/api/profil");
    $("#profil-text").value = text;
    $("#profil-preview").innerHTML = markdown(text);
    profilDirty = false;
    $("#profil-state").textContent = "";
  } catch (err) {
    $("#profil-state").textContent = `Lecture impossible : ${err.message}`;
  }
}
function setupProfil() {
  const ta = $("#profil-text");
  const preview = debounce(() => { $("#profil-preview").innerHTML = markdown(ta.value); }, 200);
  ta.addEventListener("input", () => { profilDirty = true; $("#profil-state").textContent = "Modifications non enregistrées"; preview(); });
  const save = async () => {
    try { await api("/api/profil", { text: ta.value }); profilDirty = false; $("#profil-state").textContent = "Enregistré"; toast("Profil enregistré"); }
    catch (err) { $("#profil-state").textContent = `Échec : ${err.message}`; }
  };
  $("#profil-save").addEventListener("click", save);
  ta.addEventListener("keydown", (e) => { if ((e.ctrlKey || e.metaKey) && e.key === "s") { e.preventDefault(); save(); } });
  window.addEventListener("beforeunload", (e) => { if (profilDirty) { e.preventDefault(); e.returnValue = ""; } });
  window.addEventListener("pagehide", flushSaves);   // in a browser tab: best effort
}

/* ---------- views ---------- */
function showView(view, { push = true } = {}) {
  if (state.view === "profil" && view !== "profil" && profilDirty
      && !confirm("Le profil a des modifications non enregistrées. Quitter quand même ?")) {
    if (!push) history.pushState(null, "", "#profil");
    return;
  }
  if (view !== "profil") profilDirty = false;
  state.view = view;
  document.querySelectorAll(".tab").forEach((t) => t.setAttribute("aria-current", t.dataset.view === view ? "page" : "false"));
  document.querySelectorAll(".view").forEach((v) => (v.hidden = v.id !== `view-${view}`));
  if (view !== "board" && state.openId) closePanel();
  if (view === "board") renderBoard();
  if (view === "digests") {
    renderOnlineStatus();
    const h = state.data.reglages?.veille_horaires;
    $("#veille-hint").textContent = h ? `La veille passe : ${h}.` : "La veille passe aux horaires de tes tâches planifiées dans Claude Code.";
    renderWatchStatus();
    if (state.watchOpen) renderWatch();
    else if (!state.digest && state.data.digests.length) showDigest(state.data.digests[0]);
    else renderDigestList();
  }
  if (view === "entretiens") renderEntretiens();
  if (view === "stats") renderStats();
  if (view === "profil" && !profilDirty) loadProfil();
  if (view === "profil") renderProfilNeeds();
  if (view === "setup") renderSetup();
  if (push && location.hash.slice(1) !== view) history.pushState(null, "", `#${view}`);
}

/* ---------- theme ---------- */
const THEMES = ["auto", "light", "dark"];
const THEME_LABEL = { auto: "automatique", light: "clair", dark: "sombre" };
const THEME_ICON = { auto: icons.auto, light: icons.sun, dark: icons.moon };
function applyTheme(t) {
  if (t === "auto") delete document.documentElement.dataset.theme; else document.documentElement.dataset.theme = t;
  localStorage.setItem("filon-theme", t);
  const b = $("#theme-btn");
  b.innerHTML = THEME_ICON[t];
  b.setAttribute("aria-label", `Thème ${THEME_LABEL[t]}, changer`);
  b.title = `Thème ${THEME_LABEL[t]} (cliquer pour changer)`;
}

/* ---------- keyboard ---------- */
/** Typing text somewhere: a checkbox or a radio with focus does not count. */
function typing() { return document.activeElement?.matches?.('textarea, select, input:not([type="checkbox"], [type="radio"])') ?? false; }
function setupKeys() {
  document.addEventListener("keydown", (e) => {
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    if (document.querySelector("dialog[open]") || document.body.classList.contains("tri-on") || state.view === "setup") return;
    if (e.key === "Escape" && state.openId) { closePanel(); return; }
    if (state.view !== "board" || typing()) return;
    if (e.key === "/") { e.preventDefault(); $("#search").focus(); return; }
    if (e.key === "j" || e.key === "k") {
      const order = visibleOrder();
      if (!order.length) return;
      const i = order.findIndex((x) => x.id === state.openId);
      const next = i < 0 ? 0 : (i + (e.key === "j" ? 1 : -1) + order.length) % order.length;
      e.preventDefault();
      openPanel(order[next].id);
      return;
    }
    if (state.openId && /^[1-6]$/.test(e.key)) {
      e.preventDefault();
      moveTo(state.openId, COLUMNS[Number(e.key) - 1].id);
    }
  });
}

/* ---------- boot ---------- */
function measureMasthead() {
  const h = $(".masthead").getBoundingClientRect().height;
  document.documentElement.style.setProperty("--mh", `${Math.round(h)}px`);
}

async function refresh() { state.data = await api("/api/state"); renderBrand(); }
const refreshItems = refresh;

function renderBrand() {
  const r = state.data.reglages || {};
  const kind = { stage: "stage", alternance: "alternance", emploi: "premier emploi" }[r.recherche] || "candidatures";
  $(".brand-sub").textContent = state.data.periode ? `${kind} de ${state.data.periode}` : "candidatures";
}

/** ?fiche=o-12 (from a desktop notification): open that card. Also callable from Filon's window. */
function openFromLink(id) {
  if (!id || !itemById(id)) return;
  if (tri.open) closeTri();             // the card asked for comes first
  if (state.view !== "board") showView("board");
  openPanel(id);
}
window.filonOpen = openFromLink;

async function boot() {
  applyTheme(localStorage.getItem("filon-theme") || "auto");
  measureMasthead();
  new ResizeObserver(() => { measureMasthead(); fitColumns(); }).observe($(".masthead"));
  window.addEventListener("resize", debounce(fitColumns, 100));

  try {
    await refresh();
  } catch (err) {
    $("#main").innerHTML = `<div class="prose"><h1>Filon ne répond pas</h1><p>Relance l’app depuis le menu des applications (« Filon »). Détail : ${esc(err.message)}.</p></div>`;
    return;
  }
  state.prevVisit = state.data.suivi.last_visit;
  const prev = state.prevVisit?.slice(0, 10);
  $("#digest-dot").hidden = !(prev && state.data.digests.some((n) => (digestDate(n) || "") > prev));
  api("/api/visit", {}).catch(() => {});

  $("#theme-btn").addEventListener("click", () => {
    const cur = localStorage.getItem("filon-theme") || "auto";
    applyTheme(THEMES[(THEMES.indexOf(cur) + 1) % THEMES.length]);
  });

  document.querySelectorAll(".tab[data-view]").forEach((t) => t.addEventListener("click", () => showView(t.dataset.view)));
  window.addEventListener("popstate", () => {
    const v = location.hash.slice(1);
    showView(VIEWS.includes(v) ? v : "board", { push: false });
  });
  document.querySelectorAll("[data-kind]").forEach((b) => b.addEventListener("click", () => {
    state.kind = b.dataset.kind;
    document.querySelectorAll("[data-kind]").forEach((x) => x.setAttribute("aria-checked", x === b));
    renderBoard();
  }));
  $("#search").addEventListener("input", debounce((e) => { state.query = e.target.value.trim(); renderBoard(); }, 120));
  $("#show-closed").addEventListener("change", (e) => { state.showClosed = e.target.checked; renderBoard(); });
  $("#pay-filter").addEventListener("change", (e) => { state.pay = e.target.value; renderBoard(); });
  $("#filters-reset").addEventListener("click", () => {
    state.kind = "all"; state.pay = "all"; state.showClosed = false;
    document.querySelectorAll("[data-kind]").forEach((x) => x.setAttribute("aria-checked", x.dataset.kind === "all"));
    $("#pay-filter").value = "all"; $("#show-closed").checked = false;
    setSort("auto");
  });

  $("#board").addEventListener("click", (e) => {
    if (e.target.closest("[data-show-closed]")) { $("#show-closed").checked = true; state.showClosed = true; renderBoard(); return; }
    if (e.target.closest("summary")) return;
    const card = e.target.closest(".card");
    if (card) openPanel(card.dataset.id);
  });
  $("#board").addEventListener("toggle", (e) => {
    const g = e.target.closest?.("[data-group]");
    if (g) (g.open ? state.foldedGroups.delete(g.dataset.group) : state.foldedGroups.add(g.dataset.group));
  }, true);
  $("#table").addEventListener("click", (e) => {
    const s = e.target.closest("[data-sort]");
    if (s) return setSort(s.dataset.sort, { toggle: true });
    const row = e.target.closest("tr[data-id]");
    if (row) openPanel(row.dataset.id);
  });
  document.querySelectorAll("[data-layout]").forEach((b) => b.addEventListener("click", () => setLayout(b.dataset.layout)));
  const sortSelect = $("#sort-select");
  sortSelect.innerHTML = Object.entries(SORTS).map(([k, v]) => `<option value="${k}">${v.label}</option>`).join("");
  if (!SORTS[state.sort]) state.sort = "auto";
  sortSelect.value = state.sort;
  sortSelect.addEventListener("change", () => setSort(sortSelect.value));
  document.querySelectorAll("[data-layout]").forEach((x) => x.setAttribute("aria-checked", x.dataset.layout === state.layout));
  $("#agenda").addEventListener("click", (e) => {
    if (e.target.closest("[data-today-more]")) { state.todayOpen = !state.todayOpen; renderAgenda(); $("#agenda [data-today-more]")?.focus(); return; }
    const b = e.target.closest("[data-open]");
    if (b) openPanel(b.dataset.open);
  });
  // the filters menu closes like any menu: a click elsewhere, or Escape
  const filters = $("#filters");
  document.addEventListener("click", (e) => { if (filters.open && !filters.contains(e.target)) filters.open = false; });
  filters.addEventListener("keydown", (e) => { if (e.key === "Escape" && filters.open) { e.stopPropagation(); filters.open = false; filters.querySelector("summary").focus(); } });
  $("#digest-list").addEventListener("click", (e) => {
    const b = e.target.closest("[data-digest]");
    if (b) { showDigest(b.dataset.digest); $("#digest-body").focus(); }
  });
  // the veille may have written new files while the tab was in the background
  document.addEventListener("visibilitychange", async () => {
    if (document.visibilityState !== "visible" || state.openId || profilDirty) return;
    try {
      await refresh();
      if (state.view === "board") renderBoard();
      if (state.view === "stats") renderStats();
      if (state.view === "entretiens" && !ent.practice) renderEntretiens();
      triAfterRefresh();
    } catch { /* offline */ }
  });

  setupDnD();
  setupPanelClicks();
  setupProfil();
  setupKeys();
  const initial = location.hash.slice(1);
  const configured = !!state.data.reglages?.configure_le;
  showView(!configured ? "setup" : VIEWS.includes(initial) ? initial : "board", { push: false });
  const fiche = new URLSearchParams(location.search).get("fiche");
  setupTri();
  setupPrep();
  setupSetup();
  setupOutils();
  setupEntretiens();
  setupCapture();
  if (fiche && configured) {
    history.replaceState(null, "", location.pathname + location.hash);
    openFromLink(fiche);
  }
}

boot();
