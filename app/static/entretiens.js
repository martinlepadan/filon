"use strict";

/* ==========================================================================
   Filon : préparer les entretiens.
   La banque de questions (le serveur la construit, banque.py) réunit ce qu'on t'a demandé
   (journal « Après l'entretien »), les questions techniques des préparations de la veille,
   les classiques et les tiennes. Ton travail sur chacune (prête, à retravailler, ta réponse)
   est gardé dans suivi.json : la veille relit les réponses à retravailler pour la préparation suivante.
   ========================================================================== */

const ENT_SOURCE = { journal: "Posée", preparation: "Préparation", classique: "Classique", perso: "La mienne" };
const ENT_ETAT = { prete: "Prête", revoir: "À retravailler" };
const PRACTICE_SECONDS = 120;
const ent = { etat: "all", source: "all", offer: null, practice: null, timer: null };

function bank() { return state.data.banque || []; }
function bankFiltered() {
  return bank().filter((q) =>
    (ent.etat === "all" || (ent.etat === "todo" ? !q.etat : q.etat === ent.etat))
    && (ent.source === "all" || q.sources.some((s) => s.type === ent.source))
    && (!ent.offer || q.sources.some((s) => s.id === ent.offer)));
}
/** Questions of one offer in the bank: its preparation and what was asked there. */
const bankForOffer = (id) => bank().filter((q) => q.sources.some((s) => s.id === id));

function sourceChip(s) {
  const where = s.org ? ` · ${esc(s.org)}` : "";
  const when = s.type === "journal" && s.date ? ` le ${esc(shortDate(s.date))}` : "";
  return `<span class="ent-src ent-src-${s.type}">${ENT_SOURCE[s.type]}${where}${when}</span>`;
}

function etatButtons(q) {
  return `<span class="needs-toggle ent-etat" role="group" aria-label="Où tu en es">${Object.entries(ENT_ETAT).map(([k, label]) =>
    `<button type="button" data-ent-etat="${k}" aria-pressed="${q.etat === k}">${label}</button>`).join("")}</span>`;
}

function questionHTML(q) {
  return `<li class="ent-q is-${q.etat || "todo"}" data-key="${q.key}">
    <div class="ent-q-head">
      <p class="ent-q-text">${esc(q.texte)}</p>
      ${etatButtons(q)}
    </div>
    <p class="ent-q-meta">${q.sources.map(sourceChip).join(" ")}${q.essais ? ` <span class="hint">· ${plural(q.essais, "essai", "essais")}</span>` : ""}</p>
    ${q.aide ? `<p class="hint">À revoir : ${esc(q.aide)}</p>` : ""}
    <details>
      <summary>${q.reponse ? "Ta réponse" : "Préparer ta réponse"}</summary>
      <label class="visually-hidden" for="ent-r-${q.key}">Ta réponse</label>
      <textarea class="notes" id="ent-r-${q.key}" data-ent-reponse rows="4" placeholder="Les points à dire, l’exemple à raconter (situation, action, résultat)…">${esc(q.reponse)}</textarea>
      ${q.sources.some((s) => s.type === "perso") ? `<button class="linkish" type="button" data-ent-remove>Retirer cette question</button>` : ""}
    </details>
  </li>`;
}

/** Interviews to come: offers « En discussion », with their next action. */
function upcomingHTML() {
  const list = items().filter((i) => i.kind === "offre" && i.status === "discussion")
    .sort((a, b) => nextDate(a).localeCompare(nextDate(b)));
  if (!list.length) return "";
  return `<h2 class="runs-title">En discussion</h2><ul class="ent-upcoming">${list.map((i) => {
    const n = nextAction(i), mine = bankForOffer(i.id).length;
    return `<li><button class="linkish" type="button" data-open="${i.id}">${esc(orgShort(i))}</button>
      ${n ? `<span class="hint">${esc(n.label)} · ${esc(relative(n.date))}</span>` : ""}
      ${mine ? `<button class="linkish" type="button" data-ent-offer="${i.id}">${plural(mine, "question", "questions")}</button>` : ""}</li>`;
  }).join("")}</ul>`;
}

function renderEntretiens() {
  $("#ent-next").innerHTML = upcomingHTML();
  $("#ent-etat").value = ent.etat;
  $("#ent-source").value = ent.source;
  const offer = ent.offer && itemById(ent.offer);
  $("#ent-offer").hidden = !offer;
  if (offer) $("#ent-offer").innerHTML = `Questions de <strong>${esc(orgShort(offer))}</strong> <button class="linkish" type="button" data-ent-offer="">voir toutes</button>`;
  const list = bankFiltered();
  const counts = bank().reduce((c, q) => ((c[q.etat || "todo"] += 1), c), { todo: 0, revoir: 0, prete: 0 });
  $("#ent-list").innerHTML = `<li class="ent-summary hint">${plural(bank().length, "question", "questions")} · ${plural(counts.prete, "prête", "prêtes")} · ${counts.revoir} à retravailler · ${plural(counts.todo, "pas encore travaillée", "pas encore travaillées")}</li>`
    + (list.length ? list.map(questionHTML).join("") : `<li class="empty">Aucune question ne correspond.</li>`);
  $("#ent-train").disabled = !list.length;
  if (ent.practice) renderPractice();
}

/* ---------- practice: one question, two minutes, then rate it ---------- */
function practiceQueue() {
  const order = (q) => (q.etat === "revoir" ? 0 : !q.etat ? 1 : 2);
  return bankFiltered().sort((a, b) => order(a) - order(b) || String(a.date || "").localeCompare(String(b.date || "")));
}
function startPractice() {
  const queue = practiceQueue();
  if (!queue.length) return;
  ent.practice = { keys: queue.map((q) => q.key), n: 0, left: PRACTICE_SECONDS, running: true };
  tickPractice();
  renderPractice();
  $("#ent-practice").scrollIntoView({ block: "nearest" });
}
function stopPractice() {
  clearInterval(ent.timer);
  ent.timer = null;
  ent.practice = null;
  $("#ent-practice").hidden = true;
}
function tickPractice() {
  clearInterval(ent.timer);
  ent.timer = setInterval(() => {
    const p = ent.practice;
    if (!p || !p.running) return;
    p.left = Math.max(0, p.left - 1);
    const el = $("#ent-clock");
    if (el) { el.textContent = clock(p.left); el.classList.toggle("is-over", p.left === 0); }
    if (p.left === 0) p.running = false;
  }, 1000);
}
const clock = (s) => `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;

function renderPractice() {
  const p = ent.practice, el = $("#ent-practice");
  const q = p && bank().find((x) => x.key === p.keys[p.n]);
  if (!q) return stopPractice();
  el.hidden = false;
  el.innerHTML = `
    <div class="ent-practice-head">
      <span class="field-label">Question ${p.n + 1} sur ${p.keys.length}</span>
      <span class="ent-clock ${p.left === 0 ? "is-over" : ""}" id="ent-clock" aria-label="Temps restant">${clock(p.left)}</span>
      <button class="btn ghost small" type="button" data-practice="pause">${p.running ? "Pause" : "Reprendre"}</button>
    </div>
    <p class="ent-practice-q">${esc(q.texte)}</p>
    <p class="ent-q-meta">${q.sources.map(sourceChip).join(" ")}</p>
    ${q.aide ? `<p class="hint">À revoir : ${esc(q.aide)}</p>` : ""}
    <p class="hint">Réponds à voix haute, comme en entretien. Note ensuite ce qu’il faudra dire, ou ce qui a manqué.</p>
    <label class="visually-hidden" for="ent-practice-text">Tes notes</label>
    <textarea class="notes" id="ent-practice-text" rows="4" placeholder="Les points à dire, l’exemple à raconter…">${esc(q.reponse)}</textarea>
    <div class="row ent-practice-actions">
      <button class="btn primary small" type="button" data-practice="prete">Prête</button>
      <button class="btn small" type="button" data-practice="revoir">À retravailler</button>
      <button class="btn ghost small" type="button" data-practice="next">Passer</button>
      <button class="btn ghost small" type="button" data-practice="stop">Arrêter</button>
    </div>`;
}

async function practiceAction(act) {
  const p = ent.practice;
  if (!p) return;
  if (act === "pause") { p.running = !p.running; return renderPractice(); }
  if (act === "stop") { await savePracticeNotes(); stopPractice(); return renderEntretiens(); }
  const key = p.keys[p.n];
  if (act === "prete" || act === "revoir") {
    const body = { key, etat: act, essai: true };
    const text = $("#ent-practice-text")?.value;
    if (text != null) body.reponse = text;
    if (!(await bankSave(body))) return;
  } else {
    await savePracticeNotes();
  }
  p.n += 1;
  p.left = PRACTICE_SECONDS;
  p.running = true;
  if (p.n >= p.keys.length) {
    stopPractice();
    toast("Fin de la série : les questions à retravailler reviendront en premier");
  }
  renderEntretiens();
}
async function savePracticeNotes() {
  const p = ent.practice, text = $("#ent-practice-text")?.value;
  const q = p && bank().find((x) => x.key === p.keys[p.n]);
  if (q && text != null && text !== q.reponse) await bankSave({ key: q.key, reponse: text });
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

/** From an offer's panel: its questions, ready to practise. */
function openBankFor(id) {
  ent.offer = id;
  ent.etat = "all";
  ent.source = "all";
  showView("entretiens");
}

function setupEntretiens() {
  $("#ent-etat").addEventListener("change", (e) => { ent.etat = e.target.value; renderEntretiens(); });
  $("#ent-source").addEventListener("change", (e) => { ent.source = e.target.value; renderEntretiens(); });
  $("#ent-train").addEventListener("click", startPractice);
  $("#ent-add").addEventListener("submit", async (e) => {
    e.preventDefault();
    const input = $("#ent-add-text"), text = input.value.trim();
    if (text.length < 3) return input.focus();
    if (await bankSave({ ajouter: text })) { input.value = ""; ent.source = "all"; renderEntretiens(); toast("Question ajoutée"); }
  });
  const saveAnswer = new Map();
  $("#view-entretiens").addEventListener("input", (e) => {
    if (!e.target.matches("[data-ent-reponse]")) return;
    const key = e.target.closest("[data-key]").dataset.key, value = e.target.value;
    if (!saveAnswer.has(key)) {
      saveAnswer.set(key, debounce(async (v) => {
        if (await bankSave({ key, reponse: v })) {
          const q = bank().find((x) => x.key === key);
          const li = $(`#ent-list [data-key="${key}"] summary`);
          if (q && li) li.textContent = q.reponse ? "Ta réponse" : "Préparer ta réponse";
        }
      }, 600));
    }
    saveAnswer.get(key)(value);
  });
  $("#view-entretiens").addEventListener("click", async (e) => {
    const t = e.target;
    const act = t.closest("[data-practice]");
    if (act) return practiceAction(act.dataset.practice);
    const offer = t.closest("[data-ent-offer]");
    if (offer) { ent.offer = offer.dataset.entOffer || null; return renderEntretiens(); }
    const open = t.closest("[data-open]");
    if (open) { showView("board"); return openPanel(open.dataset.open); }
    const li = t.closest("[data-key]");
    if (!li) return;
    const key = li.dataset.key, q = bank().find((x) => x.key === key);
    const b = t.closest("[data-ent-etat]");
    if (b && q) {
      const etat = q.etat === b.dataset.entEtat ? null : b.dataset.entEtat;
      if (await bankSave({ key, etat })) { renderEntretiens(); $(`#ent-list [data-key="${key}"] [data-ent-etat="${b.dataset.entEtat}"]`)?.focus(); }
    } else if (t.closest("[data-ent-remove]")) {
      if (await bankSave({ retirer: key })) {
        renderEntretiens();
        toast("Question retirée", async () => { await bankSave({ ajouter: q.texte }); renderEntretiens(); });
      }
    }
  });
}
