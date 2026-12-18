"use strict";

/* ==========================================================================
   Filon : le tri façon Tinder
   Les offres pas encore triées passent en pile, une par une.
   Flèche gauche : non (la fiche est écartée si elle était dans « Nouveau »), flèche droite : oui, ↑ coup de cœur.
   Les raisons sont facultatives : elles se cochent sur la carte affichée, avant de choisir. L'affinité apprise ne filtre rien : c'est un signal.
   Une carte sur quatre (selon gouts.json) est une carte d'exploration, montrée sans affinité.
   ========================================================================== */

/** One fixed order, for a yes as for a no: a key always ticks the same reason (1 Sujet … 0 Éthique). */
const TRI_REASONS = [
  { id: "sujet", label: "Sujet" },
  { id: "nature", label: "Type de poste" },
  { id: "structure", label: "Structure" },
  { id: "secteur", label: "Secteur" },
  { id: "paie", label: "Paie" },
  { id: "lieu", label: "Lieu" },
  { id: "dates", label: "Dates" },
  { id: "duree", label: "Durée" },
  { id: "niveau", label: "Niveau demandé" },
  { id: "ethique", label: "Éthique" },
];
const REASON_BY_ID = Object.fromEntries(TRI_REASONS.map((r) => [r.id, r]));
const keyOf = (n) => (n === 9 ? "0" : String(n + 1));
const reasonOfKey = (k) => TRI_REASONS[k === "0" ? 9 : Number(k) - 1];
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
const CHOICE_LABEL = { non: "écartée", oui: "gardée", coeur: "coup de cœur" };
const tagLabel = (v) => TAG_LABEL[v] || String(v).replace(/-/g, " ");

const tri = {
  open: false,
  order: [],        // [{ id, explore }]
  pos: 0,
  done: [],         // ids swiped in this session, for undo
  last: null,       // { id, choice } of the last swipe, for the refusal question
  pending: new Set(), // reasons ticked on the card on top, sent with its swipe
  said: "",         // what the last action did, read out with the count
  asking: false,    // after a "non": the question sheet replaces the deck until answered or skipped
  busy: false,
};

/* ---------- model ---------- */
function swipes() { return state.data.gouts?.swipes || {}; }
function affinityOf(id) { return state.data.affinity?.offers?.[id] || null; }
function pendingOffers() { return items().filter((i) => i.kind === "offre" && i.status !== "clos" && !swipes()[i.id]); }
/** An offer kept at the sort and still waiting in « Nouveau »: its swipe, or null. For the board's mark. */
function keptAtTri(item) {
  const sw = item?.kind === "offre" && item.status === "nouveau" ? swipes()[item.id] : null;
  return sw && sw.choice !== "non" ? sw : null;
}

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
function affinityFact(item) {
  const sw = swipes()[item.id];
  const a = affinityOf(item.id);
  const parts = [];
  parts.push(a?.known ? `${a.percent} % <span class="linked-sub">d’après ${plural(Math.max(1, Math.round(a.evidence)), "offre proche triée", "offres proches triées")}</span>` : '<span class="linked-sub">trie encore quelques offres pour la connaître</span>');
  if (sw) parts.push(`<span class="linked-sub">Au tri : <span class="pen">${CHOICE_LABEL[sw.choice]}</span>${sw.reasons?.length ? " (" + sw.reasons.map((r) => REASON_BY_ID[r]?.label.toLowerCase()).join(", ") + ")" : ""}.</span>`);
  return parts.join("<br>");
}
function tasteStatsHTML() {
  const aff = state.data.affinity;
  if (!aff) return "";
  const sure = (aff.tags || []).filter((t) => t.n >= 1);
  const row = (t) => `<li><span class="taste-tag">${esc(tagLabel(t.value))}</span><span class="taste-dim">${esc(t.dim)}</span></li>`;
  const liked = sure.filter((t) => t.score > 0.15).slice(0, 6);
  const disliked = sure.filter((t) => t.score < -0.15).reverse().slice(0, 6);
  const counts = Object.values(swipes()).reduce((c, s) => ((c[s.choice] = (c[s.choice] || 0) + 1), c), {});
  return `
    <section class="taste">
      <h2>Ce que le tri a appris</h2>
      <p class="hint">Sur ${plural(aff.nSwipes, "offre triée", "offres triées")}, tu en as gardé ${counts.oui || 0}, écarté ${counts.non || 0} et entouré ${plural(counts.coeur || 0, "coup de cœur", "coups de cœur")}.
        Rien n’est caché pour autant : l’affinité s’affiche seulement à côté de la note.</p>
      ${sure.length ? `<div class="taste-cols">
        <div><h3>Ce que tu gardes</h3>${liked.length ? `<ul class="taste-list">${liked.map(row).join("")}</ul>` : '<p class="empty">Rien de net pour l’instant.</p>'}</div>
        <div><h3>Ce que tu écartes</h3>${disliked.length ? `<ul class="taste-list">${disliked.map(row).join("")}</ul>` : '<p class="empty">Rien de net pour l’instant.</p>'}</div>
      </div>` : '<p class="empty">Trie quelques offres pour voir apparaître tes goûts.</p>'}
    </section>`;
}

/* ---------- rendering (the fiche itself is drawn by fiche.js) ---------- */
/** The same offer already followed (server: same link, or same structure and a close title). */
function triDupHTML(item) {
  const others = (item.doublons || []).map(itemById).filter(Boolean);
  if (!others.length) return "";
  const where = (o) => {
    const sw = swipes()[o.id];
    if (o.status === "nouveau") return sw ? `${CHOICE_LABEL[sw.choice]} au tri, dans « Nouveau »` : "elle aussi dans la pile";
    if (o.status === "clos") return `close${entry(o.id).closeReason ? ` (${esc(entry(o.id).closeReason)})` : ""}`;
    return `déjà en « ${COLUMN_BY_ID[o.status].title} »${sw?.choice === "coeur" ? ", coup de cœur" : ""}`;
  };
  const tracked = others.some((o) => o.status !== "nouveau" || swipes()[o.id]);
  return `<div class="dup-banner tri-dup" role="note"><p><strong>${tracked ? "Déjà suivie ?" : "Doublon possible."}</strong>
    Même offre que ${others.map((o) => `${state.codes[o.id] ? `<span class="tri-dup-code">${state.codes[o.id]}</span> ` : ""}« ${esc(typo(o.title))} », ${esc(orgShort(o))}, ${where(o)}`).join(" ; ")}.
    Si c’est la même, écarte celle-ci.</p></div>`;
}

function triCardHTML(entryRef, depth) {
  const item = itemById(entryRef.id);
  if (!item) return "";
  const f = ficheOf(item.id);
  const a = affinityOf(item.id);
  const tags = state.data.tags?.[item.id];
  const chips = tags ? [...(tags.domaine || []), tags.structure, tags.nature, tags.secteur].filter(Boolean) : [];
  const badge = entryRef.explore
    ? '<span class="tri-aff" title="De temps en temps, le tri montre une offre loin de ce que tu gardes d’habitude, sans affinité, pour ne pas t’enfermer">Hors de tes habitudes</span>'
    : a?.known ? `<span class="tri-aff">affinité ${a.percent} %</span>` : "";
  const remarks = humanDates(item.remarks);
  const facts = ficheFacts(item);
  if (item.score != null) facts.push(["Note de la veille", `${item.score} sur 5`]);
  const source = f ? `Fiche lue le ${esc(dayLabel(f.lue_le || item.seen))}${f.lisible ? "" : ", d’après les notes de la veille : l’annonce était illisible"}` : "Pas encore de fiche complète : seulement les notes de la veille";
  return `
    <article class="tri-card" data-id="${item.id}" data-depth="${depth}" ${depth ? "inert" : ""}>
      <div class="tri-stamp tri-stamp-no" aria-hidden="true">Écartée</div>
      <div class="tri-stamp tri-stamp-yes" aria-hidden="true">Gardée</div>
      <div class="tri-stamp tri-stamp-love" aria-hidden="true">Coup de cœur</div>
      <div class="tri-card-scroll">
        <div class="tri-card-top">
          ${badge}
        </div>
        ${triDupHTML(item)}
        <h3 class="tri-card-title">${esc(typo(item.title))}</h3>
        <p class="tri-card-org">${esc(item.org)}</p>
        ${onlineBannerHTML(item)}
        ${f?.en_bref ? `<p class="tri-lead">${esc(f.en_bref)}</p>` : ""}
        <dl class="tri-facts">${facts.map(([k, v]) => `<div><dt>${k}</dt><dd>${esc(v)}</dd></div>`).join("")}</dl>
        ${item.ethics ? `<p class="tri-eth">Éthique : ${ethicsHTML(item.ethics)}</p>` : ""}
        ${ficheSections(item, { inCard: true })}
        ${remarks ? `<section class="fiche-sec"><h4>${f ? "Notes de la veille" : "Ce qu’en dit la veille"}</h4><p class="tri-remarks">${esc(remarks)}</p></section>` : ""}
        ${item.project ? `<p class="tri-project"><strong>À mettre en avant :</strong> ${esc(item.project)}</p>` : ""}
        ${chips.length ? `<ul class="tri-chips" aria-label="Étiquettes">${chips.map((c) => `<li>${esc(tagLabel(c))}</li>`).join("")}</ul>` : ""}
      </div>
      <div class="tri-card-foot">
        <span class="tri-source">${source}</span>
        ${extLinkHTML(item, "Voir l’offre", "btn small")}
      </div>
    </article>`;
}

/** After a "non": why? Shown in place of the deck, optional: Enter or → goes on without answering. */
function askHTML() {
  const item = itemById(tri.last.id);
  const sw = swipes()[tri.last.id] || {};
  const chosen = new Set(sw.reasons || []);
  const spotted = new Set(item.flags || []);
  return `
    <div class="tri-ask" role="group" aria-labelledby="tri-ask-q">
      <h3 class="tri-ask-q" id="tri-ask-q">Écartée. Pourquoi ?</h3>
      <p class="tri-ask-sub">${esc(orgShort(item))}, ${esc(typo(item.title))}. Facultatif : la veille s’en sert pour mieux choisir.
        ${spotted.size ? "Le point rouge marque ce que l’annonce dit elle-même." : ""}</p>
      <div class="tri-ask-list">${TRI_REASONS.map((r, n) => `
        <button type="button" class="tri-reason big" data-reason="${r.id}" aria-pressed="${chosen.has(r.id)}" aria-keyshortcuts="${keyOf(n)}">
          <kbd>${keyOf(n)}</kbd>${r.label}${spotted.has(r.id) ? '<span class="tri-spotted" title="Repéré dans l’annonce">•</span>' : ""}
        </button>`).join("")}
      </div>
      <label class="tri-ask-note"><span>Autre chose</span>
        <input type="text" id="tri-note" maxlength="300" autocomplete="off" value="${esc(sw.note || "")}" placeholder="Trop orienté reporting, équipe trop petite…">
      </label>
      <div class="tri-ask-foot">
        <button class="btn primary" type="button" id="tri-ask-go">Offre suivante <kbd>Entrée</kbd></button>
      </div>
    </div>`;
}

function renderTri() {
  const left = tri.order.length - tri.pos;
  const total = tri.order.length;
  $("#tri-sub").textContent = (tri.said ? `${tri.said} ` : "") + (left
    ? `${plural(left, "offre à trier", "offres à trier")}${total > left ? `, ${total - left} déjà ${total - left > 1 ? "faites" : "faite"}` : ""}.`
    : "Tout est trié.");
  const deck = $("#tri-deck");
  if (tri.asking) {
    deck.innerHTML = askHTML();
    $("#tri-ask-go").addEventListener("click", finishAsk);
  } else if (!left) {
    deck.innerHTML = `
      <div class="tri-empty">
        <p class="tri-empty-title">Tout est trié.</p>
        <p>Les offres gardées restent dans « Nouveau », marquées « gardée », et les écartées sont rangées dans « Clos ».
          ${keptThisTime().length ? "Passe en « Cette semaine » celles qui te décident : Filon demande alors le kit de candidature à la veille." : "La prochaine veille en apportera d’autres."}</p>
        ${keptListHTML()}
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

/** The offers kept or loved during this session, to move on to « À faire » from the last screen. */
function keptThisTime() {
  return tri.done.map(itemById).filter((i) => i && ["oui", "coeur"].includes(swipes()[i.id]?.choice));
}
function keptListHTML() {
  const kept = keptThisTime();
  if (!kept.length) return "";
  return `<ul class="tri-kept" aria-label="Gardées pendant ce tri">${kept.map((i) => `
    <li><span class="grow"><span class="linked-name">${esc(typo(i.title))}</span><br>
      <span class="linked-sub">${esc(orgShort(i))}, ${CHOICE_LABEL[swipes()[i.id].choice]}${i.status !== "nouveau" ? `, en « ${COLUMN_BY_ID[i.status].title} »` : ""}</span></span>
      ${i.status === "nouveau" ? `<button class="btn small" type="button" data-tri-move="${i.id}">Cette semaine</button>` : ""}</li>`).join("")}</ul>`;
}

/** What decides, ticked on the card on top before choosing: the same keys whatever the choice. */
function renderReasons() {
  const el = $("#tri-reasons");
  const ref = tri.order[tri.pos];
  if (!tri.open || !ref || tri.asking) { el.innerHTML = ""; return; }
  const item = itemById(ref.id);
  el.innerHTML = `
    <p class="tri-reasons-q" id="tri-reasons-q">Ce qui décide pour <strong>${esc(orgShort(item))}</strong>, à cocher avant de choisir <span class="muted">(facultatif)</span></p>
    <div class="tri-reasons-list" role="group" aria-labelledby="tri-reasons-q">${TRI_REASONS.map((r, n) => `
      <button type="button" class="tri-reason" data-reason="${r.id}" aria-pressed="${tri.pending.has(r.id)}" aria-keyshortcuts="${keyOf(n)}"><kbd>${keyOf(n)}</kbd>${r.label}</button>`).join("")}
    </div>`;
}

function updateTriButton() {
  const n = pendingOffers().length;
  const b = $("#tri-open");
  b.hidden = !n && !tri.open;
  $("#tri-badge").innerHTML = n ? `${n}<span class="visually-hidden"> ${n > 1 ? "offres" : "offre"} à trier</span>` : "";
}

/* ---------- « Aujourd'hui »: the newest offers to sort, one click each, without opening the pile ---------- */
const TODAY_SORT = 3;
function todaySortHTML() {
  const pending = pendingOffers()
    .sort((a, b) => (b.seen || "").localeCompare(a.seen || "") || (b.score ?? 0) - (a.score ?? 0));
  if (!pending.length) return "";
  const row = (i) => {
    const who = esc(orgShort(i));
    const facts = [i.score != null ? `${i.score}/5` : "", i.payMin == null ? "paie inconnue" : esc(i.pay), esc(placeShort(i))].filter(Boolean).join(SEP);
    return `<li class="today-sort-row">
      <button class="linked-btn grow" type="button" data-open="${i.id}"><span class="linked-name">${esc(typo(i.title))}</span>
        <span class="linked-sub">${who}${facts ? `${SEP}${facts}` : ""}</span></button>
      <span class="row today-sort-acts">
        <button class="btn ghost small" type="button" data-quick="non" data-id="${i.id}" aria-label="Écarter ${who}">Écarter</button>
        <button class="btn small" type="button" data-quick="oui" data-id="${i.id}" aria-label="Garder ${who}">Garder</button>
        <button class="btn ghost small" type="button" data-quick="coeur" data-id="${i.id}" aria-label="Coup de cœur pour ${who}">Coup de cœur</button>
      </span></li>`;
  };
  return `
    <section class="today-sort" aria-labelledby="today-sort-title">
      <h3 class="today-sort-title" id="today-sort-title">À trier <span class="count">${pending.length}</span></h3>
      <ul class="today-sort-list">${pending.slice(0, TODAY_SORT).map(row).join("")}</ul>
      <button class="btn ghost small" type="button" data-sort-all aria-keyshortcuts="t">Tout trier <kbd>t</kbd></button>
    </section>`;
}
/** A choice made from « Aujourd'hui »: the same as in the pile (a « non » closes a card in « Nouveau »), with undo. */
async function quickSwipe(id, choice) {
  if (tri.busy || !CHOICE_LABEL[choice]) return;
  const item = itemById(id);
  tri.busy = true;
  try {
    await swipeApi(id, { choice });
    renderBoard();
    updateTriButton();
    const next = $("#agenda [data-quick]") || $("#agenda [data-today-more]") || $("#today-title");
    next?.focus?.({ preventScroll: true });
    toast(`${orgShort(item)} : ${CHOICE_LABEL[choice]}`, async () => {
      await swipeApi(id, { undo: true });
      renderBoard();
      updateTriButton();
    });
  } catch (err) {
    toast(`Échec du tri : ${err.message}`);
  }
  tri.busy = false;
}

/* ---------- actions ---------- */
/** POST to the swipe route and merge what it returns into the state. */
async function swipeApi(id, body) { Object.assign(state.data, await api(`/api/swipe/${id}`, body)); }

async function swipe(choice) {
  if (tri.busy || tri.pos >= tri.order.length) return;
  const ref = tri.order[tri.pos];
  const card = $(`#tri-deck .tri-card[data-id="${ref.id}"]`);
  const reasons = [...tri.pending];
  tri.busy = true;
  await flushReasons();
  await flyOut(card, choice);
  try {
    await swipeApi(ref.id, { choice, explore: ref.explore });
    tri.pos += 1;
    tri.done.push(ref.id);
    tri.last = { id: ref.id, choice };
    tri.asking = choice === "non";
    tri.pending = new Set();
    tri.said = `${orgShort(itemById(ref.id))} : ${CHOICE_LABEL[choice]}.`;
    if (reasons.length) {
      try { await swipeApi(ref.id, { reasons }); }
      catch (err) { toast(`Raisons non enregistrées : ${err.message}`); }
    }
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
  const reasons = swipes()[id]?.reasons || [];
  tri.busy = true;
  tri.asking = false;
  clearTimeout(reasonsTimer);
  reasonsSave = null;   // the swipe it was for is being removed
  try {
    await swipeApi(id, { undo: true });
    const at = tri.order.findIndex((e) => e.id === id);
    if (at >= 0) { const [e] = tri.order.splice(at, 1); tri.order.splice(tri.pos - 1, 0, e); }
    tri.pos = Math.max(0, tri.pos - 1);
    tri.last = null;
    tri.pending = new Set(reasons);   // the card comes back with what had been ticked
    tri.said = `${orgShort(itemById(id))} : choix annulé.`;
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
  if (!tri.asking) {
    // the card on top: kept locally, sent with its swipe
    if (tri.pos >= tri.order.length) return;
    tri.pending.has(reasonId) ? tri.pending.delete(reasonId) : tri.pending.add(reasonId);
    $(`#tri-reasons [data-reason="${reasonId}"]`)?.setAttribute("aria-pressed", tri.pending.has(reasonId));
    return;
  }
  const last = tri.last && swipes()[tri.last.id];
  if (!last) return;
  const set = new Set(last.reasons || []);
  set.has(reasonId) ? set.delete(reasonId) : set.add(reasonId);
  last.reasons = [...set];
  $(`#tri-deck [data-reason="${reasonId}"]`)?.setAttribute("aria-pressed", set.has(reasonId));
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
/** The pile is modal: what lies behind it leaves the accessibility tree too, not just the Tab order. */
function setTriBackground(off) {
  ["main", ".masthead", "#panel", "#compare-tray"].forEach((sel) => { const el = $(sel); if (el) el.inert = off; });
}
function openTri() {
  tri.order = buildOrder();
  tri.pos = 0;
  tri.done = [];
  tri.last = null;
  tri.pending = new Set();
  tri.said = "";
  tri.asking = false;
  tri.open = true;
  triReturnFocus = document.activeElement === document.body ? null : document.activeElement;   // opened with t: back to Trier
  if (state.openId) closePanel();
  $("#tri").hidden = false;
  document.body.classList.add("tri-on");
  setTriBackground(true);
  renderTri();
  $("#tri-close").focus({ preventScroll: true });
}
function closeTri() {
  if (tri.asking) { finishAsk(); }
  tri.open = false;
  $("#tri").hidden = true;
  document.body.classList.remove("tri-on");
  setTriBackground(false);
  updateTriButton();
  renderBoard();
  if (state.view === "stats") renderStats();
  (triReturnFocus && document.contains(triReturnFocus) ? triReturnFocus : $("#tri-open"))?.focus?.({ preventScroll: true });
}

/** Called by app.js after a background refresh: a veille may have brought new cards. The pile waits
    to be opened: the morning look at the board comes first. */
function triAfterRefresh() {
  updateTriButton();
}

function setupTri() {
  $("#tri-open").addEventListener("click", openTri);
  $("#tri-close").addEventListener("click", closeTri);
  $("#tri-actions").addEventListener("click", (e) => {
    const b = e.target.closest("[data-act]");
    if (!b || b.disabled) return;
    b.dataset.act === "undo" ? undoSwipe() : swipe(b.dataset.act);
  });
  $("#tri").addEventListener("click", async (e) => {   // reason buttons, in the bar or in the refusal question
    const b = e.target.closest("[data-reason]");
    if (b) toggleReason(b.dataset.reason);
    const move = e.target.closest("[data-tri-move]");
    if (move && !move.disabled) {
      move.disabled = true;
      await moveTo(move.dataset.triMove, "a_faire");
      const next = $(`#tri [data-tri-move]:not([data-tri-move="${move.dataset.triMove}"])`)?.dataset.triMove;
      renderTri();
      (next ? $(`#tri [data-tri-move="${next}"]`) : $("#tri-finish"))?.focus({ preventScroll: true });
    }
  });
  // t opens the pile from anywhere, as the Trier button says
  document.addEventListener("keydown", (e) => {
    if (e.key !== "t" || tri.open || e.ctrlKey || e.metaKey || e.altKey || typing() || state.view === "setup"
        || document.querySelector("dialog[open]") || $("#tri-open").hidden) return;
    e.preventDefault();
    openTri();
  });
  // Back in the browser leaves the pile too
  window.addEventListener("popstate", () => { if (tri.open) closeTri(); });
  document.addEventListener("keydown", (e) => {
    if (!tri.open || e.ctrlKey || e.metaKey || e.altKey || document.querySelector("dialog[open]")) return;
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
    // a digit always ticks the same reason, on what is shown: the refusal question, or the card on top
    if (/^[0-9]$/.test(e.key) && (tri.asking || tri.pos < tri.order.length)) { stop(); toggleReason(reasonOfKey(e.key).id); }
  }, true);
  // keep keyboard focus inside the overlay
  $("#tri").addEventListener("keydown", (e) => {
    if (e.key !== "Tab") return;
    const f = [...$("#tri").querySelectorAll("button:not(:disabled), a[href], input")].filter((x) => x.offsetParent && !x.closest("[inert]"));
    if (!f.length) return;
    if (e.shiftKey && document.activeElement === f[0]) { e.preventDefault(); f[f.length - 1].focus(); }
    else if (!e.shiftKey && document.activeElement === f[f.length - 1]) { e.preventDefault(); f[0].focus(); }
  });

  updateTriButton();
}
