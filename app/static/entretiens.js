"use strict";

/* ==========================================================================
   Filon : préparer les entretiens. L'onglet réunit, dans cet ordre :
   - les entretiens à venir (offres « En discussion », ou dont la prochaine action est un entretien) :
     la date tirée de « Prochaine action », la préparation écrite par la veille, la check-list,
     les questions de l'offre et le journal « Après l'entretien », sans repasser par la fiche ;
   - la banque de questions (le serveur la construit, banque.py) : ce qu'on t'a demandé,
     les questions techniques des préparations, les classiques et les tiennes ;
   - l'entraînement, qui prend tout l'écran tant qu'il dure.
   Ton travail sur chaque question (prête, à retravailler, ta réponse) est gardé dans suivi.json :
   la veille relit les réponses à retravailler pour la préparation suivante.
   ========================================================================== */

const ENT_SOURCE = { journal: "Posée en entretien", preparation: "Préparation", classique: "Classique", perso: "La mienne" };
const ENT_ETAT = { prete: "Prête", revoir: "À retravailler" };
const PRACTICE_SECONDS = 120;
/** Said once each by the timer to a screen reader, never every second. */
const PRACTICE_MARKS = { 60: "Plus qu’une minute", 30: "Plus que trente secondes" };
const ent = {
  etat: "all", source: "all", offer: null, practice: null, timer: null,
  folds: new Map(),     // fold key -> open, kept across renders
  dirty: new Map(),     // field id -> text typed and not yet saved (it wins over the last server copy)
  savers: new Map(),    // question key -> debounced save of its answer
  docs: {},             // offer id -> the veille's preparation, rendered once
};

/* ---------- the bank, near-duplicates of one offer shown once ---------- */
const bank = () => state.data.banque || [];
const STOP_WORDS = new Set("comment pourquoi quel quelle quels quelles quoi faire fais ferais ferait avec dans pour sans entre leur leurs votre notre cette sont etre avoir peux peut tout tous plus moins comme quand".split(" "));
function contentWords(text) {
  const t = text.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
  return new Set(t.split(/[^a-z0-9]+/).filter((w) => w.length > 3 && !STOP_WORDS.has(w)).map((w) => w.replace(/[sx]$/, "")));
}
/** Two wordings of one question: same offer, and most of their full words in common. */
function sameQuestion(a, b) {
  if (!a.sources.some((s) => s.id && b.sources.some((t) => t.id === s.id))) return false;
  const wa = contentWords(a.texte), wb = contentWords(b.texte);
  const common = [...wa].filter((w) => wb.has(w)).length;
  return common >= 3 && common / Math.min(wa.size, wb.size) >= 0.6;
}
/** The bank as shown: the wording asked in an interview (sorted first by the server) absorbs the others.
    Only the display merges them: the data keeps both. */
function bankShown() {
  const out = [];
  for (const q of bank()) {
    const twin = out.find((p) => sameQuestion(p, q));
    if (twin) twin.alts.push(q);
    else out.push({ ...q, alts: [] });
  }
  return out.map((q) => ({ ...q, allSources: [...q.sources, ...q.alts.flatMap((a) => a.sources)] }));
}
const filtering = () => ent.etat !== "all" || ent.source !== "all" || !!ent.offer;
function bankFiltered() {
  return bankShown().filter((q) =>
    (ent.etat === "all" || (ent.etat === "todo" ? !q.etat : q.etat === ent.etat))
    && (ent.source === "all" || q.allSources.some((s) => s.type === ent.source))
    && (!ent.offer || q.allSources.some((s) => s.id === ent.offer)));
}
/** Questions of one offer in the bank: its preparation and what was asked there. */
const bankForOffer = (id) => bankShown().filter((q) => q.allSources.some((s) => s.id === id));

function sourceChip(s) {
  const where = s.org ? `, ${esc(s.org)}` : "";
  const when = s.type === "journal" && s.date ? ` le ${esc(shortDate(s.date))}` : "";
  return `<span class="ent-src ent-src-${s.type}">${ENT_SOURCE[s.type]}${where}${when}</span>`;
}
function sourcesHTML(q) {
  const seen = new Set();
  return q.allSources.filter((s) => { const k = `${s.type}|${s.id}|${s.date}`; return !seen.has(k) && seen.add(k); }).map(sourceChip).join(" ");
}

function etatButtons(q) {
  return `<span class="needs-toggle ent-etat" role="group" aria-label="Où tu en es">${Object.entries(ENT_ETAT).map(([k, label]) =>
    `<button type="button" id="ent-e-${q.key}-${k}" data-ent-etat="${k}" aria-pressed="${q.etat === k}">${label}</button>`).join("")}</span>`;
}

const foldOpen = (key, byDefault = false) => (ent.folds.has(key) ? ent.folds.get(key) : byDefault);

function questionHTML(q) {
  const alts = q.alts.length
    ? `<p class="hint ent-alt">Aussi formulée : ${q.alts.map((a) => `« ${esc(a.texte)} »`).join(", ")}</p>` : "";
  return `<li class="ent-q is-${q.etat || "todo"}" data-key="${q.key}">
    <div class="ent-q-head">
      <p class="ent-q-text">${esc(q.texte)}</p>
      ${etatButtons(q)}
    </div>
    <p class="ent-q-meta">${sourcesHTML(q)}${q.essais ? ` <span class="hint">${plural(q.essais, "essai", "essais")}</span>` : ""}</p>
    ${alts}
    ${q.aide ? `<p class="hint">À revoir : ${esc(q.aide)}</p>` : ""}
    <details data-fold="q:${q.key}" ${foldOpen(`q:${q.key}`) ? "open" : ""}>
      <summary>${q.reponse ? "Ta réponse" : "Préparer ta réponse"}</summary>
      <label class="visually-hidden" for="ent-r-${q.key}">Ta réponse</label>
      <textarea class="notes" id="ent-r-${q.key}" data-ent-reponse rows="4" placeholder="Les points à dire, l’exemple à raconter (situation, action, résultat)…">${esc(q.reponse)}</textarea>
      ${q.sources.some((s) => s.type === "perso") ? `<button class="linkish" type="button" id="ent-x-${q.key}" data-ent-remove>Retirer cette question</button>` : ""}
    </details>
  </li>`;
}

/* ---------- interviews to come: everything about each one, in one place ---------- */
const isUpcoming = (i) => i.status !== "clos" && (i.status === "discussion" || /entretien/i.test(nextAction(i)?.label || ""));
const interviews = () => items().filter(isUpcoming).sort((a, b) => nextDate(a).localeCompare(nextDate(b)));

function interviewPrepHTML(i) {
  const done = docDate("entretien", i.id), asked = requested("entretien", i.id);
  const waiting = asked && (!done || asked > done);
  const status = waiting
    ? `<p class="prep-status is-wait">Demandée le ${esc(day(asked))} : prête ${nextRun()}.
        <button class="linkish" type="button" data-iv-cancel>Annuler la demande</button></p>`
    : done
      ? `<p class="hint"><button class="linkish" type="button" data-iv-ask>En demander une nouvelle version</button></p>`
      : `<p class="hint">${DOC_KINDS.entretien.what}</p>
         <button class="btn small" type="button" id="iv-${i.id}-ask" data-iv-ask>Demander une préparation</button>`;
  const doc = ent.docs[i.id]?.date === done ? ent.docs[i.id] : null;
  return `${status}${done ? `<div id="iv-${i.id}-check">${doc?.check || ""}</div>
    <div class="prep-doc prose ent-iv-doc" id="iv-${i.id}-doc">${doc?.html || '<p class="hint">Chargement de la préparation…</p>'}</div>` : ""}`;
}

function interviewJournalHTML(i, n, past) {
  const list = entry(i.id).journal || [];
  const date = past ? n.date : todayISO();
  return `${list.length ? `<p class="hint">Déjà noté : ${list.map((j) => esc(dayLabel(j.date))).join(", ")}. Le détail est dans la fiche.</p>` : ""}
    <p class="hint">Note-le à chaud : les questions posées rejoignent la banque, ce qui a coincé sert aux préparations suivantes.</p>
    <form class="journal-form" data-iv-journal="${i.id}">
      <label class="field"><span class="field-label">Date</span><input type="date" id="iv-${i.id}-jdate" value="${date}"></label>
      ${Object.entries(JOURNAL_LABELS).map(([k, l]) => `<label class="field"><span class="field-label">${l}</span><textarea id="iv-${i.id}-j-${k}" rows="2"></textarea></label>`).join("")}
      <button class="btn small" type="submit">Ajouter au journal</button>
    </form>`;
}

function interviewHTML(i) {
  const n = nextAction(i), today = todayISO();
  const past = !!n && n.date < today;
  const qs = bankForOffer(i.id);
  const checks = interviewChecklistHTML(i);
  const total = (checks.match(/data-check=/g) || []).length, ticked = (checks.match(/ checked>/g) || []).length;
  const done = docDate("entretien", i.id), asked = requested("entretien", i.id);
  const prepState = asked && (!done || asked > done) ? "demandée" : done ? `rédigée le ${esc(day(done))}` : "pas encore demandée";
  const fold = (k, summary, body, byDefault) => `
    <details class="side-fold ent-iv-fold" data-fold="${i.id}:${k}" ${foldOpen(`${i.id}:${k}`, byDefault) ? "open" : ""}>
      <summary>${summary}</summary>
      <div class="ent-iv-body">${body}</div>
    </details>`;
  const code = state.codes?.[i.id];
  return `<li class="ent-iv" data-iv="${i.id}">
    <div class="ent-iv-head">
      <p class="ent-iv-when ${past ? "is-late" : ""}">${n ? esc(shortDate(n.date)) : "Date à fixer"}
        <span class="ent-iv-rel">${n ? esc(relative(n.date)) : "dans « Prochaine action » de la fiche"}</span></p>
      <div class="ent-iv-id">
        <p class="ent-iv-what">${esc(n?.label || "Entretien")}</p>
        <h3 class="ent-iv-title" id="iv-${i.id}-title" tabindex="-1">${esc(orgShort(i))}</h3>
        <p class="ent-iv-sub">${esc(typo(i.title))}</p>
        <button class="linkish" type="button" id="iv-${i.id}-open" data-open="${i.id}">Ouvrir la fiche${code ? ` ${esc(code)}` : ""}</button>
      </div>
    </div>
    ${past ? `<p class="ent-iv-after">L’entretien est passé : note ce qu’on t’a demandé, puis mets à jour la prochaine action dans la fiche.</p>` : ""}
    <div class="ent-iv-qs">
      ${qs.length
        ? `<button class="btn small primary" type="button" id="iv-${i.id}-train" data-iv-train="${i.id}">S’entraîner sur ses ${plural(qs.length, "question", "questions")}</button>
           <button class="linkish" type="button" id="iv-${i.id}-bank" data-ent-offer="${i.id}">Les voir dans la banque</button>`
        : `<span class="hint">Pas encore de question pour cette offre : la préparation de la veille en ajoutera.</span>`}
    </div>
    ${fold("prep", `Préparation de la veille <span class="ent-fold-aside">${prepState}</span>`, interviewPrepHTML(i), false)}
    ${total ? fold("check", `Check-list <span class="ent-fold-aside" data-check-count>${ticked} sur ${total}</span>`, checks, !past) : ""}
    ${fold("journal", past ? "Noter l’entretien" : "Noter l’entretien après coup", interviewJournalHTML(i, n, past), past)}
  </li>`;
}

function comingHTML() {
  const list = interviews();
  if (!list.length) return `<p class="empty">Aucun entretien en vue. Quand une offre passe « En discussion », elle arrive ici avec sa date, sa préparation et ses questions.</p>`;
  return `<ol class="ent-ivs">${list.map(interviewHTML).join("")}</ol>`;
}

/** The veille's preparation, loaded when its fold opens; headings demoted under the interview's own. */
async function loadInterviewDoc(id) {
  const done = docDate("entretien", id);
  if (!done || ent.docs[id]?.date === done) return;
  try {
    const { text, controle } = await api(`/api/doc/entretien/${id}`);
    const html = markdown(text || "").replace(/<(\/?)h([1-4])\b/g, (_, s, n) => `<${s}h${Math.min(6, Number(n) + 3)}`);
    ent.docs[id] = { date: done, html: html || '<p class="hint">La préparation est vide.</p>', check: controleHTML(controle) };
  } catch (err) {
    ent.docs[id] = { date: done, html: `<p class="hint">Lecture impossible : ${esc(err.message)}.</p>`, check: "" };
  }
  const slot = document.getElementById(`iv-${id}-doc`), check = document.getElementById(`iv-${id}-check`);
  if (slot) slot.innerHTML = ent.docs[id].html;
  if (check) check.innerHTML = ent.docs[id].check;
}

/* ---------- the screen ---------- */
/** Once: « À venir » first, then the practice, then the bank with its add form at the bottom. */
function layoutEntretiens() {
  if ($("#ent-bank")) return;
  const main = $("#view-entretiens .ent-main");
  const coming = document.createElement("section");
  coming.className = "ent-block ent-coming";
  coming.id = "ent-coming";
  coming.setAttribute("aria-labelledby", "ent-coming-title");
  coming.innerHTML = `<h2 class="ent-h2" id="ent-coming-title">À venir</h2><div id="ent-coming-list"></div>`;
  const bankSection = document.createElement("section");
  bankSection.className = "ent-block ent-bank";
  bankSection.id = "ent-bank";
  bankSection.setAttribute("aria-labelledby", "ent-bank-title");
  bankSection.innerHTML = `<h2 class="ent-h2" id="ent-bank-title" tabindex="-1">Banque de questions</h2><p class="ent-count" id="ent-count"></p>`;
  bankSection.append($("#ent-list"), $("#ent-add"));
  const live = document.createElement("p");
  live.className = "visually-hidden";
  live.id = "ent-live";
  live.setAttribute("role", "status");
  main.prepend(coming);
  coming.after($("#ent-practice"));
  main.append(bankSection, live);
  $("#ent-next").hidden = true;
  const journal = $('#ent-source option[value="journal"]');
  if (journal) journal.textContent = "posées en entretien";
  $("#ent-add-text").placeholder = "Une question à laquelle tu veux te préparer…";
}

const elide = (name) => (/^[aeiouyhàâéèêëîïôûü]/i.test(name) ? `d’${name}` : `de ${name}`);

function countText(list) {
  const total = bankShown().length, merged = bank().length - total;
  const c = list.reduce((acc, q) => ((acc[q.etat || "todo"] += 1), acc), { todo: 0, revoir: 0, prete: 0 });
  const head = filtering() ? `${plural(list.length, "question affichée", "questions affichées")} sur ${total}` : plural(total, "question", "questions");
  const parts = [c.prete && plural(c.prete, "prête", "prêtes"), c.revoir && `${c.revoir} à retravailler`,
    c.todo && plural(c.todo, "pas encore travaillée", "pas encore travaillées")].filter(Boolean);
  return `${head}${parts.length ? ` : ${parts.join(", ")}` : ""}.${merged ? ` ${plural(merged, "doublon regroupé", "doublons regroupés")}.` : ""}`;
}

function renderEntretiens() {
  layoutEntretiens();
  const view = $("#view-entretiens");
  const active = view.contains(document.activeElement) ? document.activeElement : null;
  const focus = active?.id ? { id: active.id, start: active.selectionStart, end: active.selectionEnd } : null;

  $("#ent-coming-list").innerHTML = comingHTML();
  $("#ent-etat").value = ent.etat;
  $("#ent-source").value = ent.source;
  const offer = ent.offer && itemById(ent.offer);
  $("#ent-offer").hidden = !offer;
  if (offer) $("#ent-offer").innerHTML = `Les questions ${esc(elide(orgShort(offer)))}. <button class="linkish" type="button" id="ent-offer-all" data-ent-offer="">Voir toutes les questions</button>`;
  const list = bankFiltered();
  $("#ent-count").textContent = countText(list);
  $("#ent-list").innerHTML = list.length ? list.map(questionHTML).join("")
    : `<li class="empty">${filtering() ? "Aucune question ne correspond à ces filtres." : "La banque est vide."}</li>`;
  $("#ent-train").disabled = !list.length || !!ent.practice;
  view.classList.toggle("is-practicing", !!ent.practice);

  // what was typed and not yet saved wins over the last copy from the server
  for (const [id, v] of ent.dirty) { const el = document.getElementById(id); if (el && el.value !== v) el.value = v; }
  if (focus && document.activeElement !== active) {
    const el = document.getElementById(focus.id);
    if (el && !el.closest("[hidden]")) {
      el.focus({ preventScroll: true });
      if (focus.start != null && el.setSelectionRange) { try { el.setSelectionRange(focus.start, focus.end); } catch { /* not a text field */ } }
    }
  }
  document.querySelectorAll('#ent-coming-list details[data-fold$=":prep"][open]').forEach((d) => loadInterviewDoc(d.dataset.fold.split(":")[0]));
}

/** From another view (an offer's panel): its interview card. */
function openInterview(id) {
  showView("entretiens");
  const title = document.getElementById(`iv-${id}-title`);
  if (title) { title.scrollIntoView({ block: "center" }); title.focus({ preventScroll: true }); }
}

/* ---------- practice: one question, two minutes, then rate it ---------- */
function practiceQueue() {
  const order = (q) => (q.etat === "revoir" ? 0 : !q.etat ? 1 : 2);
  return bankFiltered().sort((a, b) => order(a) - order(b) || String(a.date || "").localeCompare(String(b.date || "")));
}
const currentQuestion = () => ent.practice && bankShown().find((x) => x.key === ent.practice.keys[ent.practice.n]);
const clock = (s) => `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
const pauseLabel = (p) => (p.left === 0 ? "Relancer" : p.running ? "Pause" : "Reprendre");

function announce(text) {
  const el = $("#ent-live");
  if (!el) return;
  el.textContent = "";
  setTimeout(() => { el.textContent = text; }, 60);
}

/** Start a series on the filtered bank, or on one offer's questions. */
function startPractice(offerId) {
  if (offerId) { ent.offer = offerId; ent.etat = "all"; ent.source = "all"; }
  const queue = practiceQueue();
  if (!queue.length) return;
  ent.practice = { keys: queue.map((q) => q.key), n: 0, left: PRACTICE_SECONDS, running: true, shown: false };
  renderEntretiens();
  tickPractice();
  renderPractice();
  window.scrollTo(0, 0);
  $("#ent-practice-q").focus({ preventScroll: true });
}
function stopPractice() {
  clearInterval(ent.timer);
  ent.timer = null;
  ent.practice = null;
  ent.dirty.delete("ent-practice-text");
  $("#ent-practice").hidden = true;
  $("#ent-practice").innerHTML = "";
}
function updateClock() {
  const p = ent.practice;
  const c = $("#ent-clock"), b = $("#ent-pause");
  if (c) { c.textContent = clock(p.left); c.classList.toggle("is-over", p.left === 0); }
  if (b) b.textContent = pauseLabel(p);
}
function tickPractice() {
  clearInterval(ent.timer);
  ent.timer = setInterval(() => {
    const p = ent.practice;
    if (!p || !p.running) return;
    p.left = Math.max(0, p.left - 1);
    if (p.left === 0) p.running = false;
    updateClock();
    if (PRACTICE_MARKS[p.left]) announce(PRACTICE_MARKS[p.left]);
    if (p.left === 0) {
      const q = currentQuestion();
      announce(q?.reponse ? "Temps écoulé. Ta réponse notée est affichée sous tes notes." : "Temps écoulé.");
      if (q?.reponse) revealAnswer(false);
    }
  }, 1000);
}
function togglePause() {
  const p = ent.practice;
  if (p.left === 0) { p.left = PRACTICE_SECONDS; p.running = true; announce("Minuteur relancé : deux minutes"); }
  else { p.running = !p.running; announce(p.running ? "Reprise" : "En pause"); }
  updateClock();
}

/** Your saved answer stays hidden while you answer: shown at the end of the time, or on demand. */
function revealHTML(q) {
  if (!q.reponse) return "";
  if (!ent.practice.shown) return `<button class="linkish" type="button" id="ent-p-show" data-practice="show">Voir ma réponse notée</button>`;
  return `<div class="ent-reveal" id="ent-reveal-box" tabindex="-1">
    <p class="field-label">Ta réponse notée</p>
    <p class="ent-reveal-text">${esc(q.reponse).replace(/\n/g, "<br>")}</p>
    <button class="linkish" type="button" id="ent-p-reuse" data-practice="reuse">La reprendre dans tes notes</button>
    <p class="hint">Si tu écris des notes, elles remplacent cette réponse quand tu choisis « Prête » ou « À retravailler ».</p>
  </div>`;
}
function revealAnswer(moveFocus) {
  const q = currentQuestion();
  if (!q?.reponse || ent.practice.shown) return;
  const hadFocus = document.activeElement?.id === "ent-p-show";
  ent.practice.shown = true;
  $("#ent-reveal").innerHTML = revealHTML(q);
  if (moveFocus || hadFocus) $("#ent-reveal-box").focus();
}

function renderPractice() {
  const p = ent.practice, el = $("#ent-practice");
  const q = currentQuestion();
  if (!q) return stopPractice();
  el.hidden = false;
  el.innerHTML = `
    <div class="ent-practice-head">
      <span class="field-label">Question ${p.n + 1} sur ${p.keys.length}</span>
      <span class="ent-clock ${p.left === 0 ? "is-over" : ""}" id="ent-clock" role="timer" aria-label="Temps restant">${clock(p.left)}</span>
      <button class="btn ghost small" type="button" id="ent-pause" data-practice="pause">${pauseLabel(p)}</button>
    </div>
    <h2 class="ent-practice-q" id="ent-practice-q" tabindex="-1">${esc(q.texte)}</h2>
    <p class="ent-q-meta">${sourcesHTML(q)}</p>
    ${q.aide ? `<p class="hint">À revoir : ${esc(q.aide)}</p>` : ""}
    <p class="hint">Réponds à voix haute, comme en entretien, puis note ce qu’il faudra dire ou ce qui a manqué.</p>
    <label class="field-label" for="ent-practice-text">Tes notes</label>
    <textarea class="notes" id="ent-practice-text" rows="4" placeholder="Les points à dire, l’exemple à raconter…"></textarea>
    <div class="ent-reveal-slot" id="ent-reveal">${revealHTML(q)}</div>
    <div class="row ent-practice-actions">
      <button class="btn primary small" type="button" id="ent-p-prete" data-practice="prete">Prête</button>
      <button class="btn small" type="button" id="ent-p-revoir" data-practice="revoir">À retravailler</button>
      <button class="btn ghost small" type="button" id="ent-p-next" data-practice="next">Passer</button>
      <button class="btn ghost small" type="button" id="ent-p-stop" data-practice="stop">Arrêter</button>
    </div>
    <p class="hint ent-keys">Au clavier : <kbd>Espace</kbd> pause, <kbd>→</kbd> passer, <kbd>P</kbd> prête, <kbd>R</kbd> à retravailler${q.reponse ? ", <kbd>V</kbd> voir ta réponse" : ""}, <kbd>Échap</kbd> arrêter.</p>`;
  const typed = ent.dirty.get("ent-practice-text");
  if (typed) $("#ent-practice-text").value = typed;
}

/** Notes are saved only when something was written. They replace the saved answer once it was shown
    (the box says so); written without looking at it, they go under it, so nothing is lost. */
function notesToSave(q) {
  const t = $("#ent-practice-text")?.value ?? "";
  if (!t.trim() || t === q.reponse) return null;
  return !q.reponse || ent.practice?.shown ? t : `${q.reponse}\n\n${t}`;
}
async function savePracticeNotes() {
  const q = currentQuestion(), text = q && notesToSave(q);
  if (text != null) await bankSave({ key: q.key, reponse: text });
}

async function practiceAction(act) {
  const p = ent.practice;
  if (!p) return;
  const q = currentQuestion();
  if (act === "pause") return togglePause();
  if (act === "show") return revealAnswer(true);
  if (act === "reuse") {
    const ta = $("#ent-practice-text");
    ta.value = ta.value.trim() ? `${ta.value}\n\n${q.reponse}` : q.reponse;
    ent.dirty.set(ta.id, ta.value);
    return ta.focus();
  }
  await flushSaves();
  if (act === "stop") {
    await savePracticeNotes();
    stopPractice();
    renderEntretiens();
    $("#ent-train").focus();
    return;
  }
  if (act === "prete" || act === "revoir") {
    const body = { key: q.key, etat: act, essai: true }, text = notesToSave(q);
    if (text != null) body.reponse = text;
    if (!(await bankSave(body))) return;
  } else {
    await savePracticeNotes();
  }
  ent.dirty.delete("ent-practice-text");
  Object.assign(p, { n: p.n + 1, left: PRACTICE_SECONDS, running: true, shown: false });
  if (p.n >= p.keys.length) {
    stopPractice();
    renderEntretiens();
    $("#ent-train").focus();
    toast("Fin de la série : les questions à retravailler reviendront en premier");
    return;
  }
  renderPractice();
  $("#ent-practice-q").focus();
}

async function bankSave(body) {
  try {
    const res = await api("/api/banque", body);
    state.data.banque = res.banque;
    state.data.suivi = res.suivi;
    return true;
  } catch (err) {
    toast(`Échec de l’enregistrement : ${err.message}`);
    return false;
  }
}

/** From an offer's panel: practise its questions now. */
function openBankFor(id) {
  showView("entretiens");
  startPractice(id);
}

function saverFor(key) {
  if (!ent.savers.has(key)) {
    ent.savers.set(key, debounce(async (id, v) => {
      if (!(await bankSave({ key, reponse: v }))) return;
      if (ent.dirty.get(id) === v) ent.dirty.delete(id);
      const summary = $(`#ent-list [data-key="${key}"] summary`);
      if (summary) summary.textContent = v.trim() ? "Ta réponse" : "Préparer ta réponse";
    }, 600));
  }
  return ent.savers.get(key);
}

/* ---------- events ---------- */
function practiceKeys(e) {
  if (!ent.practice || state.view !== "entretiens" || e.ctrlKey || e.metaKey || e.altKey) return;
  if (document.querySelector("dialog[open]") || document.body.classList.contains("tri-on")) return;
  const t = e.target;
  if (t.matches?.("textarea, input, select")) {
    // in the notes, keys type text; Escape leaves the field so the shortcuts work again
    if (e.key === "Escape") { e.preventDefault(); $("#ent-practice-q")?.focus(); }
    return;
  }
  if (e.key === " ") {
    if (t.matches?.("button, summary, a[href]")) return;   // Space already presses the focused control
    e.preventDefault();
    practiceAction("pause");
    return;
  }
  const act = { ArrowRight: "next", Escape: "stop", p: "prete", r: "revoir", v: "show" }[e.key.length === 1 ? e.key.toLowerCase() : e.key];
  if (!act || (act === "show" && !currentQuestion()?.reponse)) return;
  e.preventDefault();
  practiceAction(act);
}

function setupEntretiens() {
  layoutEntretiens();
  const view = $("#view-entretiens");
  $("#ent-etat").addEventListener("change", async (e) => { await flushSaves(); ent.etat = e.target.value; renderEntretiens(); });
  $("#ent-source").addEventListener("change", async (e) => { await flushSaves(); ent.source = e.target.value; renderEntretiens(); });
  $("#ent-train").addEventListener("click", () => startPractice());
  $("#ent-add").addEventListener("submit", async (e) => {
    e.preventDefault();
    const input = $("#ent-add-text"), text = input.value.trim();
    if (text.length < 3) return input.focus();
    await flushSaves();
    if (await bankSave({ ajouter: text })) { input.value = ""; ent.source = "all"; renderEntretiens(); input.focus(); toast("Question ajoutée"); }
  });
  view.addEventListener("input", (e) => {
    const t = e.target;
    if (!t.id || t.id === "ent-add-text" || !t.matches("textarea, input:not([type=checkbox])")) return;
    ent.dirty.set(t.id, t.value);
    if (t.matches("[data-ent-reponse]")) saverFor(t.closest("[data-key]").dataset.key)(t.id, t.value);
  });
  view.addEventListener("toggle", (e) => {
    const d = e.target;
    if (!d.matches?.("details[data-fold]")) return;
    ent.folds.set(d.dataset.fold, d.open);
    if (d.open && d.dataset.fold.endsWith(":prep")) loadInterviewDoc(d.dataset.fold.split(":")[0]);
  }, true);
  view.addEventListener("change", async (e) => {
    const box = e.target.closest("[data-check]"), card = e.target.closest("[data-iv]");
    if (!box || !card) return;
    if (!(await toggleCheck(card.dataset.iv, box))) return;
    const count = box.closest("details")?.querySelector("[data-check-count]");
    const all = box.closest(".prep-check")?.querySelectorAll("[data-check]") || [];
    if (count) count.textContent = `${[...all].filter((b) => b.checked).length} sur ${all.length}`;
  });
  view.addEventListener("submit", async (e) => {
    const form = e.target.closest("[data-iv-journal]");
    if (!form) return;
    e.preventDefault();
    const id = form.dataset.ivJournal, field = (k) => document.getElementById(`iv-${id}-${k}`);
    const j = { date: field("jdate").value || todayISO() };
    Object.keys(JOURNAL_LABELS).forEach((k) => { j[k] = field(`j-${k}`).value.trim(); });
    if (!Object.keys(JOURNAL_LABELS).some((k) => j[k])) return field("j-questions").focus();
    await flushSaves();
    if (!(await trySave(id, { journalAdd: j }))) return;
    ["jdate", ...Object.keys(JOURNAL_LABELS).map((k) => `j-${k}`)].forEach((k) => ent.dirty.delete(`iv-${id}-${k}`));
    try { await refresh(); } catch { /* the entry is saved; the bank catches up on the next visit */ }
    renderEntretiens();
    document.getElementById(`iv-${id}-title`)?.focus();
    toast("Ajouté au journal : les questions posées rejoignent la banque");
  });
  view.addEventListener("click", async (e) => {
    const t = e.target;
    const act = t.closest("[data-practice]");
    if (act) return practiceAction(act.dataset.practice);
    const train = t.closest("[data-iv-train]");
    if (train) { await flushSaves(); return startPractice(train.dataset.ivTrain); }
    const offer = t.closest("[data-ent-offer]");
    if (offer) {
      await flushSaves();
      ent.offer = offer.dataset.entOffer || null;
      renderEntretiens();
      if (ent.offer) { $("#ent-bank-title").scrollIntoView({ block: "start" }); $("#ent-bank-title").focus({ preventScroll: true }); }
      else $("#ent-etat").focus();
      return;
    }
    const open = t.closest("[data-open]");
    if (open) return openFromLink(open.dataset.open);
    const ask = t.closest("[data-iv-ask], [data-iv-cancel]");
    if (ask) {
      const id = ask.closest("[data-iv]").dataset.iv, asking = ask.hasAttribute("data-iv-ask");
      if (!(await trySave(id, { demandes: { entretien: asking ? nowISO() : null } }))) return;
      ent.folds.set(`${id}:prep`, true);
      renderEntretiens();
      document.getElementById(`iv-${id}-title`)?.focus({ preventScroll: true });
      if (asking) toast(`Préparation demandée : prête ${nextRun()}`);
      return;
    }
    const li = t.closest("[data-key]");
    if (!li) return;
    const key = li.dataset.key, q = bank().find((x) => x.key === key);
    const b = t.closest("[data-ent-etat]");
    if (b && q) {
      await flushSaves();
      const etat = q.etat === b.dataset.entEtat ? null : b.dataset.entEtat;
      if (await bankSave({ key, etat })) renderEntretiens();
    } else if (t.closest("[data-ent-remove]") && q) {
      await flushSaves();
      if (await bankSave({ retirer: key })) {
        renderEntretiens();
        $("#ent-add-text").focus();
        toast("Question retirée", async () => { await bankSave({ ajouter: q.texte }); renderEntretiens(); });
      }
    }
  });
  document.addEventListener("keydown", practiceKeys);
}
