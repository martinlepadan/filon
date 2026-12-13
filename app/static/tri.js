"use strict";

/* ==========================================================================
   Filon : le tri façon Tinder
   Les offres pas encore triées passent en pile, une par une.
   ← non (la fiche est écartée si elle était dans « Nouveau »), → oui, ↑ coup de cœur.
   Les raisons sont facultatives. L'affinité apprise ne filtre rien : c'est un signal.
   Une carte sur quatre (selon gouts.json) est une carte d'exploration, montrée sans affinité.
   ========================================================================== */

/** In the order of the refusal question: what a refusal is usually about comes first. */
const TRI_REASONS = [
  { id: "niveau", label: "Niveau demandé" },
  { id: "dates", label: "Dates" },
  { id: "duree", label: "Durée" },
  { id: "paie", label: "Paie" },
  { id: "lieu", label: "Lieu" },
  { id: "ethique", label: "Éthique" },
  { id: "sujet", label: "Sujet" },
  { id: "nature", label: "Type de poste" },
  { id: "structure", label: "Structure" },
  { id: "secteur", label: "Secteur" },
];
const REASON_BY_ID = Object.fromEntries(TRI_REASONS.map((r) => [r.id, r]));
/** After a yes, what was liked comes first. */
const LIKED_ORDER = ["sujet", "nature", "structure", "secteur", "paie", "lieu", "dates", "duree", "ethique"].map((id) => REASON_BY_ID[id]);
const reasonsFor = (choice) => (choice === "non" ? TRI_REASONS : LIKED_ORDER);
const keyOf = (n) => (n === 9 ? "0" : String(n + 1));
const TAG_LABEL = {
  llm: "LLM", agents: "agents", rag: "RAG", evaluation: "évaluation", nlp: "NLP", audio: "audio",
  "ml-recherche": "recherche ML", interpretabilite: "interprétabilité", "robustesse-equite": "robustesse, équité",
  "data-science": "data science", "data-engineering": "data engineering", mlops: "MLOps", signal: "signal",
  simulation: "simulation", "series-temporelles": "séries temporelles", "documents-vision": "documents, vision",
  optimisation: "optimisation",
  "labo-ia-prive": "labo d’IA privé", "big-tech": "big tech", startup: "startup", "scale-up": "scale-up",
  "grand-groupe": "grand groupe", conseil: "conseil", "finance-quant": "finance quant", academique: "académique",
  recherche: "recherche", ingenierie: "ingénierie", analyse: "analyse",
  "ia-generaliste": "IA généraliste", "tech-logiciel": "logiciel", energie: "énergie", defense: "défense",
  sante: "santé", assurance: "assurance", finance: "finance", telecom: "télécoms", "musique-media": "musique, médias",
  ecommerce: "e-commerce", publicite: "publicité", "conseil-data": "conseil data",
};
const CHOICE_LABEL = { non: "Non", oui: "Oui", coeur: "Coup de cœur" };
const tagLabel = (v) => TAG_LABEL[v] || String(v).replace(/-/g, " ");

const tri = {
  open: false,
  order: [],        // [{ id, explore }]
  pos: 0,
  done: [],         // ids swiped in this session, for undo
  last: null,       // { id, choice } of the last swipe, for the reasons bar
  asking: false,    // after a "non": the question sheet replaces the deck until answered or skipped
  seenCount: 0,     // pending count at the last check
  busy: false,
};

/* ---------- model ---------- */
function swipes() { return state.data.gouts?.swipes || {}; }
function affinityOf(id) { return state.data.affinity?.offers?.[id] || null; }
function pendingOffers() { return items().filter((i) => i.kind === "offre" && i.status !== "clos" && !swipes()[i.id]); }

/** Newest first, then by note; every k-th slot goes to the least known or least liked offer. */
function buildOrder() {
  const pending = pendingOffers();
  const base = [...pending].sort((a, b) => (b.seen || "").localeCompare(a.seen || "") || (b.score ?? 0) - (a.score ?? 0));
  const explorePool = [...pending].filter((i) => {
    const a = affinityOf(i.id);
    return !a || !a.known || a.percent < 45;
  }).sort((a, b) => (affinityOf(a.id)?.evidence ?? 0) - (affinityOf(b.id)?.evidence ?? 0)
    || (affinityOf(a.id)?.percent ?? 50) - (affinityOf(b.id)?.percent ?? 50));
  const rate = Math.min(0.5, Math.max(0.05, state.data.gouts?.exploration ?? 0.25));
  const every = Math.max(2, Math.round(1 / rate));
  const taken = new Set();
  const out = [];
  while (out.length < pending.length) {
    const slot = out.length + 1;
    let pick = null, explore = false;
    if (slot % every === 0) {
      pick = explorePool.find((i) => !taken.has(i.id));
      explore = !!pick;
    }
    if (!pick) pick = base.find((i) => !taken.has(i.id));
    taken.add(pick.id);
    out.push({ id: pick.id, explore });
  }
  return out;
}

/* ---------- affinity on the board, the panel and the stats ---------- */
function affinityHTML(item) {
  if (item.kind !== "offre") return "";
  const sw = swipes()[item.id];
  const a = affinityOf(item.id);
  const bits = [];
  if (sw?.choice === "coeur") bits.push('<span class="aff aff-love" title="Coup de cœur au tri">★ coup de cœur</span>');
  if (a?.known) bits.push(`<span class="aff" title="Affinité apprise au tri (${a.evidence} swipes utiles)">affinité ${a.percent} %</span>`);
  return bits.length ? SEP + bits.join(SEP) : "";
}
function affinityFact(item) {
  const sw = swipes()[item.id];
  const a = affinityOf(item.id);
  const parts = [];
  parts.push(a?.known ? `${a.percent} % <span class="linked-sub">(${a.evidence} swipes utiles)</span>` : '<span class="linked-sub">pas encore assez de swipes</span>');
  if (sw) parts.push(`<span class="linked-sub">· trié « ${CHOICE_LABEL[sw.choice]} »${sw.reasons?.length ? " : " + sw.reasons.map((r) => REASON_BY_ID[r]?.label.toLowerCase()).join(", ") : ""}</span>`);
  return parts.join(" ");
}
function tasteStatsHTML() {
  const aff = state.data.affinity;
  if (!aff) return "";
  const sure = (aff.tags || []).filter((t) => t.n >= 1);
  const row = (t) => `<li><span class="taste-tag">${esc(tagLabel(t.value))}</span><span class="taste-dim">${esc(t.dim)}</span><span class="taste-score">${t.score > 0 ? "+" : ""}${Math.round(t.score * 100)}</span></li>`;
  const liked = sure.filter((t) => t.score > 0.15).slice(0, 6);
  const disliked = sure.filter((t) => t.score < -0.15).reverse().slice(0, 6);
  const counts = Object.values(swipes()).reduce((c, s) => ((c[s.choice] = (c[s.choice] || 0) + 1), c), {});
  return `
    <section class="taste">
      <h2>Ce que le tri a appris</h2>
      <p class="hint">${plural(aff.nSwipes, "offre triée", "offres triées")} · ${counts.coeur || 0} coups de cœur, ${counts.oui || 0} oui, ${counts.non || 0} non ·
        exploration ${Math.round(aff.exploration * 100)} %. Rien n’est filtré : l’affinité s’affiche à côté de la note.</p>
      ${sure.length ? `<div class="taste-cols">
        <div><h3>Plutôt oui</h3>${liked.length ? `<ul class="taste-list">${liked.map(row).join("")}</ul>` : '<p class="empty">Rien de net pour l’instant.</p>'}</div>
        <div><h3>Plutôt non</h3>${disliked.length ? `<ul class="taste-list">${disliked.map(row).join("")}</ul>` : '<p class="empty">Rien de net pour l’instant.</p>'}</div>
      </div>` : '<p class="empty">Trie quelques offres pour voir apparaître tes goûts.</p>'}
    </section>`;
}

/* ---------- rendering (the fiche itself is drawn by fiche.js) ---------- */
function triCardHTML(entryRef, depth) {
  const item = itemById(entryRef.id);
  if (!item) return "";
  const f = ficheOf(item.id);
  const a = affinityOf(item.id);
  const tags = state.data.tags?.[item.id];
  const chips = tags ? [...(tags.domaine || []), tags.structure, tags.nature, tags.secteur].filter(Boolean) : [];
  const badge = entryRef.explore
    ? '<span class="tri-badge-explore" title="Carte choisie hors de tes goûts appris, affinité cachée">Exploration</span>'
    : a?.known ? `<span class="tri-aff">affinité ${a.percent} %</span>` : '<span class="tri-aff muted">affinité à apprendre</span>';
  const remarks = humanDates(item.remarks);
  const facts = ficheFacts(item);
  if (item.score != null) facts.push(["Note", `${pipsHTML(item.score)} ${item.score}/5`]);
  const source = f ? `Fiche lue le ${esc(dayLabel(f.lue_le || item.seen))}${f.lisible ? "" : " · annonce illisible, d’après les notes de la veille"}` : "Pas encore de fiche complète : notes de la veille seulement";
  return `
    <article class="tri-card" data-id="${item.id}" data-depth="${depth}" ${depth ? 'aria-hidden="true"' : ""}>
      <div class="tri-stamp tri-stamp-no" aria-hidden="true">Non</div>
      <div class="tri-stamp tri-stamp-yes" aria-hidden="true">Oui</div>
      <div class="tri-stamp tri-stamp-love" aria-hidden="true">Coup de cœur</div>
      <div class="tri-card-scroll">
        <div class="tri-card-top">
          <span class="kind kind-offre">${esc(orgShort(item))}</span>
          ${badge}
        </div>
        <h3 class="tri-card-title">${esc(typo(item.title))}</h3>
        <p class="tri-card-org">${esc(item.org)}</p>
        ${onlineBannerHTML(item)}
        ${f?.en_bref ? `<p class="tri-lead">${esc(f.en_bref)}</p>` : ""}
        <dl class="tri-facts">${facts.map(([k, v]) => `<div><dt>${k}</dt><dd>${k === "Note" ? v : esc(v)}</dd></div>`).join("")}</dl>
        ${item.ethics ? `<p class="tri-eth"><span class="tri-eth-mark">${item.ethics.mark}</span> <span><strong>Éthique.</strong> ${esc(item.ethics.text)}</span></p>` : ""}
        ${ficheSections(item, { inCard: true })}
        ${remarks ? `<section class="fiche-sec"><h4>${f ? "Notes de la veille" : "Ce qu’en dit la veille"}</h4><p class="tri-remarks">${esc(remarks)}</p></section>` : ""}
        ${item.project ? `<p class="tri-project"><span>À mettre en avant</span> ${esc(item.project)}</p>` : ""}
        ${chips.length ? `<ul class="tri-chips" aria-label="Étiquettes">${chips.map((c) => `<li>${esc(tagLabel(c))}</li>`).join("")}</ul>` : ""}
      </div>
      <div class="tri-card-foot">
        <span class="tri-source">${source}</span>
        ${extLinkHTML(item, "Voir l’offre", "btn small")}
      </div>
    </article>`;
}

/** After a "non": what was wrong? Shown in place of the deck, so the question is really asked. */
function askHTML() {
  const item = itemById(tri.last.id);
  const sw = swipes()[tri.last.id] || {};
  const chosen = new Set(sw.reasons || []);
  const spotted = new Set(item.flags || []);
  return `
    <div class="tri-ask" role="group" aria-labelledby="tri-ask-q">
      <p class="tri-ask-kicker">Écartée · ${esc(orgShort(item))}</p>
      <h3 class="tri-ask-q" id="tri-ask-q">Qu’est-ce qui ne va pas&nbsp;?</h3>
      <p class="tri-ask-sub">${esc(typo(item.title))}. Plusieurs choix possibles ; la veille s’en sert pour mieux filtrer.
        ${spotted.size ? "Un point marque ce que l’annonce dit elle-même." : ""}</p>
      <div class="tri-ask-list">${reasonsFor("non").map((r, n) => `
        <button type="button" class="tri-reason big" data-reason="${r.id}" aria-pressed="${chosen.has(r.id)}">
          <kbd>${keyOf(n)}</kbd>${r.label}${spotted.has(r.id) ? '<span class="tri-spotted" title="Repéré dans l’annonce">•</span>' : ""}
        </button>`).join("")}
      </div>
      <label class="tri-ask-note"><span>Autre chose ? <span class="muted">facultatif</span></span>
        <input type="text" id="tri-note" maxlength="300" autocomplete="off" value="${esc(sw.note || "")}" placeholder="Ex. : trop orienté reporting, équipe trop petite…">
      </label>
      <div class="tri-ask-foot">
        <button class="btn primary" type="button" id="tri-ask-go">Carte suivante <kbd>Entrée</kbd></button>
        <span class="muted">ou <kbd>→</kbd> pour passer sans répondre</span>
      </div>
    </div>`;
}

function renderTri() {
  const left = tri.order.length - tri.pos;
  const total = tri.order.length;
  $("#tri-sub").textContent = left
    ? `${plural(left, "offre à trier", "offres à trier")}${total > left ? ` · ${total - left} déjà faites` : ""}`
    : "Tout est trié";
  const deck = $("#tri-deck");
  if (tri.asking) {
    deck.innerHTML = askHTML();
    $("#tri-ask-go").addEventListener("click", finishAsk);
  } else if (!left) {
    deck.innerHTML = `
      <div class="tri-empty">
        <p class="tri-empty-title">Tout est trié.</p>
        <p>Les coups de cœur et les oui restent dans « Nouveau », les non sont rangés dans « Clos ». La prochaine veille rouvrira le tri.</p>
        <button class="btn primary" type="button" id="tri-finish">Retour au tableau</button>
      </div>`;
    $("#tri-finish").addEventListener("click", closeTri);
  } else {
    // the top card is drawn last so it sits on top
    deck.innerHTML = tri.order.slice(tri.pos, tri.pos + 3).map((e, d) => triCardHTML(e, d)).reverse().join("");
    bindDrag(deck.querySelector('.tri-card[data-depth="0"]'));
  }
  $("#tri-actions").querySelectorAll("[data-act]").forEach((b) => {
    b.disabled = b.dataset.act === "undo" ? !tri.done.length : !left || tri.asking;
  });
  renderReasons();
  updateTriButton();
}

function renderReasons() {
  const el = $("#tri-reasons");
  const last = tri.last && swipes()[tri.last.id];
  // a "non" already had its own question: the bar is only for what was liked
  if (!last || tri.asking || last.choice === "non") { el.innerHTML = ""; return; }
  const item = itemById(tri.last.id);
  const chosen = new Set(last.reasons || []);
  el.innerHTML = `
    <p class="tri-reasons-q">Qu’est-ce qui te plaît pour <strong>${esc(orgShort(item))}</strong> ? <span class="muted">facultatif</span></p>
    <div class="tri-reasons-list">${reasonsFor(last.choice).map((r, n) => `
      <button type="button" class="tri-reason" data-reason="${r.id}" aria-pressed="${chosen.has(r.id)}"><kbd>${keyOf(n)}</kbd>${r.label}</button>`).join("")}
    </div>`;
}

function updateTriButton() {
  const n = pendingOffers().length;
  const b = $("#tri-open");
  b.hidden = !n && !tri.open;
  $("#tri-badge").textContent = n || "";
}

/* ---------- actions ---------- */
/** POST to the swipe route and merge what it returns into the state. */
async function swipeApi(id, body) { Object.assign(state.data, await api(`/api/swipe/${id}`, body)); }

async function swipe(choice) {
  if (tri.busy || tri.pos >= tri.order.length) return;
  const ref = tri.order[tri.pos];
  const card = $(`#tri-deck .tri-card[data-id="${ref.id}"]`);
  tri.busy = true;
  await flushReasons();
  await flyOut(card, choice);
  try {
    await swipeApi(ref.id, { choice, explore: ref.explore });
    tri.pos += 1;
    tri.done.push(ref.id);
    tri.last = { id: ref.id, choice };
    tri.asking = choice === "non";
  } catch (err) {
    toast(`Échec du tri : ${err.message}`);
  }
  tri.busy = false;
  renderTri();   // the board behind is redrawn once, when the pile closes
  if (tri.asking) $(".tri-ask .tri-reason")?.focus({ preventScroll: true });
}

/** Leave the refusal question: save the free note, then show the next card. */
async function finishAsk() {
  if (!tri.asking) return;
  const id = tri.last.id;
  const note = ($("#tri-note")?.value || "").trim();
  const before = swipes()[id]?.note || "";
  tri.asking = false;
  await flushReasons();
  if (note !== before) {
    try { await swipeApi(id, { note }); }
    catch (err) { toast(`Précision non enregistrée : ${err.message}`); }
  }
  renderTri();
  $("#tri-close").focus({ preventScroll: true });
}

async function undoSwipe() {
  if (tri.busy || !tri.done.length) return;
  const id = tri.done.pop();
  tri.busy = true;
  tri.asking = false;
  clearTimeout(reasonsTimer);
  reasonsSave = null;   // the swipe it was for is being removed
  try {
    await swipeApi(id, { undo: true });
    const at = tri.order.findIndex((e) => e.id === id);
    if (at >= 0) { const [e] = tri.order.splice(at, 1); tri.order.splice(tri.pos - 1, 0, e); }
    tri.pos = Math.max(0, tri.pos - 1);
    tri.last = tri.done.length ? { id: tri.done[tri.done.length - 1] } : null;
  } catch (err) {
    tri.done.push(id);
    toast(`Échec de l’annulation : ${err.message}`);
  }
  tri.busy = false;
  renderTri();
}

let reasonsTimer, reasonsSave = null;
async function flushReasons() {
  if (!reasonsSave) return;
  clearTimeout(reasonsTimer);
  const run = reasonsSave;
  reasonsSave = null;
  await run();
}
function toggleReason(reasonId) {
  const last = tri.last && swipes()[tri.last.id];
  if (!last) return;
  const set = new Set(last.reasons || []);
  set.has(reasonId) ? set.delete(reasonId) : set.add(reasonId);
  last.reasons = [...set];
  if (tri.asking) {
    const b = $(`#tri-deck [data-reason="${reasonId}"]`);
    if (b) b.setAttribute("aria-pressed", set.has(reasonId));
  } else renderReasons();
  const id = tri.last.id;
  const reasons = last.reasons;
  if (reasonsSave && reasonsSave.id !== id) flushReasons();
  clearTimeout(reasonsTimer);
  reasonsSave = async () => {
    try { await swipeApi(id, { reasons }); }
    catch (err) { toast(`Raisons non enregistrées : ${err.message}`); }
  };
  reasonsSave.id = id;
  reasonsTimer = setTimeout(flushReasons, 350);
}

/* ---------- motion ---------- */
const reduceMotion = () => matchMedia("(prefers-reduced-motion: reduce)").matches;

function setStamps(card, dx, dy) {
  const up = Math.max(0, -dy - Math.abs(dx) * 0.5);
  card.querySelector(".tri-stamp-yes").style.opacity = Math.min(1, Math.max(0, dx / 110));
  card.querySelector(".tri-stamp-no").style.opacity = Math.min(1, Math.max(0, -dx / 110));
  card.querySelector(".tri-stamp-love").style.opacity = Math.min(1, up / 110);
}

function flyOut(card, choice) {
  return new Promise((resolve) => {
    if (!card || reduceMotion()) return resolve();
    const w = window.innerWidth;
    const to = { non: [-w, 40, -24], oui: [w, 40, 24], coeur: [0, -window.innerHeight, 0] }[choice];
    setStamps(card, choice === "oui" ? 200 : choice === "non" ? -200 : 0, choice === "coeur" ? -200 : 0);
    card.style.transition = "transform .32s cubic-bezier(.3,.7,.4,1), opacity .32s";
    card.style.transform = `translate(${to[0]}px, ${to[1]}px) rotate(${to[2]}deg)`;
    card.style.opacity = "0";
    setTimeout(resolve, 260);
  });
}

function bindDrag(card) {
  if (!card) return;
  let start = null;
  card.addEventListener("pointerdown", (e) => {
    if (e.button !== 0 || e.target.closest("a, button")) return;
    const sc = card.querySelector(".tri-card-scroll");
    if (sc && e.target === sc && e.offsetX > sc.clientWidth) return; // the scrollbar
    start = { x: e.clientX, y: e.clientY };
    card.setPointerCapture(e.pointerId);
    card.style.transition = "none";
    card.classList.add("dragging");
  });
  card.addEventListener("pointermove", (e) => {
    if (!start) return;
    const dx = e.clientX - start.x, dy = e.clientY - start.y;
    card.style.transform = `translate(${dx}px, ${dy}px) rotate(${dx / 18}deg)`;
    setStamps(card, dx, dy);
  });
  const end = (e) => {
    if (!start) return;
    const dx = e.clientX - start.x, dy = e.clientY - start.y;
    start = null;
    card.classList.remove("dragging");
    if (dy < -120 && Math.abs(dx) < 140) return swipe("coeur");
    if (dx > 120) return swipe("oui");
    if (dx < -120) return swipe("non");
    card.style.transition = "transform .3s var(--ease)";
    card.style.transform = "";
    setStamps(card, 0, 0);
  };
  card.addEventListener("pointerup", end);
  card.addEventListener("pointercancel", end);
}

/* ---------- open / close ---------- */
let triReturnFocus = null;
function openTri() {
  tri.order = buildOrder();
  tri.pos = 0;
  tri.done = [];
  tri.last = null;
  tri.asking = false;
  tri.open = true;
  triReturnFocus = document.activeElement;
  if (state.openId) closePanel();
  $("#tri").hidden = false;
  document.body.classList.add("tri-on");
  renderTri();
  $("#tri-close").focus({ preventScroll: true });
}
function closeTri() {
  if (tri.asking) { finishAsk(); }
  tri.open = false;
  tri.seenCount = pendingOffers().length;
  $("#tri").hidden = true;
  document.body.classList.remove("tri-on");
  updateTriButton();
  renderBoard();
  if (state.view === "stats") renderStats();
  (triReturnFocus && document.contains(triReturnFocus) ? triReturnFocus : $("#tri-open"))?.focus?.({ preventScroll: true });
}

/** Called by app.js after a background refresh: a veille may have brought new cards. */
function triAfterRefresh() {
  const n = pendingOffers().length;
  if (!tri.open && n > tri.seenCount) openTri();
  tri.seenCount = n;
  updateTriButton();
}

/** autoOpen: false when Filon opens on a given card (a notification), or anywhere else than the board. */
function setupTri({ autoOpen = true } = {}) {
  $("#tri-open").addEventListener("click", openTri);
  $("#tri-close").addEventListener("click", closeTri);
  $("#tri-actions").addEventListener("click", (e) => {
    const b = e.target.closest("[data-act]");
    if (!b || b.disabled) return;
    b.dataset.act === "undo" ? undoSwipe() : swipe(b.dataset.act);
  });
  $("#tri").addEventListener("click", (e) => {   // reason buttons, in the bar or in the refusal question
    const b = e.target.closest("[data-reason]");
    if (b) toggleReason(b.dataset.reason);
  });
  document.addEventListener("keydown", (e) => {
    if (!tri.open || e.ctrlKey || e.metaKey || e.altKey) return;
    const stop = () => { e.preventDefault(); e.stopImmediatePropagation(); };
    if (e.target.matches?.("input, textarea")) {
      // typing the free note: only Enter and Escape mean something
      if (e.key === "Enter") { stop(); finishAsk(); }
      else if (e.key === "Escape") { stop(); e.target.blur(); }
      return;
    }
    if (tri.asking) {
      if (["Enter", "ArrowRight", "ArrowLeft", "ArrowUp", "Escape"].includes(e.key)) { stop(); finishAsk(); return; }
      if (e.key === "Backspace" || e.key === "z") { stop(); undoSwipe(); return; }
    } else {
      const card = $('#tri-deck .tri-card[data-depth="0"] .tri-card-scroll');
      const keys = { ArrowLeft: () => swipe("non"), ArrowRight: () => swipe("oui"), ArrowUp: () => swipe("coeur"),
        ArrowDown: () => card?.scrollBy({ top: 160, behavior: reduceMotion() ? "auto" : "smooth" }),
        Backspace: undoSwipe, z: undoSwipe, Escape: closeTri };
      if (keys[e.key]) { stop(); keys[e.key](); return; }
    }
    if (/^[0-9]$/.test(e.key) && tri.last) {
      const list = reasonsFor(tri.asking ? "non" : swipes()[tri.last.id]?.choice);
      const r = list[e.key === "0" ? 9 : Number(e.key) - 1];
      if (r) { stop(); toggleReason(r.id); }
    }
  }, true);
  // keep keyboard focus inside the overlay
  $("#tri").addEventListener("keydown", (e) => {
    if (e.key !== "Tab") return;
    const f = [...$("#tri").querySelectorAll("button:not(:disabled), a[href]")].filter((x) => x.offsetParent);
    if (!f.length) return;
    if (e.shiftKey && document.activeElement === f[0]) { e.preventDefault(); f[f.length - 1].focus(); }
    else if (!e.shiftKey && document.activeElement === f[f.length - 1]) { e.preventDefault(); f[0].focus(); }
  });

  tri.seenCount = pendingOffers().length;
  updateTriButton();
  // at launch, open straight away if there are cards left to sort
  if (tri.seenCount && autoOpen) openTri();
}
