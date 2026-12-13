"use strict";

/* ==========================================================================
   Filon : outils autour du tableau.
   Comparer des offres côte à côte, la vue par entreprise, les doublons, le reste à vivre,
   la palette Ctrl+K, l'ajout d'une offre à la main, l'état de la veille.
   ========================================================================== */

/* ---------- rent left (settings: rent per place) ---------- */
function restOf(item) {
  const rent = item.ville != null ? state.data.reglages?.loyers?.[item.ville] : undefined;
  return item.kind !== "offre" || rent == null || item.payMin == null ? null : { left: item.payMin - rent, rent };
}
function restHTML(item) {
  const r = restOf(item);
  if (!r) return "";
  const n = `${r.left < 0 ? "−" : ""}${Math.abs(r.left).toLocaleString("fr-FR")} €`;
  return `${n} <span class="linked-sub">montant annoncé moins ${r.rent.toLocaleString("fr-FR")} € de loyer prévu à ${esc(item.ville)}, avant transport et courses</span>`;
}

/* ---------- duplicates (server: same structure and close title, or same link) ---------- */
/** The site of a link, or "" when the veille wrote something that is not one. */
function hostOf(url) {
  try { return url ? new URL(url).hostname : ""; } catch { return ""; }
}
function duplicatesHTML(item) {
  const others = (item.doublons || []).map(itemById).filter(Boolean);
  if (!others.length) return "";
  return `<div class="dup-banner" role="note"><p><strong>Doublon possible.</strong> La même offre semble suivie ailleurs :</p>
    <ul class="list">${others.map((o) => `<li><button class="linked-btn grow" data-open="${o.id}">
      <span class="linked-name">${esc(typo(o.title))}</span><br><span class="linked-sub">${esc(orgShort(o))}, ${COLUMN_BY_ID[o.status].title}${hostOf(o.url) ? `, ${esc(hostOf(o.url))}` : ""}</span>
    </button></li>`).join("")}</ul>
    <p class="hint">Si c’est la même, garde la plus complète et clos l’autre (« Écartée par moi »).</p></div>`;
}

/* ---------- companies view ---------- */
function orgGroups() {
  const visible = items().filter((i) => matches(i) && (state.showClosed || i.status !== "clos"));
  const groups = new Map();
  visible.forEach((i) => {
    const key = i.orgKey || fr(orgShort(i));
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(i);
  });
  return [...groups.values()].map((list) => {
    list.sort((a, b) => stageIndex(a) - stageIndex(b) || compare(a, b));
    return { name: orgShort(list.find((i) => i.kind === "offre") || list[0]), list, best: Math.min(...list.map(rank)) };
  }).sort((a, b) => a.best - b.best || collator.compare(a.name, b.name));
}

function renderOrgs() {
  const groups = orgGroups();
  $("#orgs").innerHTML = groups.length ? groups.map((g) => {
    const offers = g.list.filter((i) => i.kind === "offre").length, contacts = g.list.length - offers;
    const counts = [offers && plural(offers, "offre", "offres"), contacts && plural(contacts, "contact", "contacts")].filter(Boolean).join(" et ");
    return `<section class="org">
      <header class="org-head"><h2>${esc(g.name)}</h2><span class="hint">${counts}</span></header>
      <ul class="org-list">${g.list.map((i) => {
        const n = nextAction(i);
        return `<li><button class="org-row ${state.openId === i.id ? "current" : ""}" type="button" data-open="${i.id}">
          <span class="org-title">${esc(typo(i.title))}${i.doublons?.length ? ' <span class="dup-pill">doublon ?</span>' : ""}</span>
          <span class="org-meta">${kindLabel(i)}${SEP}${COLUMN_BY_ID[i.status].title}${i.kind === "offre" ? SEP + (i.payMin == null ? "rémunération inconnue" : esc(i.pay)) : ""}${i.hasDraft ? SEP + "brouillon" : ""}${n ? SEP + `${esc(n.label)} ${relative(n.date)}` : ""}</span>
        </button></li>`;
      }).join("")}</ul>
    </section>`;
  }).join("") : `<p class="column-empty">Aucune fiche ne correspond.</p>`;
}

/* ---------- compare up to 3 offers ---------- */
const COMPARE_MAX = 3;
let compareIds = JSON.parse(localStorage.getItem("filon-compare") || "[]");
const compareHas = (id) => compareIds.includes(id);
function saveCompare() {
  compareIds = compareIds.filter(itemById);
  localStorage.setItem("filon-compare", JSON.stringify(compareIds));
  renderCompareTray();
}
function toggleCompare(id) {
  if (compareHas(id)) compareIds = compareIds.filter((x) => x !== id);
  else {
    if (compareIds.length >= COMPARE_MAX) return toast(`${COMPARE_MAX} offres au plus : retires-en une d’abord`);
    compareIds.push(id);
  }
  saveCompare();
  if (state.openId) renderPanel();
}
function renderCompareTray() {
  const tray = $("#compare-tray");
  const list = compareIds.map(itemById).filter(Boolean);
  tray.hidden = !list.length;
  if (!list.length) return;
  tray.innerHTML = `<span class="compare-names">${list.map((i) => `<span>${esc(orgShort(i))}</span>`).join("")}</span>
    <button class="btn small primary" type="button" data-compare-open ${list.length < 2 ? "disabled title=\"Ajoute une deuxième offre depuis sa fiche\"" : ""}>Comparer ${list.length}</button>
    <button class="btn small ghost" type="button" data-compare-clear>Vider</button>`;
}
function openCompare() {
  const list = compareIds.map(itemById).filter(Boolean);
  if (list.length < 2) return;
  const sk = skills();
  const tools = (i) => {
    const t = [...new Set((ficheOf(i.id)?.stack || []).map(canonSkill))];
    return t.length ? `${t.filter((x) => sk[x] === "ok").length} acquis sur ${t.length}` : "";
  };
  const FLAG = { duree: "durée", dates: "dates", niveau: "niveau", paie: "rémunération", lieu: "lieu", ethique: "éthique" };
  const rows = [
    ["Intitulé", (i) => `<button class="linkish" type="button" data-open="${i.id}">${esc(typo(i.title))}</button>`],
    ["Note", (i) => (i.score != null ? pipsHTML(i.score) : "")],
    ["Affinité", (i) => affinityFact(i)],
    ["Lieu", (i) => esc(ficheOf(i.id)?.lieu || i.place)],
    ["Rémunération", (i) => payHTML(i)],
    ["Reste après loyer", (i) => { const r = restOf(i); return r ? `${r.left.toLocaleString("fr-FR")} €` : ""; }],
    ["Durée", (i) => esc(ficheOf(i.id)?.duree || i.duration)],
    ["Début", (i) => esc(ficheOf(i.id)?.debut || "")],
    ["Niveau demandé", (i) => esc(ficheOf(i.id)?.niveau || "")],
    ["Date limite", (i) => (i.deadline ? `${esc(dayLabel(i.deadline))} (${relative(i.deadline)})` : esc(i.deadlineRaw || ""))],
    ["Points à régler", (i) => esc(i.flags.map((f) => FLAG[f] || f).join(", "))],
    ["Éthique", (i) => ethicsHTML(i.ethics)],
    ["Outils cités", tools],
    ["Étape", (i) => COLUMN_BY_ID[i.status].title],
  ];
  $("#compare-body").innerHTML = `<div class="table-wrap"><table class="compare-table">
    <thead><tr><th scope="col"><span class="visually-hidden">Critère</span></th>${list.map((i) => `<th scope="col">${esc(orgShort(i))}</th>`).join("")}</tr></thead>
    <tbody>${rows.map(([label, f]) => `<tr><th scope="row">${label}</th>${list.map((i) => `<td>${f(i) || '<span class="muted">—</span>'}</td>`).join("")}</tr>`).join("")}</tbody>
  </table></div>`;
  $("#compare-dialog").showModal();
}

/* ---------- add an offer by hand ---------- */
/** fields, origin: a capture from the browser or an offer found at a followed company (capture.js). */
function openOfferDialog(fields = null, origin = "") {
  const dlg = $("#offer-dialog");
  if (dlg.open) dlg.close();
  dlg.querySelector("form").reset();
  $("#offer-error").textContent = "";
  $("#offer-known").hidden = true;
  $("#offer-ad").open = false;
  $("#offer-ad-state").textContent = "(facultatif)";
  $("#offer-origin").value = "";
  if (fields) fillOfferForm(fields, origin);
  dlg.showModal();
  $("#offer-intitule").focus();
}
async function submitOffer(form) {
  const body = Object.fromEntries(new FormData(form).entries());
  try {
    const res = await api("/api/offre", body);
    await refresh();                  // the kept ad text and the followed companies change too
    $("#offer-dialog").close();
    if (state.view !== "board") showView("board");
    renderBoard();
    openPanel(res.id);
    toast("Offre ajoutée dans « Nouveau »");
  } catch (err) {
    $("#offer-error").textContent = err.message;
  }
}

/* ---------- veille status (journal_veille.json, written by app/journal.py) ---------- */
function veilleRuns() { return state.data.veille?.passages || []; }
/** A run that brought offers despite a few unreadable pages went fine: its remarks belong in the Veille view. */
const partialRun = (r) => r.statut === "erreur" && r.nouvelles > 0;
function veilleProblem() {
  const runs = veilleRuns();
  const last = runs[runs.length - 1];
  if (!last) return null;
  const at = (iso) => `${dayLabel(iso.slice(0, 10))} à ${iso.slice(11, 16)}`;
  if (last.statut === "en cours" && last.debut && Date.now() - new Date(last.debut) > 3 * 3600e3) {
    return `Le passage de la veille du ${at(last.debut)} s’est arrêté avant la fin. Les fiches de ce jour-là peuvent être incomplètes.`;
  }
  if (last.statut === "erreur" && !partialRun(last)) return `Le dernier passage de la veille (${at(last.fin)}) a rencontré un problème : ${last.erreurs.join(" ; ")}.`;
  const done = [...runs].reverse().find((r) => r.fin);
  if (done && daysBetween(done.fin.slice(0, 10), todayISO()) > 5) {
    return `La veille n’est pas passée depuis ${daysBetween(done.fin.slice(0, 10), todayISO())} jours (dernier passage le ${at(done.fin)}). Vérifie les tâches planifiées dans Claude Code.`;
  }
  return null;
}
function renderVeilleBanner() {
  const el = $("#veille-banner");
  const problem = veilleProblem();
  const empty = !items().length;
  el.hidden = !problem && !empty;
  if (problem) el.innerHTML = `<p>${esc(problem)}</p>`;
  else if (empty) {
    el.innerHTML = `<p><strong>Aucune offre pour l’instant.</strong> La veille (Claude Code) les ajoutera à son prochain passage :
      la marche à suivre est dans le fichier <code>veille/LISEZMOI.md</code>. Tu peux aussi en ajouter une à la main.</p>
      <button class="btn small" type="button" data-add-offer>Ajouter une offre</button>`;
  }
}
function veilleRunsHTML() {
  const runs = veilleRuns().slice(-6).reverse();
  if (!runs.length) return "";
  const label = { ok: "terminé", erreur: "problème", "en cours": "en cours ou interrompu" };
  const task = { express: "Veille rapide", complete: "Veille complète" };
  return `<h2 class="runs-title">Derniers passages</h2><ul class="runs">${runs.map((r) => {
    const when = r.fin || r.debut || "";
    const status = partialRun(r) ? `terminé, ${plural(r.erreurs.length, "remarque", "remarques")}` : label[r.statut] || r.statut;
    const what = [task[r.tache] || r.tache, status, r.nouvelles != null ? plural(r.nouvelles, "nouvelle fiche", "nouvelles fiches") : ""].filter(Boolean).join(", ");
    return `<li class="run-${r.statut === "ok" || partialRun(r) ? "ok" : "bad"}"><span class="date">${esc(when ? `${shortDate(when.slice(0, 10))} ${when.slice(11, 16)}` : "")}</span> ${esc(what)}
      ${r.erreurs?.length ? `<br><span class="hint">${esc(r.erreurs.join(" ; "))}</span>` : ""}</li>`;
  }).join("")}</ul>`;
}

/* ---------- Ctrl+K palette ---------- */
let paletteSel = 0, paletteList = [];
function paletteCommands() {
  const cmds = [
    { label: "Aller à Candidatures", run: () => showView("board") },
    { label: "Aller à Entretiens", run: () => showView("entretiens") },
    { label: "S’entraîner aux questions d’entretien", run: () => { showView("entretiens"); startPractice(); } },
    { label: "Aller à Veille", run: () => showView("digests") },
    { label: "Entreprises suivies", run: () => { showView("digests"); renderWatch(); } },
    { label: "Aller à Statistiques", run: () => showView("stats") },
    { label: "Aller à Profil", run: () => showView("profil") },
    { label: "Ajouter une offre à la main", run: openOfferDialog },
    { label: "Affichage : colonnes", run: () => { showView("board"); setLayout("kanban"); } },
    { label: "Affichage : tableau", run: () => { showView("board"); setLayout("table"); } },
    { label: "Affichage : par entreprise", run: () => { showView("board"); setLayout("orgs"); } },
    { label: "Refaire la configuration (CV, critères)", run: () => showView("setup") },
    { label: "Changer de thème", run: () => $("#theme-btn").click() },
  ];
  if (!$("#tri-open").hidden) cmds.push({ label: "Ouvrir le tri", run: () => $("#tri-open").click() });
  if (compareIds.length >= 2) cmds.push({ label: `Comparer les ${compareIds.length} offres choisies`, run: openCompare });
  return cmds.map((c) => ({ ...c, kind: "Commande" }));
}
function paletteResults(q) {
  const words = fr(q).split(/\s+/).filter(Boolean);
  const hit = (text) => words.every((w) => fr(text).includes(w));
  const cmds = paletteCommands().filter((c) => hit(c.label));
  const cards = items().filter((i) => hit([i.title, i.org, i.place, i.id].join(" ")))
    .sort((a, b) => (a.status === "clos") - (b.status === "clos") || rank(a) - rank(b))
    .slice(0, 30)
    .map((i) => ({ label: `${orgShort(i)} : ${i.title}`, kind: `${kindLabel(i)}, ${COLUMN_BY_ID[i.status].title}`, run: () => openFromLink(i.id) }));
  return words.length ? [...cmds, ...cards] : [...cmds, ...cards.slice(0, 8)];
}
function renderPalette() {
  paletteList = paletteResults($("#palette-input").value);
  paletteSel = Math.min(paletteSel, Math.max(0, paletteList.length - 1));
  $("#palette-list").innerHTML = paletteList.length ? paletteList.map((r, n) => `
    <li role="option" id="pal-${n}" aria-selected="${n === paletteSel}" data-pal="${n}"><span>${esc(typo(r.label))}</span><span class="pal-kind">${esc(r.kind)}</span></li>`).join("")
    : `<li class="pal-empty">Rien ne correspond.</li>`;
  $("#palette-input").setAttribute("aria-activedescendant", paletteList.length ? `pal-${paletteSel}` : "");
  document.getElementById(`pal-${paletteSel}`)?.scrollIntoView({ block: "nearest" });
}
function openPalette() {
  const dlg = $("#palette");
  if (dlg.open) return;
  $("#palette-input").value = "";
  paletteSel = 0;
  renderPalette();
  dlg.showModal();
  $("#palette-input").focus();
}
function runPalette(n) {
  const r = paletteList[n];
  if (!r) return;
  $("#palette").close();
  r.run();
}

/* ---------- events ---------- */
function setupOutils() {
  document.addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && !e.altKey && e.key.toLowerCase() === "k") {
      if (document.body.classList.contains("tri-on") || state.view === "setup") return;
      e.preventDefault();
      openPalette();
    }
  });
  $("#palette-input").addEventListener("input", () => { paletteSel = 0; renderPalette(); });
  $("#palette-input").addEventListener("keydown", (e) => {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      const n = paletteList.length;
      if (n) paletteSel = (paletteSel + (e.key === "ArrowDown" ? 1 : -1) + n) % n;
      renderPalette();
    } else if (e.key === "Enter") {
      e.preventDefault();
      runPalette(paletteSel);
    }
  });
  $("#palette-list").addEventListener("click", (e) => { const li = e.target.closest("[data-pal]"); if (li) runPalette(Number(li.dataset.pal)); });
  $("#palette").addEventListener("click", (e) => { if (e.target === $("#palette")) $("#palette").close(); });

  document.addEventListener("click", (e) => {
    const t = e.target.closest("[data-compare], [data-compare-open], [data-compare-clear], [data-add-offer]");
    if (!t) return;
    if (t.dataset.compare) toggleCompare(t.dataset.compare);
    else if (t.hasAttribute("data-compare-open")) openCompare();
    else if (t.hasAttribute("data-compare-clear")) { compareIds = []; saveCompare(); if (state.openId) renderPanel(); }
    else if (t.hasAttribute("data-add-offer")) openOfferDialog();
  });
  $("#compare-body").addEventListener("click", (e) => {
    const o = e.target.closest("[data-open]");
    if (o) { $("#compare-dialog").close(); openFromLink(o.dataset.open); }
  });
  $("#orgs").addEventListener("click", (e) => { const o = e.target.closest("[data-open]"); if (o) openPanel(o.dataset.open); });
  $("#offer-form").addEventListener("submit", (e) => {
    if (e.submitter?.value === "cancel") return;
    e.preventDefault();
    submitOffer(e.target);
  });
  saveCompare();
}
