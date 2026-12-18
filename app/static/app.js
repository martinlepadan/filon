"use strict";

/* ==========================================================================
   Filon : client
   ========================================================================== */

/** Each step is a hall of the catalogue: its letter prefixes the code of every card in it (A1, A2…). */
const COLUMNS = [
  { id: "nouveau", hall: "A", title: "Nouveau", desc: "Ajouté par la veille" },
  { id: "a_faire", hall: "B", title: "Cette semaine", desc: "Cinq fiches au plus : les candidatures ou messages de la semaine" },
  { id: "envoye", hall: "C", title: "Envoyé", desc: "En attente de réponse" },
  { id: "relance", hall: "D", title: "Relancé", desc: "Deuxième message parti" },
  { id: "discussion", hall: "E", title: "En discussion", desc: "Réponse, entretien" },
  { id: "clos", hall: "F", title: "Clos", desc: "Refus, sans suite, écarté, accepté" },
];
const COLUMN_BY_ID = Object.fromEntries(COLUMNS.map((c) => [c.id, c]));
const FOLLOW_UP_DAYS = 10;
/** After « Fait » on an action while waiting for an answer, the next point comes this many days later. */
const NEXT_STEP_DAYS = 7;
/** « Cette semaine » holds this many cards at most: more is said, not refused. */
const WEEK_MAX = 5;
/** A kept offer that waited this long in the Sélection, with nothing planned, is offered to the sweep. */
const STALE_DAYS = 21;
/** The Sélection shows its first offers, the others are folded, grouped by structure. */
const SELECTION_TOP = 6;
const VIEWS = ["board", "entretiens", "digests", "stats", "profil", "setup"];
const VIEW_TITLES = { board: "Candidatures", entretiens: "Entretiens", digests: "Veille", stats: "Statistiques", profil: "Profil", setup: "Configuration" };

/** The sort is kept as « key:direction » (« pay:-1 »); older saves hold the key alone. */
function savedSort() {
  const [key, dir] = String(localStorage.getItem("filon-sort") || "auto").split(":");
  return { sort: key || "auto", sortDir: dir === "-1" ? -1 : 1 };
}

const state = {
  data: null,          // server state
  prevVisit: null,     // last visit before this session (for "new" dots)
  kind: "all",
  pay: "all",          // "all", "ok" (at least the threshold), "inconnue"
  query: "",
  showClosed: false,
  showContacts: false, // contacts not written to yet: off the board, counted, unless asked for
  layout: ["table", "orgs"].includes(localStorage.getItem("filon-layout")) ? localStorage.getItem("filon-layout") : "kanban",
  ...savedSort(),
  foldedGroups: new Set(["reserve", "sel-more"]),
  openId: null,
  view: "board",
  digest: null,
  watchOpen: false,    // Veille view: the followed companies instead of a digest
  todayOpen: false,    // the whole list under the route of the day
  codes: {},           // id -> catalogue code (A1…), set by each board render, whatever the layout
};

/* ---------- utils ---------- */
const $ = (sel, root = document) => root.querySelector(sel);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
/** French typography: no line break before an en dash. */
const typo = (s) => String(s ?? "").replace(/ – /g, " – ");

const pad2 = (n) => String(n).padStart(2, "0");
/** A local day as ISO, built from its own fields: toISOString goes through UTC and shifts the day
    around midnight, or all day long east of UTC+12. */
function isoDay(d) { return `${d.getFullYear()}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())}`; }
/** The server's day at the last refresh, moved on by the days the local clock has turned since:
    a window left open overnight says « today » for the right day, even before it reloads. */
let todayBase = null;   // { server, local }
function todayISO() {
  const local = isoDay(new Date());
  const server = state.data?.today;
  if (!server) return local;
  if (todayBase?.server !== server) todayBase = { server, local };
  return todayBase.local === local ? server : addDays(server, daysBetween(todayBase.local, local));
}
function addDays(iso, n) {
  const d = new Date(iso + "T12:00:00");
  d.setDate(d.getDate() + n);
  return isoDay(d);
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

/* ---------- toast with optional undo ----------
   An undo stays 10 s, paused while the pointer or the keyboard is on the toast, and Ctrl+Z
   reaches it from anywhere outside a text field. Once gone, its button leaves the page. */
const TOAST_MS = 2600, TOAST_UNDO_MS = 10000;
let toastTimer, toastUndo = null;
function toast(msg, undo) {
  const el = $("#toast");
  toastUndo = undo || null;
  el.innerHTML = `<span>${esc(msg)}</span>${undo ? '<button type="button" aria-keyshortcuts="Control+Z">Annuler <span class="toast-key">(Ctrl+Z)</span></button>' : ""}`;
  el.querySelector("button")?.addEventListener("click", runUndo, { once: true });
  const tray = $("#compare-tray");       // never over the compare bar, which sits at the same place
  el.style.bottom = tray && !tray.hidden ? `${Math.round(tray.getBoundingClientRect().height) + 34}px` : "";
  el.classList.add("show");
  armToast(undo ? TOAST_UNDO_MS : TOAST_MS);
}
function armToast(ms) { clearTimeout(toastTimer); toastTimer = setTimeout(hideToast, ms); }
function hideToast() {
  const el = $("#toast");
  if (el.matches(":hover, :focus-within")) return armToast(1500);
  el.classList.remove("show");
  toastUndo = null;
  setTimeout(() => { if (!el.classList.contains("show")) el.innerHTML = ""; }, 300);
}
async function runUndo() {
  const undo = toastUndo;
  if (!undo) return;
  toastUndo = null;
  const lost = $("#toast").contains(document.activeElement);
  $("#toast").classList.remove("show");
  try { await undo(); toast("Annulé"); } catch (err) { toast(`Échec de l’annulation : ${err.message}`); }
  if (lost && !document.activeElement?.closest?.("main, #panel")) $("#status-select")?.focus();
}

/** The server's own message for a failed call ({error: "…"}), whatever key it uses. */
function serverMessage(data) {
  const m = data?.error ?? data?.erreur ?? data?.message ?? data?.detail;
  return typeof m === "string" ? m : typeof m?.message === "string" ? m.message : "";
}
/** JSON by default, text with { text: true }. « serveur injoignable » only when nothing answered;
    otherwise the server's own message (« erreur interne : … » for a 500). While the veille writes
    (503, occupe), the call is tried again a few times. A 409 says the files changed under Filon:
    a card saved elsewhere comes back as the server has it, anything else reloads the state.
    Any answer may carry dataErrors, the problems found in the data files: the banner follows. */
const BUSY_TRIES = 3, BUSY_WAIT = 1500;
async function api(path, body, { text = false } = {}) {
  const opts = body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
  for (let attempt = 1; ; attempt++) {
    let res;
    try { res = await fetch(path, opts); } catch { throw new Error("serveur injoignable"); }
    if (text && res.ok) return res.text();
    const raw = await res.text().catch(() => "");
    let data = {};
    try { data = raw ? JSON.parse(raw) : {}; } catch { /* not JSON: an error page */ }
    if (Array.isArray(data?.dataErrors) && state.data && path !== "/api/state") {
      state.data.dataErrors = data.dataErrors;
      renderDataErrors();
    }
    if (res.ok) return data;
    if (res.status === 503 && data.occupe && attempt < BUSY_TRIES) {
      await new Promise((ok) => setTimeout(ok, BUSY_WAIT));
      continue;
    }
    const msg = serverMessage(data) || `erreur ${res.status}`;
    if (res.status === 409) onConflict(data, msg);
    const err = new Error(msg);
    Object.assign(err, { status: res.status, internal: !!data.interne, busy: !!data.occupe });
    throw err;
  }
}
const apiText = (path) => api(path, undefined, { text: true });

/** After the caller has said « Échec… » (a moment later, so this toast is the one that stays). */
let conflictTimer = null;
function onConflict(data, msg) {
  if (conflictTimer) return;
  const said = msg.replace(/[.\s]+$/, "");
  conflictTimer = setTimeout(async () => {
    try {
      if (data.conflit && data.entry && state.data) {
        // the card was changed elsewhere: shown as saved there; what is being typed stays on screen
        state.data.suivi.items[data.conflit] = data.entry;
        renderBoard();
        if (state.openId === data.conflit) renderPanel();
        toast(`${said}. La fiche est revenue telle qu’enregistrée : refais ta dernière modification si besoin.`);
      } else {
        await reloadState();
        toast(`${said}. Filon a rechargé tes données : vérifie ta dernière modification.`);
      }
    } catch (err) {
      toast(`${said}. Recharge la page (${err.message}).`);
    } finally { conflictTimer = null; }
  }, 60);
}

/** Copy, or select the text so Ctrl+C does it when the clipboard is refused. */
async function copyText(text, fallbackEl, done = "Texte copié") {
  try { await navigator.clipboard.writeText(text); toast(done); }
  catch { fallbackEl?.select?.(); toast("Texte sélectionné : Ctrl+C pour copier"); }
}

/** One polite region for what changes without moving the focus (search results, a new view). */
function announce(text) {
  let el = $("#sr-status");
  if (!el) {
    el = document.createElement("div");
    el.id = "sr-status";
    el.className = "visually-hidden";
    el.setAttribute("role", "status");
    document.body.append(el);
  }
  el.textContent = "";
  setTimeout(() => { el.textContent = text; }, 30);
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
/** The entry itself, created if needed: what is typed goes in at once, before the server answers. */
function localEntry(id) { return (state.data.suivi.items[id] ||= {}); }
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
/** Words in French order (« Éole » before « Zeta », « 2 » before « 10 »), numbers as numbers. */
const textOrder = new Intl.Collator("fr", { sensitivity: "base", numeric: true });
const cmpKey = (x, y) => (typeof x === "string" && typeof y === "string" ? textOrder.compare(x, y) : x < y ? -1 : x > y ? 1 : 0);
function compare(a, b) {
  const sort = SORTS[state.sort] || SORTS.auto;
  const ka = [...sort.keys(a), fr(a.title)], kb = [...sort.keys(b), fr(b.title)];
  for (let n = 0; n < ka.length; n++) {
    const c = cmpKey(ka[n], kb[n]);
    if (c) return n === 0 ? c * state.sortDir : c;
  }
  return 0;
}
/** Nouveau is split into groups when sorted by note, so a long list stays readable. */
function grouped(col) { return col === "nouveau" && (state.sort === "auto" || state.sort === "note") && state.sortDir === 1; }
/** Kept at the sort (« Garder » or « Coup de cœur ») but still in Nouveau: shown above the offers not sorted yet. */
function isKept(item) {
  if (typeof keptAtTri === "function") return !!keptAtTri(item);     // tri.js says it when it can
  return item.status === "nouveau" && item.kind === "offre" && ["oui", "coeur"].includes(state.data.gouts?.swipes?.[item.id]?.choice);
}
/** A contact not written to yet: it waits off the board, counted, until asked for (or the Contacts filter). */
const isWaitingContact = (i) => i.kind === "contact" && i.status === "nouveau";
const onBoard = (i) => state.showContacts || state.kind === "contact" || !isWaitingContact(i);
/** Why a kept offer looks over: its posting is gone, its deadline passed, or it waited 3 weeks with
    nothing planned. null when it is still worth keeping. */
function staleReason(item) {
  if (!isKept(item)) return null;
  if (typeof isGone === "function" && isGone(item)) return "annonce retirée";
  if (item.deadline && item.deadline < todayISO()) return "date limite passée";
  const since = (state.data.gouts?.swipes?.[item.id]?.date || "").slice(0, 10);
  if (since && daysBetween(since, todayISO()) >= STALE_DAYS && !entry(item.id).nextAction?.date) return "gardée depuis 3 semaines sans suite";
  return null;
}
function columnItems(colId, visible) {
  const list = visible.filter((i) => i.status === colId).sort(compare);
  if (grouped(colId)) list.sort((a, b) => tier(a) - tier(b) || compare(a, b));
  return colId === "nouveau" ? list.sort((a, b) => isKept(b) - isKept(a)) : list;   // stable: the order above stays inside each part
}
function tableItems() {
  const list = items().filter((i) => matches(i) && (state.showClosed || i.status !== "clos"));
  return state.sort === "auto" ? list.sort((a, b) => stageIndex(a) - stageIndex(b) || compare(a, b)) : list.sort(compare);
}

function visibleOrder() {
  if (state.layout === "table") return tableItems();
  if (state.layout === "orgs") return orgGroups().flatMap((g) => g.list);
  const visible = items().filter((i) => matches(i) && onBoard(i));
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
/** « gardée »: kept at the sort, still waiting in Nouveau (a coup de cœur already has its circle). */
function keptHTML(item) {
  if (!isKept(item) || isLoved(item)) return "";
  const when = state.data.gouts?.swipes?.[item.id]?.date;
  return `${SEP}<span class="dup-pill" title="Gardée au tri${when ? ` le ${esc(dayLabel(when))}` : ""}">gardée</span>`;
}
/** A step the data file holds but Filon does not know (the card waits in a column meanwhile). */
function unknownStepHTML(item) {
  if (!item.statutInconnu) return "";
  return `${SEP}<span class="gone-pill"${item.line ? ` title="Ligne ${esc(item.line)} du fichier"` : ""}>statut du fichier non reconnu : « ${esc(item.statutInconnu)} »</span>`;
}
/** The word « nouvelle » for what arrived since the last visit: a printed mention, read with the card. */
const NEW_WORD = '<span class="new-word" title="Arrivée depuis ta dernière visite">nouvelle</span>';

/** A cell of the catalogue, always in the same order: a top line (code; « Contact » and the note
    on the right), the title, the structure, place and pay, the next thing to do.
    Affinity, links and the rest are in the panel. A screen reader hears the title first, then
    what the top line shows. */
function cardHTML(item) {
  const n = nextAction(item);
  const facts = [esc(placeShort(item))];
  if (item.kind === "offre") facts.push(item.payMin == null ? "paie inconnue" : esc(item.pay));
  if (kindHTML(item)) facts.push(kindHTML(item));
  const flags = `${onlineHTML(item)}${item.doublons?.length ? `${SEP}<span class="dup-pill" title="Même offre vue ailleurs ? ${esc(item.doublons.join(", "))}">doublon ?</span>` : ""}${repostPillHTML(item)}${keptHTML(item)}${unknownStepHTML(item)}`;
  const u = n ? urgency(n.date) : "";
  const nextHTML = n
    ? `<div class="next wrap ${u ? "is-" + u : ""}"><span class="label">${esc(n.label)}</span><span class="when">${relative(n.date)}</span></div>`
    : "";
  const fresh = isNew(item);
  const said = [fresh ? "nouvelle" : "", item.kind === "contact" ? "contact" : "",
    item.kind === "offre" ? (item.score != null ? `note ${item.score} sur 5` : "") : item.priority != null ? `priorité ${item.priority}` : ""].filter(Boolean);
  const code = state.codes[item.id];
  return `
    <article class="card ${item.status === "clos" ? "closed" : ""} ${isLoved(item) ? "loved" : ""} ${state.openId === item.id ? "current" : ""}" data-id="${item.id}">
      <div class="card-top" aria-hidden="true">
        ${code ? `<span class="card-code">${code}</span>` : ""}${fresh ? NEW_WORD : ""}
        ${item.kind === "contact" ? '<span class="kind">Contact</span>' : ""}
        ${scoreHTML(item)}
      </div>
      <h3 class="card-title"><button class="card-open" type="button" aria-expanded="${state.openId === item.id}">${esc(typo(item.title))}</button>${isLoved(item) ? '<span class="visually-hidden">, coup de cœur</span>' : ""}</h3>
      ${said.length ? `<p class="visually-hidden">${said.join(", ")}</p>` : ""}
      <p class="card-org">${esc(item.org)}</p>
      <div class="card-meta">${facts.filter(Boolean).join(SEP)}${flags}</div>
      ${nextHTML}
    </article>`;
}

function groupHTML(id, title, hint, list, forceOpen) {
  const isOpen = !state.foldedGroups.has(id) || forceOpen || list.some((i) => i.id === state.openId);
  return `<details class="group" data-group="${id}" ${isOpen ? "open" : ""}>
      <summary class="group-head" title="${esc(hint)}"><span>${title}</span><span class="group-count">${list.length}</span></summary>
      <div class="group-body">${list.map(cardHTML).join("")}</div>
    </details>`;
}
function groupsHTML(colItems) {
  return GROUPS.map((g, n) => {
    const list = colItems.filter((i) => tier(i) === n);
    return list.length ? groupHTML(g.id, g.title, g.hint, list) : "";
  }).join("");
}
/** Nouveau: what the sort has not seen yet, then the Sélection (the offers kept at the sort). */
function nouveauHTML(colItems) {
  const kept = colItems.filter(isKept).sort((a, b) => isLoved(b) - isLoved(a));   // stable: the sort above stays inside
  const rest = colItems.filter((i) => !isKept(i));
  const long = grouped("nouveau") && rest.length > 6;
  const toSort = !rest.length ? ""
    : !kept.length ? (long ? groupsHTML(rest) : rest.map(cardHTML).join(""))
    : long ? groupsHTML(rest) : groupHTML("untriaged", "À trier", "Offres que le tri n’a pas encore vues", rest);
  return toSort + selectionHTML(kept);
}

/** One line of the Sélection: title and note, then structure, place and pay. Held and dropped like a card. */
function miniHTML(item, { withOrg = true } = {}) {
  const code = state.codes[item.id];
  const compared = typeof compareHas === "function" && compareHas(item.id);
  const facts = [withOrg ? esc(orgShort(item)) : "", esc(placeShort(item)), item.payMin == null ? "" : esc(item.pay)].filter(Boolean);
  return `
    <article class="card mini ${isLoved(item) ? "loved" : ""} ${state.openId === item.id ? "current" : ""}" data-id="${item.id}">
      <div class="mini-line">
        ${code ? `<span class="card-code" aria-hidden="true">${code}</span>` : ""}
        <h3 class="card-title"><button class="card-open" type="button" aria-expanded="${state.openId === item.id}">${esc(typo(item.title))}</button>${isLoved(item) ? '<span class="visually-hidden">, coup de cœur</span>' : ""}</h3>
        ${scoreHTML(item)}
      </div>
      <div class="mini-meta">
        <span class="mini-facts">${facts.join(SEP)}${onlineHTML(item)}</span>
        <button class="mini-compare" type="button" data-compare="${item.id}" aria-pressed="${compared}" title="Comparer cette offre à deux autres au plus">${compared ? "comparée" : "comparer"}</button>
      </div>
    </article>`;
}

/** The Sélection: the offers kept at the sort, loved ones first, then by note. The first ones are shown,
    the others folded and grouped by structure; above them, the sweep of those that look over. */
function selectionHTML(kept) {
  if (!kept.length) return "";
  const top = kept.slice(0, SELECTION_TOP), more = kept.slice(SELECTION_TOP);
  const stale = kept.filter(staleReason);
  const byOrg = new Map();
  more.forEach((i) => { const k = orgShort(i); byOrg.set(k, [...(byOrg.get(k) || []), i]); });
  const open = !state.foldedGroups.has("sel-more") || more.some((i) => i.id === state.openId);
  return `
    <section class="selection" aria-labelledby="sel-title">
      <h3 class="sel-title" id="sel-title" tabindex="-1">Sélection <span class="group-count">${kept.length}</span></h3>
      ${stale.length ? sweepHTML(stale) : ""}
      <div class="group-body">${top.map((i) => miniHTML(i)).join("")}</div>
      ${more.length ? `<details class="group sel-more" data-group="sel-more" ${open ? "open" : ""}>
        <summary class="group-head"><span>${more.length} autres, par structure</span></summary>
        <div class="group-body">${[...byOrg].map(([org, list]) => `<p class="sel-org">${esc(org)}${list.length > 1 ? ` <span>${list.length}</span>` : ""}</p>${list.map((i) => miniHTML(i, { withOrg: false })).join("")}`).join("")}</div>
      </details>` : ""}
    </section>`;
}

function sweepHTML(stale) {
  const why = {};
  stale.forEach((i) => { const r = staleReason(i); why[r] = (why[r] || 0) + 1; });
  return `<div class="sweep" role="note">
      <p>${plural(stale.length, "offre gardée semble passée", "offres gardées semblent passées")} (${Object.entries(why).map(([r, n]) => `${r} : ${n}`).join(", ")}).</p>
      <details class="sweep-list"><summary>Lesquelles</summary><ul>${stale.map((i) => `<li><button class="linkish" type="button" data-open="${i.id}">${esc(orgShort(i))} : ${esc(typo(i.title))}</button></li>`).join("")}</ul></details>
      <button class="btn small" type="button" data-sweep>${stale.length > 1 ? `Clore ces ${stale.length} offres` : "Clore cette offre"}</button>
    </div>`;
}

/** « Cette semaine » empty: the first three of the Sélection, each one click away from it. */
function weekEmptyHTML(visible, filtered) {
  const picks = visible.filter((i) => isKept(i) && !staleReason(i))
    .sort((a, b) => isLoved(b) - isLoved(a) || rank(a) - rank(b) || nextDate(a).localeCompare(nextDate(b))).slice(0, 3);
  if (filtered || !picks.length) return `<div class="column-empty">${filtered ? "Aucun résultat" : `Glisse ici ce que tu fais cette semaine (${WEEK_MAX} au plus)`}</div>`;
  return `<div class="week-empty">
      <p>Rien de prévu cette semaine. Pour commencer, le haut de ta Sélection :</p>
      <ul>${picks.map((i) => `<li><button class="linkish" type="button" data-open="${i.id}">${esc(orgShort(i))} : ${esc(typo(i.title))}</button>
        <button class="btn small" type="button" data-week="${i.id}">Cette semaine</button></li>`).join("")}</ul>
    </div>`;
}

/** Close at once the kept offers that look over; one undo puts them all back. */
async function sweepSelection() {
  await flushSaves();
  const list = items().filter((i) => i.status === "nouveau" && staleReason(i));
  if (!list.length) return;
  const today = todayISO(), done = [];
  for (const item of list) {
    const why = staleReason(item);
    const reason = why === "annonce retirée" ? "annonce retirée" : "écartée";
    const before = { closeReason: entry(item.id).closeReason ?? null, nextAction: entry(item.id).nextAction ?? null };
    try {
      const e = await saveItem(item.id, { status: "clos", closeReason: reason, nextAction: null,
        historyAdd: { date: today, text: `Clos : ${reason} (ménage de la Sélection : ${why})` } });
      item.status = "clos";
      done.push({ item, before, added: historyRef(e, (e.history || []).length - 1) });
    } catch (err) {
      toast(`Échec pour ${orgShort(item)} : ${err.message}`);
      break;
    }
  }
  rerender();
  if (!done.length) return;
  toast(`${plural(done.length, "offre close", "offres closes")}, la Sélection est à jour`, async () => {
    for (const { item, before, added } of done) {
      await saveItem(item.id, { status: "nouveau", closeReason: before.closeReason, nextAction: before.nextAction, historyRemove: added });
      item.status = "nouveau";
    }
    rerender();
  });
}

/** The line above the board: how many cards at each step, each a way to them. */
function renderOverview() {
  const el = $("#overview");
  if (!el) return;
  const all = items();
  const week = all.filter((i) => i.status === "a_faire").length;
  const parts = [
    { act: "tri", n: all.filter((i) => i.kind === "offre" && i.status === "nouveau" && !isKept(i)).length, label: "à trier", hint: "Ouvrir le tri" },
    { act: "sel", n: all.filter(isKept).length, label: "en sélection", hint: "Aller à la Sélection" },
    { act: "week", n: `${week}/${WEEK_MAX}`, label: "cette semaine", hint: "Aller à « Cette semaine »", over: week > WEEK_MAX },
    { act: "going", n: all.filter((i) => ["envoye", "relance", "discussion"].includes(i.status)).length, label: "en cours", hint: "Envoyées, relancées, en discussion" },
    { act: "contacts", n: all.filter(isWaitingContact).length, label: "contacts à écrire", hint: state.showContacts ? "Ranger les contacts" : "Montrer les contacts", pressed: state.showContacts },
    { act: "closed", n: all.filter((i) => i.status === "clos").length, label: "closes", hint: state.showClosed ? "Replier les fiches closes" : "Montrer les fiches closes", pressed: state.showClosed },
  ];
  const html = `<ul class="overview-list">${parts.map((p) => `<li><button class="ov ${p.over ? "is-over" : ""}" type="button" data-ov="${p.act}" title="${esc(p.hint)}"${p.pressed != null ? ` aria-pressed="${p.pressed}"` : ""}><strong>${p.n}</strong> ${p.label}</button></li>`).join("")}</ul>`;
  if (el.innerHTML !== html) el.innerHTML = html;
}

/** A click on the overview: to the part of the board it counts (in columns), or the tri. */
function overviewGo(act) {
  if (act === "tri") { if (typeof openTri === "function") openTri(); return; }
  if (act === "contacts") state.showContacts = !state.showContacts;
  if (act === "closed") { state.showClosed = !state.showClosed; $("#show-closed").checked = state.showClosed; }
  if (state.layout !== "kanban") setLayout("kanban"); else renderBoard();
  const target = act === "sel" ? $("#sel-title")
    : $(`#board .column[data-col="${{ week: "a_faire", going: "envoye", contacts: "nouveau", closed: "clos" }[act] || "nouveau"}"]`);
  if (!target || (act === "closed" && !state.showClosed) || (act === "contacts" && !state.showContacts)) return;
  target.scrollIntoView({ block: act === "sel" ? "start" : "nearest", inline: "nearest" });
  if (act === "contacts") target.querySelector(".column-hidden-note button, .card .card-open")?.focus({ preventScroll: true });
  else target.focus({ preventScroll: true });
}

/** The table codes follow the order of each column over every card, filters left aside, in every
    layout: a code says where the card stands, not where the search put it. */
function computeCodes() {
  state.codes = {};
  const all = items();
  COLUMNS.forEach((col) => columnItems(col.id, all).forEach((i, n) => { state.codes[i.id] = `${col.hall}${n + 1}`; }));
}

/** How many filters hide cards right now, written on the menu button. */
function renderFilterCount() {
  const n = (state.kind !== "all") + (state.pay !== "all") + state.showClosed + (state.sort !== "auto" || state.sortDir !== 1);
  $("#filters-count").textContent = n ? String(n) : "";
  $("#filters-reset").hidden = !n;
}

/** A search or a filter hides cards: the empty columns then say « Aucun résultat », not « Glisse une carte ici ». */
const isFiltered = () => !!state.query || state.kind !== "all" || state.pay !== "all";

/** The focus on a card or a row comes back to the same card once the board is drawn again. */
function keepBoardFocus() {
  const a = document.activeElement;
  const holder = a?.closest?.("#board [data-id], #table tr[data-id]");
  if (!holder) return () => {};
  const sel = `[data-id="${CSS.escape(holder.dataset.id)}"] ${a.classList.contains("row-open") ? ".row-open" : ".card-open"}`;
  return () => { if (!document.contains(a)) document.querySelector(sel)?.focus({ preventScroll: true }); };
}

function renderBoard() {
  const refocus = keepBoardFocus();
  computeCodes();
  renderFilterCount();
  const table = state.layout === "table", orgs = state.layout === "orgs";
  $("#board").hidden = table || orgs;
  $("#table").hidden = !table;
  $("#orgs").hidden = !orgs;
  renderVeilleBanner();
  renderOverview();
  if (table) renderTable();
  else if (orgs) renderOrgs();
  else renderColumns();
  renderSearchNote();
  renderAgenda();
  refocus();
}

/** With a search or a filter: one sentence above the board when nothing matches, and the number
    of cards found said to a screen reader when it changes. */
let lastFound = "";
function renderSearchNote() {
  let note = $("#search-note");
  if (!note) {
    note = document.createElement("p");
    note.id = "search-note";
    note.className = "search-note";
    $("#board").before(note);
  }
  const n = items().filter((i) => matches(i) && (state.showClosed || i.status !== "clos")).length;
  note.hidden = !(state.query && !n && state.layout !== "table");
  if (!note.hidden) note.innerHTML = `Aucune fiche pour « ${esc(state.query)} ». <button class="linkish" type="button" data-clear-search>Effacer la recherche</button>`;
  const found = isFiltered() ? `${n}` : "";
  if (found && found !== lastFound) announce(n ? plural(n, "fiche trouvée", "fiches trouvées") : "Aucune fiche trouvée");
  lastFound = found;
}

function renderColumns() {
  const board = $("#board");
  const all = items().filter(matches);
  const visible = all.filter(onBoard);
  const waiting = all.filter((i) => !onBoard(i)).length;     // contacts kept off the board
  const filtered = isFiltered();
  board.classList.toggle("closed-folded", !state.showClosed);
  board.innerHTML = COLUMNS.map((col) => {
    const colItems = columnItems(col.id, visible);
    const fold = col.id === "clos" && !state.showClosed;
    const week = col.id === "a_faire";
    let body;
    if (fold) {
      body = colItems.length
        ? `<p class="column-hidden-note">${plural(colItems.length, "fiche masquée", "fiches masquées")}. <button type="button" data-show-closed>Afficher</button></p>`
        : `<div class="column-empty">${filtered ? "Aucun résultat" : "Glisse une carte ici pour la clore"}</div>`;
    } else if (!colItems.length) {
      body = week ? weekEmptyHTML(visible, filtered)
        : `<div class="column-empty">${filtered ? "Aucun résultat" : col.id === "nouveau" ? "Rien de neuf pour l’instant" : "Glisse une carte ici"}</div>`;
    } else if (col.id === "nouveau") {
      body = nouveauHTML(colItems);
    } else {
      body = (week && colItems.length > WEEK_MAX
        ? `<p class="week-over">${colItems.length} fiches pour ${WEEK_MAX} places : renvoie les moins pressées dans « Nouveau ».</p>` : "")
        + colItems.map(cardHTML).join("");
    }
    if (col.id === "nouveau" && (waiting || state.showContacts)) {
      body += state.showContacts
        ? `<p class="column-hidden-note">Contacts à écrire affichés. <button type="button" data-show-contacts>Les ranger</button></p>`
        : `<p class="column-hidden-note">${plural(waiting, "contact à écrire rangé", "contacts à écrire rangés")} à part. <button type="button" data-show-contacts>Afficher</button></p>`;
    }
    const count = week ? `${colItems.length}/${WEEK_MAX}` : colItems.length;
    return `
      <section class="column" data-col="${col.id}" aria-labelledby="col-${col.id}" tabindex="-1">
        <header class="column-head" title="${esc(col.desc)}">
          <span class="hall" aria-hidden="true">${col.hall}</span>
          <h2 class="column-title" id="col-${col.id}">${col.title}</h2>
          <span class="column-count ${week && colItems.length > WEEK_MAX ? "is-over" : ""}">${count}<span class="visually-hidden"> ${week ? `fiches sur ${WEEK_MAX} places` : colItems.length > 1 ? "fiches" : "fiche"}</span></span>
        </header>
        <div class="column-body">${body}</div>
      </section>`;
  }).join("");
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
      <td class="t-title"><button class="row-open" type="button">${esc(typo(i.title))}</button>${isNew(i) ? ` ${NEW_WORD}` : ""}<span class="t-org">${esc(i.org)}</span></td>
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
  localStorage.setItem("filon-sort", `${state.sort}:${state.sortDir}`);
  $("#sort-select").value = state.sort;
  renderBoard();
}
function setLayout(layout) {
  state.layout = layout;
  localStorage.setItem("filon-layout", layout);
  document.querySelectorAll("[data-layout]").forEach((x) => x.setAttribute("aria-checked", x.dataset.layout === layout));
  renderBoard();
  if (state.openId) renderPanel();
}

/** The route of the day: the next three things to do, in the order of their dates (what is late
    comes first), an interview first among things due the same day. Drawn as a pen line. */
const ROUTE_STOPS = 3;
const isInterview = ({ item, n }) => item.status === "discussion" || /entretien/i.test(n.label);
let agendaHTML = "";
function renderAgenda() {
  const all = items().map((i) => ({ item: i, n: nextAction(i) })).filter(({ n }) => n)
    .sort((a, b) => a.n.date.localeCompare(b.n.date) || isInterview(b) - isInterview(a));
  const stop = ({ item, n }) => `
    <button class="stop ${daysBetween(todayISO(), n.date) < 0 ? "is-late" : ""}" type="button" data-open="${item.id}">
      <span class="stop-when">${esc(shortDate(n.date))}</span>
      <span class="stop-what">${esc(n.label)}</span>
      <span class="stop-who">${esc(orgShort(item))}, ${relative(n.date)}</span>
    </button>`;
  const el = $("#agenda");
  const head = `<h2 class="today-title" id="today-title">Aujourd’hui</h2>`;
  const rest = all.length - ROUTE_STOPS;
  const html = !all.length
    ? `${head}<p class="today-empty">Rien de prévu. Donne une date à une fiche, dans « Prochaine action », pour la voir ici.</p>`
    : `${head}
    <ol class="route">${all.slice(0, ROUTE_STOPS).map((s) => `<li>${stop(s)}</li>`).join("")}</ol>
    ${rest > 0 ? `<button class="btn ghost today-more" type="button" data-today-more aria-expanded="${state.todayOpen}">${state.todayOpen ? "Replier" : `Voir les ${rest} autres`}</button>` : ""}
    ${rest > 0 && state.todayOpen ? `<ol class="today-all">${all.slice(ROUTE_STOPS).map((s) => `<li>${stop(s)}</li>`).join("")}</ol>` : ""}`;
  const sortStrip = typeof todaySortHTML === "function" ? todaySortHTML() : "";   // tri.js: the newest offers, sorted here
  // drawn again only when it changed: a search typed above the board leaves it (and its focus) alone
  const full = html + sortStrip;
  if (full === agendaHTML && el.innerHTML) return;
  agendaHTML = full;
  el.innerHTML = full;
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

/* ---------- saving ----------
   The saves of one card leave one after the other, each with the version of the card it changes
   (maj): the server refuses one made on a card changed elsewhere in the meantime (409). */
const saveQueue = new Map();
function saveItem(id, patch) {
  const run = (saveQueue.get(id) || Promise.resolve()).catch(() => {}).then(async () => {
    const res = await api(`/api/item/${id}`, { ...patch, maj: entry(id).maj ?? null });
    state.data.suivi.items[id] = res.entry;
    return res.entry;
  });
  saveQueue.set(id, run);
  run.catch(() => {}).finally(() => { if (saveQueue.get(id) === run) saveQueue.delete(id); });
  return run;
}
/** Which history entry an undo takes back: by its content when the server knows it (it versions
    the cards), by its rank otherwise. */
function historyRef(e, index) {
  const h = e?.history?.[index];
  return h && e.maj !== undefined ? { date: h.date, text: h.text } : index;
}
/** Save, and say so when it fails instead of failing silently. stateEl: an element, or a function
    giving the one on screen when the answer comes (the panel may have been drawn again meanwhile). */
async function trySave(id, patch, stateEl) {
  const el = () => (typeof stateEl === "function" ? stateEl() : stateEl);
  try {
    const e = await saveItem(id, patch);
    if (el()) el().textContent = "Enregistré";
    return e;
  } catch (err) {
    if (el()) el().textContent = `Échec : ${err.message}`;
    toast(`Échec de l’enregistrement : ${err.message}`);
    return null;
  }
}
/** An element of the panel as drawn now: the one given, or its copy once the same card's panel was drawn again. */
const liveEl = (el, id) => () => (el?.isConnected ? el : state.openId === id && el?.id ? document.getElementById(el.id) : null);

/* ---------- status changes ---------- */
/** Why a card is closed: always an explicit choice, nothing ticked in advance (a « Refus » by
    default counted as an answer in the stats). Without a choice, « Clore » says so and waits. */
function askCloseReason() {
  const dlg = $("#close-dialog");
  const form = dlg.querySelector("form");
  const radios = [...dlg.querySelectorAll('input[name="reason"]')];
  let err = $("#close-error");
  if (!err) {
    err = document.createElement("p");
    err.id = "close-error";
    err.className = "form-error";
    err.setAttribute("role", "alert");
    dlg.querySelector(".dialog-actions").before(err);
  }
  err.textContent = "";
  radios.forEach((r) => { r.checked = false; });
  return new Promise((resolve) => {
    const onSubmit = (ev) => {
      if (ev.submitter?.value !== "ok" || radios.some((r) => r.checked)) return;
      ev.preventDefault();
      err.textContent = "Choisis d’abord pourquoi tu clos cette fiche.";
      radios[0]?.focus();
    };
    const onPick = () => { err.textContent = ""; };
    form.addEventListener("submit", onSubmit);
    form.addEventListener("change", onPick);
    dlg.returnValue = "";
    dlg.showModal();
    dlg.addEventListener("close", function onClose() {
      dlg.removeEventListener("close", onClose);
      form.removeEventListener("submit", onSubmit);
      form.removeEventListener("change", onPick);
      resolve(dlg.returnValue === "ok" ? radios.find((r) => r.checked)?.value || null : null);
    });
  });
}

/** reason: a close reason known in advance (annonce retirée), so the dialog is not needed. */
async function moveTo(id, status, { reason: knownReason } = {}) {
  await flushSaves();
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
  } else if (status === "a_faire") {
    const n = items().filter((i) => i.status === "a_faire").length + 1;
    if (n > WEEK_MAX) note = ` : ${n} fiches pour ${WEEK_MAX} places, renvoies-en une dans « Nouveau »`;
  }
  patch.historyAdd = { date: today, text: historyText };
  const auto = autoRequest(item, status);
  if (auto) { patch.demandes = auto.demandes; note += auto.note; }

  try {
    const e = await saveItem(id, patch);
    item.status = status;
    rerender(id, { focus: "#status-select" });
    const added = historyRef(e, (e.history || []).length - 1);
    toast(`${orgShort(item)} passe en « ${COLUMN_BY_ID[status].title} »${note}`, async () => {
      await saveItem(id, { status: before.status, closeReason: before.closeReason, nextAction: before.nextAction, historyRemove: added,
        ...(auto && { demandes: { [auto.kind]: null } }) });
      item.status = before.status;
      rerender(id, { focus: "#status-select" });
    });
  } catch (err) {
    toast(`Échec : ${err.message}`);
  }
}

function rerender(id, opts) {
  renderBoard();
  if (state.openId && (!id || state.openId === id)) renderPanel(opts);
}

/* ---------- panel ---------- */
/** The open card is marked where it stands, without drawing the board again (300 cards cost 40 ms). */
function markCurrent() {
  document.querySelectorAll("#board .card.current, #table tr.current").forEach((el) => el.classList.remove("current"));
  document.querySelectorAll('#board .card-open[aria-expanded="true"]').forEach((b) => b.setAttribute("aria-expanded", "false"));
  const id = state.openId;
  if (!id) return;
  const sel = `[data-id="${CSS.escape(id)}"]`;
  const card = $(`#board .card${sel}`);
  if (card) {
    card.classList.add("current");
    card.querySelector(".card-open")?.setAttribute("aria-expanded", "true");
    const group = card.closest("details.group");
    if (group && !group.open) { group.dataset.autoOpen = "1"; group.open = true; }
  }
  $(`#table tr${sel}`)?.classList.add("current");
}

function openPanel(id) {
  flushSaves();                    // a save still waiting leaves now, with the values of its own card
  state.openId = id;
  $("#panel").hidden = false;
  const opening = !document.body.classList.contains("panel-open");
  document.body.classList.add("panel-open");
  renderPanel();
  if (state.openId !== id) return;    // the card no longer exists
  markCurrent();
  if (opening) fitColumns();
  $("#panel-close")?.focus({ preventScroll: true });
  document.querySelector(`#board .card[data-id="${CSS.escape(id)}"], #table tr[data-id="${CSS.escape(id)}"]`)
    ?.scrollIntoView({ block: "nearest", inline: "nearest" });
}
function closePanel() {
  flushSaves();
  const id = state.openId;
  state.openId = null;
  $("#panel").hidden = true;
  delete $("#panel-inner").dataset.id;
  document.body.classList.remove("panel-open");
  markCurrent();
  fitColumns();
  if (id) document.querySelector(`#board .card[data-id="${CSS.escape(id)}"] .card-open, #table tr[data-id="${CSS.escape(id)}"] .row-open`)?.focus();
}

/** Which sections a step brings forward; the rest waits in « Tout le dossier ». The next action is
    always on top, under the card's heading (a closed card keeps it in the dossier). */
const PANEL_FRONT = {
  nouveau: ["fiche", "questions", "notes"],
  a_faire: ["prep", "draft", "questions", "notes"],
  envoye: ["questions", "history", "notes"],
  relance: ["questions", "history", "notes"],
  discussion: ["prep", "journal", "notes"],
  clos: ["notes", "history", "journal"],
};
const PANEL_FRONT_CONTACT = ["hook", "draft", "notes", "history"];
const PANEL_ORDER = ["hook", "fiche", "prep", "draft", "questions", "journal", "next", "notes", "history", "details", "pieces", "linked", "ad"];

/** « 23 décembre 2026 (dans 5 j) », in late red once passed. */
function deadlineHTML(item, text) {
  if (item.deadlineIllisible) return `${esc(text)} <span class="is-late">(date illisible : Filon ne peut pas la suivre)</span>`;
  if (!item.deadline) return esc(text);
  const n = daysBetween(todayISO(), item.deadline);
  if (n > 14) return esc(text);       // far enough: the date says it all
  return `${esc(text)} <span class="${n < 0 ? "is-late" : n <= 3 ? "is-soon" : ""}">(${n < 0 ? `passée depuis ${-n} j` : relative(item.deadline)})</span>`;
}

function panelFacts(item) {
  const facts = [], more = [];
  const fact = (k, v, list = facts) => v && list.push(`<dt>${k}</dt><dd>${v}</dd>`);
  if (item.kind === "offre") {
    const key = ["Lieu", "Début", "Durée", "Rémunération", "Date limite"];
    ficheFacts(item).forEach(([k, v]) => fact(k, k === "Date limite" ? deadlineHTML(item, v) : esc(v), key.includes(k) ? facts : more));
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
  if (item.statutInconnu) facts.unshift(`<dt>Étape du fichier</dt><dd><span class="is-late">« ${esc(item.statutInconnu)} », non reconnue</span>${item.line ? ` (ligne ${esc(item.line)})` : ""} : choisis l’étape ci-dessous.</dd>`);
  return { facts, more };
}

/** What « Fait » means: for an action Filon wrote itself, the real next step, said on the button;
    while an answer is awaited, a plain « Fait » plans the next point instead of leaving the card without a date. */
const AWAITING = { envoye: "Relancer", relance: "Clore si toujours sans réponse" };
function doneAction(item, na) {
  if (na && /^clore si/i.test(na.label || "") && item.status !== "clos") {
    return { kind: "close", label: "Clore sans suite", hint: "Clore la fiche : sans suite" };
  }
  if (na && na.label === "Relancer" && item.status === "envoye") {
    return { kind: "relance", label: "Relance envoyée", hint: `Passer la fiche en « Relancé » : Filon proposera de la clore dans ${FOLLOW_UP_DAYS} jours sans réponse` };
  }
  const follow = AWAITING[item.status];
  return { kind: "plain", label: "Fait", hint: follow ? `Marquer comme fait : prochain point « ${follow} » dans ${NEXT_STEP_DAYS} jours` : "Marquer l’action comme faite" };
}
const isLateDay = (iso) => !!iso && daysBetween(todayISO(), iso) < 0;

function nextSectionHTML(item, e) {
  const na = e.nextAction;
  const act = doneAction(item, na);
  return `
      <section class="panel-section next-section" data-section="next">
        <h3>Prochaine action <span class="count ${isLateDay(na?.date) ? "is-late" : ""}" id="next-when">${na?.date ? esc(relative(na.date)) : ""}</span> <span class="aside" id="next-state"></span></h3>
        <form class="next-form" id="next-form">
          <label class="visually-hidden" for="next-date">Date</label>
          <input type="date" id="next-date" data-autosave value="${esc(na?.date || "")}">
          <label class="visually-hidden" for="next-label">Action</label>
          <input type="text" id="next-label" data-autosave placeholder="Relancer, préparer l’entretien…" value="${esc(na?.label || "")}">
          <button class="btn small" type="button" id="next-done" title="${esc(act.hint)}" ${na ? "" : "disabled"}>${icons.check} ${act.label}</button>
        </form>
      </section>`;
}

function historySectionHTML(e) {
  const list = (e.history || []).map((h, i) => ({ h, i })).sort((a, b) => String(a.h.date || "").localeCompare(String(b.h.date || "")) || a.i - b.i).map(({ h, i }) => `
    <li><span class="date">${esc(shortDate(h.date))}</span><span class="grow">${esc(h.text)}</span>
    <button class="btn ghost small remove" data-history-remove="${i}" aria-label="Supprimer « ${esc(h.text)} »" title="Supprimer">${icons.close}</button></li>`).reverse().join("");
  return `
      <section class="panel-section">
        <h3>Historique <span class="count">${(e.history || []).length || ""}</span></h3>
        ${list ? `<ul class="list">${list}</ul>` : `<p class="empty">Aucun échange noté. Ajoute une réponse reçue ou un appel prévu.</p>`}
        <form class="row add-row" id="history-form">
          <label class="visually-hidden" for="history-text">Nouvelle entrée</label>
          <input type="text" id="history-text" placeholder="Réponse reçue, appel prévu…">
          <button class="btn small" type="submit">Ajouter</button>
        </form>
      </section>`;
}

function piecesSectionHTML(e) {
  const pieces = (e.pieces || []).map((p, i) => `
    <li>${icons.file}<span class="grow">${esc(p)}</span>
    <button class="btn ghost small" data-open-file="${esc(p)}">Ouvrir</button>
    <button class="btn ghost small remove" data-piece-remove="${i}" aria-label="Retirer ${esc(p)}" title="Retirer">${icons.close}</button></li>`).join("");
  const options = state.data.pieces.filter((p) => !(e.pieces || []).includes(p)).map((p) => `<option value="${esc(p)}">${esc(p)}</option>`).join("");
  return `
      <section class="panel-section">
        <h3>Pièces envoyées <span class="count">${(e.pieces || []).length || ""}</span></h3>
        ${pieces ? `<ul class="list">${pieces}</ul>` : `<p class="empty">Aucune pièce jointe à cette fiche.</p>`}
        ${options ? `<form class="row add-row" id="piece-form">
          <label class="visually-hidden" for="piece-select">Ajouter une pièce</label>
          <select id="piece-select"><option value="">Choisir un fichier…</option>${options}</select>
          <button class="btn small" type="submit">Ajouter</button>
        </form>` : ""}
      </section>`;
}

function linkedSectionHTML(item, e) {
  const manual = new Set(e.links || []);
  const linked = linkedIds(item).map(itemById);
  const list = linked.map((o) => `
    <li><button class="linked-btn grow" data-open="${o.id}">
      <span class="linked-name">${esc(typo(o.title))}</span><br><span class="linked-sub">${esc(orgShort(o))}, ${COLUMN_BY_ID[o.status].title.toLowerCase()}${o.kind === "contact" ? " (contact)" : ""}</span>
    </button>${manual.has(o.id) ? `<button class="btn ghost small remove" data-link-remove="${o.id}" aria-label="Retirer le lien avec ${esc(o.title)}" title="Retirer le lien">${icons.close}</button>` : ""}</li>`).join("");
  const options = items().filter((o) => o.id !== item.id && !linked.includes(o))
    .map((o) => [orgShort(o), o]).sort((a, b) => collator.compare(a[0], b[0])).map(([, o]) => o)
    .map((o) => `<option value="${o.id}">${esc(orgShort(o))} : ${esc(o.title)}</option>`).join("");
  return `
      <section class="panel-section">
        <h3>Fiches liées <span class="count">${linked.length || ""}</span></h3>
        ${list ? `<ul class="list">${list}</ul>` : `<p class="empty">Aucune autre fiche de cette structure.</p>`}
        <form class="row add-row" id="link-form">
          <label class="visually-hidden" for="link-select">Lier une fiche</label>
          <select id="link-select"><option value="">Lier une autre fiche…</option>${options}</select>
          <button class="btn small" type="submit">Lier</button>
        </form>
      </section>`;
}

function panelSections(item, e, more) {
  const fiche = item.kind === "offre" ? ficheOf(item.id) : null;
  return {
    fiche: fiche ? `<div class="fiche">${ficheSections(item)}</div>` : "",
    prep: prepSectionsHTML(item),
    questions: questionsSectionHTML(item),
    journal: journalSectionHTML(item),
    next: nextSectionHTML(item, e),
    draft: `
      <section class="panel-section">
        <h3>Brouillon <span class="aside" id="draft-state"></span></h3>
        <div id="draft-slot"><p class="empty">Chargement du brouillon…</p></div>
      </section>`,
    notes: `
      <section class="panel-section">
        <h3>Notes <span class="aside" id="notes-state"></span></h3>
        <label class="visually-hidden" for="notes">Notes</label>
        <textarea class="notes" id="notes" data-autosave placeholder="Ce que tu as appris, à qui tu as parlé…">${esc(e.notes || "")}</textarea>
      </section>`,
    history: historySectionHTML(e),
    pieces: piecesSectionHTML(e),
    linked: linkedSectionHTML(item, e),
    ad: adSectionHTML(item),
    hook: item.kind === "contact" && item.hook ? `<section class="panel-section"><h3>Accroche</h3><p class="hook">${esc(item.hook)}</p></section>` : "",
    details: more.length ? `<section class="panel-section"><h3>Détails</h3><dl class="facts">${more.join("")}</dl></section>` : "",
  };
}

function panelActionsHTML(item) {
  const options = COLUMNS.map((c) => `<option value="${c.id}" ${c.id === item.status ? "selected" : ""}>${c.hall}. ${c.title}</option>`).join("");
  return `
    <div class="panel-actions">
      <label class="visually-hidden" for="status-select">Étape</label>
      <select class="status-select" id="status-select" aria-describedby="status-hint">${options}</select>
      <button class="btn small primary" type="button" id="status-apply" hidden></button>
      ${extLinkHTML(item, item.kind === "offre" ? "Voir l’offre" : "Page publique")}
      ${item.kind === "offre" ? `<button class="btn" type="button" data-compare="${item.id}" aria-pressed="${compareHas(item.id)}">${compareHas(item.id) ? "Retirer de la comparaison" : "Comparer"}</button>` : ""}
      <p class="hint status-hint" id="status-hint">${STATUS_HINT}</p>
    </div>`;
}
const STATUS_HINT = "Touches 1 à 6 pour changer d’étape, fiche ouverte.";

function panelHTML(item) {
  const e = entry(item.id);
  const { facts, more } = panelFacts(item);
  const sections = panelSections(item, e, more);
  const front = (item.kind === "contact" ? PANEL_FRONT_CONTACT : PANEL_FRONT[item.status] || PANEL_FRONT.nouveau).filter((k) => sections[k]);
  const top = item.status === "clos" ? [] : ["next"];
  const rest = PANEL_ORDER.filter((k) => !front.includes(k) && !top.includes(k) && sections[k]);
  const col = COLUMN_BY_ID[item.status];
  const code = state.codes[item.id];
  const lead = item.kind === "offre" ? ficheOf(item.id)?.en_bref : "";
  return `
    <div class="panel-top">
      <div>
        <span class="panel-code ${isLoved(item) ? "loved" : ""}"><span class="hall" aria-hidden="true">${col.hall}</span>${code ? `<span class="code" aria-hidden="true">${code}</span>` : ""}<span class="visually-hidden">${col.title}${isLoved(item) ? ", coup de cœur" : ""}</span></span>
        <h2 class="panel-title" id="panel-title">${esc(typo(item.title))}</h2>
        <p class="panel-sub">${esc(item.org)}${item.kind === "contact" ? SEP + '<span class="kind">Contact</span>' : ""}${kindHTML(item) ? SEP + kindHTML(item) : ""}</p>
      </div>
      <button class="icon-btn panel-close" id="panel-close" type="button" aria-label="Fermer la fiche (Échap)" title="Fermer (Échap)">${icons.close}</button>
    </div>
    ${top.map((k) => sections[k]).join("")}
    ${onlineBannerHTML(item, { withClose: true })}
    ${lead ? `<p class="fiche-lead">${esc(lead)}</p>` : ""}
    ${facts.length ? `<dl class="facts">${facts.join("")}</dl>` : ""}
    ${panelActionsHTML(item)}
    ${duplicatesHTML(item)}
    ${front.map((k) => sections[k]).join("")}
    ${rest.length ? `<details class="panel-section dossier" data-fold="dossier">
      <summary>Tout le dossier</summary>
      ${rest.map((k) => sections[k]).join("")}
    </details>` : ""}`;
}

/* ---------- the panel keeps its state when drawn again ----------
   Many actions draw the panel again (a move, « Comparer », an entry added, a prep asked…). Drawn
   for the same card, it keeps what was unfolded, the focus, the scroll, and the text being typed
   in a field that saves itself: its waiting save leaves first, from the old field. */
const foldKey = (d) => d.dataset.fold || d.id || (d.querySelector("summary")?.textContent || "").replace(/\d+/g, "").trim();
/** How to find the same control in the panel drawn again: its id, a data-* attribute, or its rank. */
function focusFinder(el, root) {
  if (el.id) { const sel = `#${CSS.escape(el.id)}`; return () => root.querySelector(sel); }
  const data = [...el.attributes].find((a) => a.name.startsWith("data-"));
  if (data) { const sel = `${el.tagName.toLowerCase()}[${data.name}="${CSS.escape(data.value)}"]`; return () => root.querySelector(sel); }
  const anc = el.parentElement?.closest("[id]");
  const ancSel = anc && anc !== root && root.contains(anc) ? `#${CSS.escape(anc.id)}` : null;
  const tag = el.tagName.toLowerCase();
  const n = [...(ancSel ? anc : root).querySelectorAll(tag)].indexOf(el);
  return () => (ancSel ? root.querySelector(ancSel) : root)?.querySelectorAll(tag)[n] || null;
}
function selectionOf(f) { try { return f.selectionStart == null ? null : [f.selectionStart, f.selectionEnd]; } catch { return null; } }
function panelSnapshot(root) {
  const a = document.activeElement;
  const draft = $("#draft", root);
  return {
    scroll: $("#panel").scrollTop,
    folds: new Map([...root.querySelectorAll("details")].map((d) => [foldKey(d), d.open])),
    focus: a && a !== root && root.contains(a) ? focusFinder(a, root) : null,
    fields: [...root.querySelectorAll("[data-autosave]")].filter((f) => f.value !== f.defaultValue)
      .map((f) => ({ id: f.id, value: f.value, sel: selectionOf(f) })),
    draft: draft ? { text: draft.value, check: $("#draft-check", root)?.innerHTML || "" } : null,
  };
}
const focusLost = () => !document.activeElement || document.activeElement === document.body || !document.contains(document.activeElement);
function restorePanel(root, snap, fallback) {
  root.querySelectorAll("details").forEach((d) => { const k = foldKey(d); if (snap.folds.has(k)) d.open = snap.folds.get(k); });
  snap.fields.forEach(({ id, value, sel }) => {
    const f = document.getElementById(id);
    if (!f || !root.contains(f)) return;
    f.value = value;
    if (sel) try { f.setSelectionRange(...sel); } catch { /* not a text field */ }
  });
  if (focusLost()) {
    const t = snap.focus?.();
    const el = t && !t.disabled && t.getClientRects().length ? t : fallback ? root.querySelector(fallback) : null;
    el?.focus({ preventScroll: true });
  }
  $("#panel").scrollTop = snap.scroll;
}

/** En discussion: the interview first. Before its day, the journal waits folded; once the day has
    passed, the journal comes right under the next action, open, dated the day of the interview.
    The application kit, done with, goes into the dossier. */
function arrangePanel(item, root) {
  if (item.kind !== "offre" || item.status !== "discussion") return;
  const kit = root.querySelector("#prep-doc-kit")?.closest("section");
  const dossier = root.querySelector(".dossier > summary");
  if (kit && dossier) dossier.after(kit);
  const journal = root.querySelector("#journal-form")?.closest("details");
  const na = entry(item.id).nextAction;
  if (!journal || !na?.date || !/entretien/i.test(na.label || "")) return;
  if (na.date >= todayISO()) { journal.open = false; return; }
  journal.open = true;
  root.querySelector('[data-section="next"]')?.after(journal);
  const date = root.querySelector("#journal-date");
  if (date && !(entry(item.id).journal || []).some((j) => j.date === na.date)) date.value = na.date;
}

/** focus: where the keyboard goes if the control it was on is gone (a move, an entry removed…). */
function renderPanel({ focus } = {}) {
  const item = itemById(state.openId);
  if (!item) return closePanel();
  flushSaves();
  const root = $("#panel-inner");
  const snap = root.dataset.id === item.id ? panelSnapshot(root) : null;
  root.innerHTML = panelHTML(item);
  root.dataset.id = item.id;
  bindPanel(item);
  if (snap?.draft && $("#draft-slot")) renderDraftEditor(item, snap.draft.text, { checkHTML: snap.draft.check });
  else loadDraft(item);
  loadPrepDocs(item);
  loadAdText(item);
  arrangePanel(item, root);
  markEmptyDates(root);
  if (snap) restorePanel(root, snap, focus);
  else $("#panel").scrollTop = 0;
}

/** Said on this card, not as a rule: the veille writes a draft only when an offer (or a contact) arrives. */
function draftAbsent(item) {
  if (item.kind === "contact") {
    return item.priority === 1
      ? "Pas de brouillon pour ce contact : la veille n’en écrit qu’à l’arrivée d’un nouveau contact P1. Écris-le toi-même."
      : "La veille n’écrit de brouillon que pour les nouveaux contacts P1 : écris-le toi-même si tu le contactes.";
  }
  return item.score >= 4
    ? "Pas de brouillon pour cette offre : la veille n’en écrit qu’à l’arrivée d’une nouvelle offre notée 4 ou 5. Écris-le toi-même, ou demande un kit de candidature."
    : "La veille n’écrit de brouillon que pour les nouvelles offres notées 4 ou 5 : écris-le toi-même si tu postules.";
}
async function loadDraft(item) {
  const slot = $("#draft-slot");
  if (!slot) return;
  let res;
  try {
    res = await api(`/api/draft/${item.id}`);
  } catch (err) {
    // never an empty editor here: typing in it would overwrite a draft that could not be read
    if (slot.isConnected) slot.innerHTML = `<p class="empty is-late">Brouillon illisible : ${esc(err.message)}. Rouvre la fiche avant d’y écrire.</p>`;
    return;
  }
  if (state.openId !== item.id || !slot.isConnected) return;
  if (res.text == null) {
    slot.innerHTML = `<p class="empty">${esc(draftAbsent(item))}</p>
      <button class="btn small add-row" id="draft-create" type="button">Écrire un brouillon</button>`;
    $("#draft-create").addEventListener("click", () => { renderDraftEditor(item, ""); $("#draft").focus(); });
    return;
  }
  renderDraftEditor(item, res.text, { check: res.controle });
}

function renderDraftEditor(item, text, { check = null, checkHTML = null } = {}) {
  $("#draft-slot").innerHTML = `
    <div id="draft-check">${checkHTML ?? controleHTML(check)}</div>
    <label class="visually-hidden" for="draft">Brouillon</label>
    <textarea class="draft" id="draft" data-autosave>${esc(text)}</textarea>
    <div class="row add-row"><button class="btn small" id="draft-copy" type="button">${icons.copy} Copier le brouillon</button></div>`;
  const ta = $("#draft");
  const stateEl = liveEl($("#draft-state"), item.id), checkEl = liveEl($("#draft-check"), item.id);
  const save = debounce(async (value) => {
    try {
      const res = await api(`/api/draft/${item.id}`, { text: value });
      if (stateEl()) stateEl().textContent = "Enregistré";
      item.hasDraft = true;
      if (checkEl()) checkEl().innerHTML = controleHTML(res.controle);
    } catch (err) {
      if (stateEl()) stateEl().textContent = `Échec : ${err.message}`;
      toast(`Brouillon non enregistré : ${err.message}`);
    }
  }, 600);
  ta.addEventListener("input", () => { if (stateEl()) stateEl().textContent = "Enregistrement…"; save(ta.value); });
  $("#draft-copy").addEventListener("click", () => copyText(ta.value, ta, "Brouillon copié"));
}

/** The step list moves the card on a click, but from the keyboard only once confirmed: an arrow
    merely browses the steps (each move writes the history and may ask the veille for a kit). */
function bindStatusSelect(item) {
  const sel = $("#status-select"), apply = $("#status-apply"), hint = $("#status-hint");
  let byKey = false;
  const waiting = () => sel.value !== item.status;
  const show = () => {
    const on = waiting();
    apply.hidden = !on;
    apply.textContent = on ? `Passer en « ${COLUMN_BY_ID[sel.value].title} »` : "";
    hint.textContent = on ? "Entrée ou le bouton pour valider, Échap pour annuler." : STATUS_HINT;
  };
  const commit = async () => {
    const target = sel.value;
    sel.value = item.status;           // stays until the move succeeds
    show();
    if (target !== item.status) await moveTo(item.id, target);
  };
  sel.addEventListener("keydown", (ev) => {
    if (ev.key === "Enter" && waiting()) { ev.preventDefault(); commit(); return; }
    if (ev.key === "Escape" && waiting()) { ev.preventDefault(); ev.stopPropagation(); sel.value = item.status; show(); return; }
    if (!ev.altKey && !ev.ctrlKey && !ev.metaKey && ev.key !== "Tab") { byKey = true; setTimeout(() => { byKey = false; }); }
  });
  sel.addEventListener("change", () => (byKey ? show() : commit()));
  apply.addEventListener("click", commit);
}

function paintNext(item, na) {
  const btn = $("#next-done"), when = $("#next-when");
  if (!btn || state.openId !== item.id) return;
  const act = doneAction(item, na);
  btn.disabled = !na;
  btn.title = act.hint;
  btn.innerHTML = `${icons.check} ${act.label}`;
  when.textContent = na?.date ? relative(na.date) : "";
  when.classList.toggle("is-late", isLateDay(na?.date));
}
function bindNext(item) {
  const id = item.id;
  const dateEl = $("#next-date"), labelEl = $("#next-label");
  const stateEl = liveEl($("#next-state"), id);
  // the values are taken when typed: a save still waiting when another card opens keeps its own
  const saveNext = debounce(async (date, label) => {
    const e = await trySave(id, { nextAction: date ? { date, label: label || "Prochaine action" } : null }, stateEl);
    if (!e) return;
    paintNext(itemById(id) || item, e.nextAction ?? null);
    renderBoard();
  }, 500);
  const onEdit = () => { if (stateEl()) stateEl().textContent = "Enregistrement…"; saveNext(dateEl.value, labelEl.value.trim()); };
  dateEl.addEventListener("change", onEdit);
  labelEl.addEventListener("input", onEdit);
  $("#next-form").addEventListener("submit", (ev) => ev.preventDefault());
  $("#next-done").addEventListener("click", () => nextDone(id));
}
async function nextDone(id) {
  await flushSaves();
  const item = itemById(id), prev = entry(id).nextAction;
  if (!item || !prev) return;
  const act = doneAction(item, prev);
  if (act.kind === "relance") return moveTo(id, "relance");
  if (act.kind === "close") return moveTo(id, "clos", { reason: "sans suite" });
  const today = todayISO();
  const follow = AWAITING[item.status];
  const next = follow ? { date: addDays(today, NEXT_STEP_DAYS), label: follow } : null;
  const e = await trySave(id, { nextAction: next, historyAdd: { date: today, text: `Fait : ${prev.label}` } });
  if (!e) return;
  const added = historyRef(e, e.history.length - 1);
  rerender(id, { focus: "#next-date" });
  toast(next ? `C’est noté. Prochain point : « ${next.label} », ${relative(next.date)}` : "C’est noté. Plus rien de prévu sur cette fiche : donne-lui une date si besoin",
    async () => { await saveItem(id, { nextAction: prev, historyRemove: added }); rerender(id, { focus: "#next-done" }); });
}

function bindPanel(item) {
  const id = item.id;
  $("#panel-close").addEventListener("click", closePanel);
  bindStatusSelect(item);
  bindNext(item);

  const notes = $("#notes");
  const notesState = liveEl($("#notes-state"), id);
  const saveNotes = debounce((text) => trySave(id, { notes: text }, notesState), 600);
  notes.addEventListener("input", () => {
    localEntry(id).notes = notes.value;
    if (notesState()) notesState().textContent = "Enregistrement…";
    saveNotes(notes.value);
  });

  $("#history-form").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const input = $("#history-text");
    const text = input.value.trim();
    if (!text) return input.focus();
    if (await trySave(id, { historyAdd: { date: todayISO(), text } })) {
      input.value = "";
      renderPanel();
      $("#history-text")?.focus();
    }
  });
  $("#piece-form")?.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const p = $("#piece-select").value;
    if (!p) return $("#piece-select").focus();
    if (await trySave(id, { pieces: [...(entry(id).pieces || []), p] })) {
      renderPanel();
      ($("#piece-select") || $(`[data-open-file="${CSS.escape(p)}"]`))?.focus();
    }
  });
  $("#link-form").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const other = $("#link-select").value;
    if (!other) return $("#link-select").focus();
    if (await trySave(id, { links: [...(entry(id).links || []), other] })) {
      rerender(id);
      $("#link-select")?.focus();
    }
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
      if (!(await trySave(id, { historyRemove: historyRef(e, idx) }))) return;
      renderPanel({ focus: "#history-text" });
      toast("Entrée supprimée", async () => {
        await saveItem(id, { historyAdd: removed });   // shown sorted by date, so the end of the list is fine
        renderPanel();
      });
    } else if (t.dataset.pieceRemove !== undefined) {
      const prev = [...(e.pieces || [])];
      const list = prev.filter((_, i) => i !== Number(t.dataset.pieceRemove));
      if (!(await trySave(id, { pieces: list }))) return;
      renderPanel({ focus: "#piece-select" });
      toast("Pièce retirée", async () => { await saveItem(id, { pieces: prev }); renderPanel(); });
    } else if (t.dataset.openFile) {
      try { await api("/api/open", { path: t.dataset.openFile }); toast("Ouverture du fichier…"); }
      catch (err) { toast(`Impossible d’ouvrir le fichier : ${err.message}`); }
    } else if (t.dataset.linkRemove) {
      const other = t.dataset.linkRemove;
      const prevMine = [...(e.links || [])], prevOther = [...(entry(other).links || [])];
      if (!(await trySave(id, { links: prevMine.filter((x) => x !== other) }))) return;
      if (prevOther.includes(id)) await trySave(other, { links: prevOther.filter((x) => x !== id) });
      rerender(id, { focus: "#link-select" });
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
        // same depth: the next item, or a list of the other kind (numbers after bullets) starting
        if (stack.length === depth + 1) html += stack[depth] === tag ? "</li>" : `</li></${stack.pop()}>`;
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
    .replace(/(?<![\w/.-])(\d{4}-\d{2}-\d{2})(?![\w/-]|\.\w)/g, (m, iso, at, all) => {
      const d = iso.slice(0, 4) === todayISO().slice(0, 4) ? shortDate(iso) : dayLabel(iso);
      return d.endsWith(".") && all[at + m.length] === "." ? d.slice(0, -1) : d;     // « 20 déc. », not « 20 déc.. »
    })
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
    const text = await apiText(`/api/digest/${encodeURIComponent(name)}`);
    if (state.digest === name) {        // another digest, or the companies, may have been opened since
      body.innerHTML = markdown(plainDigest(text));
      // one level under the view's own title: the digest's « # » is not a second h1 of the page
      body.querySelectorAll("h1, h2, h3, h4").forEach((h) => h.setAttribute("aria-level", Number(h.tagName[1]) + 1));
      foldDigest(body, digestRun(name));
      linkOffers(body);
    }
  } catch (err) {
    if (state.digest === name) body.innerHTML = `<p>Impossible de lire ce résumé (${esc(err.message)}).</p>`;
  }
}

/** The offers a digest names, by title or by a structure that has only one card, become links to
    their card (a real link too: ?fiche= opens it in a new tab). */
const normName = (s) => fr(s).replace(/[\s\u00a0\u202f]+/g, " ").replace(/’/g, "'").replace(/[–—]/g, "-").trim();
const loosePattern = (key) => [...key].map((c) => (c === " " ? "[\\s\\u00a0\\u202f]+" : c === "'" ? "['’]" : c === "-" ? "[-–—]" : c.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"))).join("");
function linkOffers(body) {
  const targets = new Map();
  const perOrg = new Map();
  items().forEach((i) => { const k = normName(orgShort(i)); perOrg.set(k, (perOrg.get(k) || 0) + 1); });
  items().forEach((i) => { if (i.title.length >= 6) targets.set(normName(i.title), i.id); });
  items().forEach((i) => {
    const k = normName(orgShort(i));
    if (k.length >= 3 && perOrg.get(k) === 1 && !targets.has(k)) targets.set(k, i.id);
  });
  if (!targets.size) return;
  const keys = [...targets.keys()].sort((a, b) => b.length - a.length);
  const re = new RegExp(`(?<![\\p{L}\\p{N}])(?:${keys.map(loosePattern).join("|")})(?![\\p{L}\\p{N}])`, "giu");
  const walker = document.createTreeWalker(body, NodeFilter.SHOW_TEXT, {
    acceptNode: (n) => (n.parentElement.closest("a, button, code, summary, h1, h2, h3, h4, textarea") ? NodeFilter.FILTER_REJECT : NodeFilter.FILTER_ACCEPT),
  });
  const nodes = [];
  while (walker.nextNode()) nodes.push(walker.currentNode);
  for (const node of nodes) {
    const text = node.nodeValue;
    const frag = document.createDocumentFragment();
    let last = 0, m;
    re.lastIndex = 0;
    while ((m = re.exec(text))) {
      const id = targets.get(normName(m[0]));
      if (!id) continue;
      const a = document.createElement("a");
      a.href = `?fiche=${encodeURIComponent(id)}`;
      a.dataset.fiche = id;
      a.title = "Ouvrir la fiche";
      a.textContent = m[0];
      frag.append(text.slice(last, m.index), a);
      last = re.lastIndex;
    }
    if (!last) continue;
    frag.append(text.slice(last));
    node.replaceWith(frag);
  }
}

/* ---------- stats ---------- */
/** Rows at zero are left out: a chart only draws what exists. A list, read « label : number ». */
function bars(rows) {
  rows = rows.filter((r) => r.value);
  const max = Math.max(1, ...rows.map((r) => r.value));
  return `<ul class="bars">${rows.map((r) => `
    <li class="bar-row">
      <span class="bar-label" title="${esc(r.label)}">${esc(r.label)}<span class="visually-hidden"> : </span></span>
      <span class="bar-track" aria-hidden="true"><span class="bar-fill" style="width:${(r.value / max) * 100}%"></span></span>
      <span class="bar-value">${r.value}</span>
    </li>`).join("")}</ul>`;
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

  if (!all.length) {
    $("#stats").innerHTML = `<p class="stats-lead">Les chiffres apparaîtront avec tes premières fiches : celles que la veille trouve, et celles que tu ajoutes.</p>
      <p><button class="btn primary" type="button" data-add-offer>Ajouter une offre</button></p>`;
    return;
  }

  // the summary, written: four figures in a sentence say more than four figures in boxes
  const split = !contacts.length ? (offers.length > 1 ? ", toutes des offres" : "") : !offers.length ? (contacts.length > 1 ? ", tous des contacts" : "")
    : ` : ${plural(offers.length, "offre", "offres")} et ${plural(contacts.length, "contact", "contacts")}`;
  const lead = [`Tu suis <strong>${plural(all.length, "fiche", "fiches")}</strong>${split}.`];
  lead.push(sent.length
    ? `<strong>${plural(sent.length, "envoi est parti", "envois sont partis")}</strong>${todo ? `, ${todo} ${todo > 1 ? "restent" : "reste"} à faire` : ""}.`
    : `Rien n’est encore parti${todo ? ` : ${plural(todo, "fiche attend", "fiches attendent")} dans « Cette semaine »` : ""}.`);
  if (sent.length >= 3) lead.push(`Tu as eu ${plural(answered.length, "réponse", "réponses")}, soit <strong>${Math.round((answered.length / sent.length) * 100)} %</strong> des envois.`);
  else if (sent.length) lead.push("Le taux de réponse s’affichera à partir de trois envois.");
  lead.push(due.length ? `<strong class="is-late">${plural(due.length, "action est due", "actions sont dues")}</strong> aujourd’hui ou en retard.` : "Rien n’est en retard.");
  const later = sent.length && sent.length < BILAN_MIN
    ? `<p class="hint">À partir de ${BILAN_MIN} envois, Filon te montrera ce qui obtient des réponses (note, affinité, type de structure, site, rémunération). Tu en es à ${sent.length}.</p>` : "";

  $("#stats").innerHTML = `
    <p class="stats-lead">${lead.join(" ")}</p>${later}
    ${typeof weekHTML === "function" ? weekHTML(all) : ""}
    <div class="charts">
      ${chartHTML("Où en sont les fiches", COLUMNS.map((c) => ({ label: `${c.hall}. ${c.title}`, value: all.filter((i) => i.status === c.id).length })), "Aucune fiche pour l’instant.")}
      ${chartHTML("Offres par note", [5, 4, 3, 2, 1].map((n) => ({ label: `${n} sur 5`, value: offers.filter((o) => o.score === n).length })), "Aucune offre notée par la veille pour l’instant.")}
      ${typeof payChartHTML === "function" ? payChartHTML(offers) : ""}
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
    ${state.data.affinity?.nSwipes ? tasteStatsHTML() : ""}`;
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
    ["Rémunération", (i) => (i.kind !== "offre" ? null : typeof payBand === "function" ? payBand(i) || "non indiquée" : null)],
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
      <p class="needs-todo">${esc(verdict)}${median != null ? ` Délai de réponse médian : ${plural(median, "jour", "jours")} (sur ${plural(delays.length, "réponse", "réponses")}), le rappel de relance tombe à ${FOLLOW_UP_DAYS} jours.` : ""}</p>
      ${tables ? `<div class="bilan-grid">${tables}</div>` : ""}
    </section>`;
}

/* ---------- profil ---------- */
let profilDirty = false;
function setProfilDirty(on) {
  profilDirty = on;
  const b = $("#profil-save");
  if (b) b.disabled = !on;
}
async function loadProfil() {
  try {
    const { text } = await api("/api/profil");
    $("#profil-text").value = text;
    $("#profil-preview").innerHTML = markdown(text);
    setProfilDirty(false);
    $("#profil-state").textContent = "";
  } catch (err) {
    $("#profil-state").textContent = `Lecture impossible : ${err.message}`;
  }
}
function setupProfil() {
  const ta = $("#profil-text");
  const preview = debounce(() => { $("#profil-preview").innerHTML = markdown(ta.value); }, 200);
  ta.addEventListener("input", () => { setProfilDirty(true); $("#profil-state").textContent = "Modifications non enregistrées"; preview(); });
  setProfilDirty(false);
  const save = async () => {
    if (!profilDirty) return;
    try { await api("/api/profil", { text: ta.value }); setProfilDirty(false); $("#profil-state").textContent = "Enregistré"; toast("Profil enregistré"); }
    catch (err) { $("#profil-state").textContent = `Échec : ${err.message}`; }
  };
  $("#profil-save").addEventListener("click", save);
  ta.addEventListener("keydown", (e) => { if ((e.ctrlKey || e.metaKey) && e.key === "s") { e.preventDefault(); save(); } });
  window.addEventListener("beforeunload", (e) => { if (profilDirty) { e.preventDefault(); e.returnValue = ""; } });
  window.addEventListener("pagehide", flushSaves);   // in a browser tab: best effort
}

/* ---------- views ---------- */
function showView(view, { push = true, focus } = {}) {
  if (state.view === "profil" && view !== "profil" && profilDirty
      && !confirm("Le profil a des modifications non enregistrées. Quitter quand même ?")) {
    if (!push) history.pushState(null, "", "#profil");
    return;
  }
  if (view !== "profil") setProfilDirty(false);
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
  // said and shown: the window's title, the tab in sight, and the focus on the view's title
  // unless the change came from a tab (the keyboard stays there, the change is announced)
  document.title = `${VIEW_TITLES[view] || "Filon"} · Filon`;
  $(`.tab[data-view="${view}"]`)?.scrollIntoView({ block: "nearest", inline: "nearest" });
  if (focus === undefined) focus = !document.activeElement?.closest?.(".tab");
  if (focus) {
    const v = $(`#view-${view}`);
    const h = v?.querySelector("h1") || v;
    if (h && !h.hasAttribute("tabindex")) h.tabIndex = -1;
    h?.focus({ preventScroll: true });
  } else if (VIEW_TITLES[view] && document.activeElement?.closest?.(".tab")) announce(VIEW_TITLES[view]);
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
/** In a text field, Ctrl+Z is the field's own undo. */
const inText = () => document.activeElement?.matches?.('textarea, input:not([type="checkbox"], [type="radio"], [type="button"], [type="submit"])') ?? false;
/** A field of the panel that was changed since it was drawn: Escape leaves it before closing anything. */
function editedField(el) {
  if (!el?.closest?.("#panel") || !el.matches("textarea, input, select")) return false;
  if (el.matches("select")) return [...el.options].some((o) => o.selected !== o.defaultSelected);
  if (el.matches('[type="checkbox"], [type="radio"]')) return false;
  return el.value !== el.defaultValue;
}
function setupKeys() {
  document.addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && !e.altKey && !e.shiftKey && e.key.toLowerCase() === "z" && toastUndo && !inText()
        && !document.body.classList.contains("tri-on") && !document.querySelector("dialog[open]")) {
      e.preventDefault();
      runUndo();
      return;
    }
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    if (document.querySelector("dialog[open]") || document.body.classList.contains("tri-on") || state.view === "setup") return;
    if (e.key === "Escape" && state.openId) {
      if (editedField(document.activeElement)) { document.activeElement.blur(); return; }   // a second Escape closes the card
      closePanel();
      return;
    }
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
    // the card that has the focus (on the board or in the table) moves without being opened; else the open one
    const focused = document.activeElement?.closest?.("#board .card[data-id], #table tr[data-id]")?.dataset.id;
    const target = focused || state.openId;
    if (target && /^[1-6]$/.test(e.key)) {
      e.preventDefault();
      moveTo(target, COLUMNS[Number(e.key) - 1].id);
      return;
    }
    if (focused && e.shiftKey && (e.key === "ArrowLeft" || e.key === "ArrowRight")) {
      const at = COLUMNS.findIndex((c) => c.id === itemById(focused)?.status);
      const to = COLUMNS[at + (e.key === "ArrowRight" ? 1 : -1)];
      e.preventDefault();
      if (at >= 0 && to) moveTo(focused, to.id);
    }
  });
}

/** A group of role="radio" buttons answers the arrows like radio buttons: one tab stop (the
    checked one), ← → ↑ ↓ Home End check the neighbour and move to it. */
function setupRadioGroups() {
  document.querySelectorAll('[role="radiogroup"]').forEach((g) => {
    const radios = () => [...g.querySelectorAll('[role="radio"]')];
    const sync = () => radios().forEach((r) => { r.tabIndex = r.getAttribute("aria-checked") === "true" ? 0 : -1; });
    sync();
    new MutationObserver(sync).observe(g, { attributes: true, subtree: true, attributeFilter: ["aria-checked"] });
    g.addEventListener("keydown", (e) => {
      const step = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[e.key];
      if (step === undefined && e.key !== "Home" && e.key !== "End") return;
      const list = radios(), i = list.indexOf(document.activeElement);
      if (i < 0) return;
      e.preventDefault();
      const n = e.key === "Home" ? 0 : e.key === "End" ? list.length - 1 : (i + step + list.length) % list.length;
      list[n].focus();
      list[n].click();
    });
  });
}

/** Empty date fields carry « is-empty », so the style can tell « no date » from a date. */
function markEmptyDates(root = document) {
  root.querySelectorAll?.('input[type="date"]').forEach((d) => d.classList.toggle("is-empty", !d.value));
}
function setupEmptyDates() {
  const one = (e) => { if (e.target.matches?.('input[type="date"]')) e.target.classList.toggle("is-empty", !e.target.value); };
  document.addEventListener("input", one, true);
  document.addEventListener("change", one, true);
  document.addEventListener("reset", (e) => setTimeout(() => markEmptyDates(e.target)), true);
  new MutationObserver((list) => list.forEach((m) => m.addedNodes.forEach((n) => { if (n.nodeType === 1) markEmptyDates(n.matches('input[type="date"]') ? n.parentNode : n); })))
    .observe(document.body, { childList: true, subtree: true });
  markEmptyDates();
}

/* ---------- boot ---------- */
function measureMasthead() {
  const h = $(".masthead").getBoundingClientRect().height;
  document.documentElement.style.setProperty("--mh", `${Math.round(h)}px`);
}

async function refresh() {
  state.data = await api("/api/state");
  todayBase = { server: state.data.today, local: isoDay(new Date()) };
  renderBrand();
  renderDataErrors();
}
const refreshItems = refresh;      // prep.js

/** Read the state again and draw what is on screen with it (the panel keeps what is being typed). */
async function reloadState() {
  await flushSaves();
  await refresh();
  redrawView();
}
function redrawView() {
  if (state.view === "board") renderBoard();
  if (state.openId) renderPanel();
  if (state.view === "stats") renderStats();
  if (state.view === "entretiens" && !ent.practice) renderEntretiens();
  if (state.view === "digests") renderDigestList();
  updateTriButton();
}

/** What the server could not read in the data files (unreadable file, faulty CSV line, duplicate
    id, unknown step), said in a banner on top of every view while the rest of Filon works as usual.
    Each problem is {fichier, code, grave, message, ligne?, id?}, the message ready to show; the
    serious ones stay in sight, the others wait under « Détails ». A bare sentence is accepted too. */
function dataErrorList(raw) {
  const list = Array.isArray(raw) ? raw : raw ? [raw] : [];
  return list.map((e) => {
    if (e == null || e === "") return null;
    if (typeof e !== "object") return { grave: true, text: String(e) };
    let text = typeof e.message === "string" ? e.message : serverMessage(e);
    if (!text) {
      const line = e.ligne ?? e.line;
      text = [e.fichier || e.file, line != null ? `ligne ${line}` : "", e.code].filter(Boolean).join(", ") || JSON.stringify(e);
    }
    return { grave: e.grave !== false, text };
  }).filter(Boolean);
}
function renderDataErrors() {
  const list = dataErrorList(state.data?.dataErrors);
  let el = $("#data-errors");
  if (!list.length) { el?.remove(); return; }
  if (!el) {
    el = document.createElement("div");
    el.id = "data-errors";
    el.className = "data-errors";
    el.setAttribute("role", "note");
    $("#main").prepend(el);
  }
  const wasOpen = !!el.querySelector("details")?.open;
  const serious = list.filter((x) => x.grave), minor = list.filter((x) => !x.grave);
  const li = (x) => `<li>${esc(x.text)}</li>`;
  el.innerHTML = `<p><strong>${serious.length ? "Filon n’a pas pu tout lire dans tes fichiers." : "Quelques lignes de tes fichiers sont à revoir."}</strong> Le reste marche normalement ; corrige ${list.length > 1 ? "ces points" : "ce point"} dans le dossier de données, puis recharge la page.</p>
    ${serious.length ? `<ul>${serious.map(li).join("")}</ul>` : ""}
    ${minor.length ? `<details ${wasOpen ? "open" : ""}><summary>Détails (${minor.length})</summary><ul>${minor.map(li).join("")}</ul></details>` : ""}`;
}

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

/** The day turns while the window stays open (overnight, after a sleep): read the state again and
    draw everything with the new date, open panel included. */
let shownDay = isoDay(new Date());
async function checkDay() {
  const day = isoDay(new Date());
  if (day === shownDay || !state.data) return;
  shownDay = day;
  try { await reloadState(); } catch { redrawView(); }     // offline: at least the dates move on
}

function setupBoard() {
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
  $("#view-board").addEventListener("click", (e) => {
    if (!e.target.closest("[data-clear-search]")) return;
    $("#search").value = "";
    state.query = "";
    renderBoard();
    $("#search").focus();
  });

  $("#overview").addEventListener("click", (e) => { const b = e.target.closest("[data-ov]"); if (b) overviewGo(b.dataset.ov); });
  $("#board").addEventListener("click", (e) => {
    if (e.target.closest("[data-show-closed]")) { $("#show-closed").checked = true; state.showClosed = true; renderBoard(); return; }
    if (e.target.closest("[data-show-contacts]")) {
      state.showContacts = !state.showContacts;
      renderBoard();
      $("#board [data-show-contacts]")?.focus();
      return;
    }
    if (e.target.closest("[data-sweep]")) { sweepSelection(); return; }
    const week = e.target.closest("[data-week]");
    if (week) { moveTo(week.dataset.week, "a_faire"); return; }
    const open = e.target.closest("[data-open]");
    if (open) { openPanel(open.dataset.open); return; }
    if (e.target.closest("[data-compare], summary, .sweep")) return;     // compare: the page-wide handler (outils.js)
    const card = e.target.closest(".card");
    if (card) openPanel(card.dataset.id);
  });
  $("#board").addEventListener("toggle", (e) => {
    const g = e.target.closest?.("[data-group]");
    if (!g) return;
    if (g.dataset.autoOpen) { delete g.dataset.autoOpen; return; }    // opened to show the open card, not by hand
    (g.open ? state.foldedGroups.delete(g.dataset.group) : state.foldedGroups.add(g.dataset.group));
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
  if (!SORTS[state.sort]) { state.sort = "auto"; state.sortDir = 1; }
  sortSelect.value = state.sort;
  sortSelect.addEventListener("change", () => setSort(sortSelect.value));
  document.querySelectorAll("[data-layout]").forEach((x) => x.setAttribute("aria-checked", x.dataset.layout === state.layout));
  $("#agenda").addEventListener("click", (e) => {
    if (e.target.closest("[data-today-more]")) { state.todayOpen = !state.todayOpen; renderAgenda(); $("#agenda [data-today-more]")?.focus(); return; }
    const quick = e.target.closest("[data-quick]");
    if (quick) { quickSwipe(quick.dataset.id, quick.dataset.quick); return; }
    if (e.target.closest("[data-sort-all]")) { openTri(); return; }
    const b = e.target.closest("[data-open]");
    if (b) openPanel(b.dataset.open);
  });
  // the filters menu closes like any menu: a click elsewhere, or Escape
  const filters = $("#filters");
  document.addEventListener("click", (e) => { if (filters.open && !filters.contains(e.target)) filters.open = false; });
  filters.addEventListener("keydown", (e) => { if (e.key === "Escape" && filters.open) { e.stopPropagation(); filters.open = false; filters.querySelector("summary").focus(); } });
}

function setupDigests() {
  $("#digest-list").addEventListener("click", (e) => {
    const b = e.target.closest("[data-digest]");
    if (b) { showDigest(b.dataset.digest); $("#digest-body").focus(); }
  });
  $("#digest-body").addEventListener("click", (e) => {
    const a = e.target.closest("a[data-fiche]");
    if (!a || e.ctrlKey || e.metaKey || e.shiftKey || e.button !== 0) return;   // Ctrl+click: a new tab, as for any link
    e.preventDefault();
    openFromLink(a.dataset.fiche);
  });
}

async function boot() {
  applyTheme(localStorage.getItem("filon-theme") || "auto");
  measureMasthead();
  new ResizeObserver(() => { measureMasthead(); fitColumns(); }).observe($(".masthead"));
  window.addEventListener("resize", debounce(fitColumns, 100));
  $("#agenda").removeAttribute("aria-live");     // drawn again at each keystroke of a search: not a live region
  const dot = $("#digest-dot");
  if (dot && !dot.textContent.trim()) dot.innerHTML = '<span class="visually-hidden">, nouvelle veille</span>';

  try {
    await refresh();
  } catch (err) {
    $("#main").innerHTML = err.status
      ? `<div class="prose"><h1>Filon a rencontré une erreur</h1><p>${esc(err.message)}.</p><p>Recharge la page ; si ça recommence, relance l’app depuis le menu des applications (« Filon »).</p></div>`
      : `<div class="prose"><h1>Filon ne répond pas</h1><p>Relance l’app depuis le menu des applications (« Filon »). Détail : ${esc(err.message)}.</p></div>`;
    return;
  }
  state.prevVisit = state.data.suivi.last_visit;
  const prev = state.prevVisit?.slice(0, 10);
  dot.hidden = !(prev && state.data.digests.some((n) => (digestDate(n) || "") > prev));
  api("/api/visit", {}).catch(() => {});

  $("#theme-btn").addEventListener("click", () => {
    const cur = localStorage.getItem("filon-theme") || "auto";
    applyTheme(THEMES[(THEMES.indexOf(cur) + 1) % THEMES.length]);
  });

  document.querySelectorAll(".tab[data-view]").forEach((t) => t.addEventListener("click", () => showView(t.dataset.view)));
  window.addEventListener("popstate", () => {
    if (tri.open) closeTri();
    const v = location.hash.slice(1);
    showView(VIEWS.includes(v) ? v : "board", { push: false });
  });
  setupBoard();
  setupDigests();
  // the veille may have written new files while the window was in the background; the day may have turned
  document.addEventListener("visibilitychange", async () => {
    if (document.visibilityState !== "visible") return;
    if (isoDay(new Date()) !== shownDay) return checkDay();
    if (profilDirty) return;
    try { await reloadState(); } catch { /* offline */ }
  });
  setInterval(checkDay, 60 * 1000);
  window.addEventListener("pageshow", checkDay);

  setupDnD();
  setupPanelClicks();
  setupProfil();
  setupKeys();
  setupRadioGroups();
  setupEmptyDates();
  const initial = location.hash.slice(1);
  const configured = !!state.data.reglages?.configure_le;
  showView(!configured ? "setup" : VIEWS.includes(initial) ? initial : "board", { push: false, focus: false });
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

/** After every script of the page (fiche.js, tri.js… define what the first render uses). */
function start() {
  boot().catch((err) => {
    console.error(err);
    $("#main").innerHTML = `<div class="prose"><h1>Filon n’a pas pu démarrer</h1><p>Recharge la page ; si ça recommence, relance l’app depuis le menu des applications. Détail : ${esc(err.message)}.</p></div>`;
  });
}
if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
else start();
