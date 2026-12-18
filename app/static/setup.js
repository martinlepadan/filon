"use strict";

/* ==========================================================================
   Filon : la configuration du premier lancement (et « Refaire la configuration »).
   Le CV, ce qui est cherché, où, ce qui intéresse. Les réponses vont dans reglages.json :
   l'app s'en sert pour lire les offres (durée, dates, niveau, rémunération), la veille pour chercher.
   ========================================================================== */

const SETUP_STEPS = [
  { id: "cv", title: "Ton CV" },
  { id: "cherche", title: "Ce que tu cherches" },
  { id: "lieux", title: "Où" },
  { id: "envies", title: "Ce qui t’intéresse" },
  { id: "fin", title: "Vérifier et terminer" },
];
const STEP_INDEX = Object.fromEntries(SETUP_STEPS.map((s, n) => [s.id, n]));
const STRUCTURE_IDEAS = ["Startups et scale-ups", "Grands groupes", "Labos de recherche privés", "Labos académiques", "Cabinets de conseil", "Secteur public, associations"];
const EXCLUSION_IDEAS = ["Armement", "Surveillance de masse", "Publicité ciblée", "Énergies fossiles", "Jeux d’argent", "Désinformation"];

const setup = { step: 0, draft: null, cv: null, skills: new Set(), firstTime: true };

const lines = (v) => String(v || "").split(/\n|,|;/).map((x) => x.trim()).filter(Boolean);

function setupDraft() {
  const r = JSON.parse(JSON.stringify(state.data.reglages || {}));
  r.formation ||= {}; r.periode ||= {}; r.loyers ||= {};
  ["lieux", "domaines", "structures", "exclusions"].forEach((k) => { r[k] ||= []; });
  if (!r.configure_le) { r.teletravail = r.teletravail ?? true; r.recherche ||= "stage"; }
  return r;
}

function monthsBetween(a, b) {
  if (!/^\d{4}-\d{2}$/.test(a || "") || !/^\d{4}-\d{2}$/.test(b || "")) return null;
  const [y1, m1] = a.split("-").map(Number), [y2, m2] = b.split("-").map(Number);
  const n = (y2 - y1) * 12 + m2 - m1 + 1;
  return n > 0 ? n : null;
}

/* ---------- steps ---------- */
function stepCvHTML() {
  const c = setup.cv || {};
  const found = c.competences || [];
  return `
    <p class="lead">La veille lit ton CV pour noter les offres et préparer tes candidatures. Il reste sur ton ordinateur, dans le dossier de données de Filon.</p>
    <label class="drop" id="cv-drop">
      <input type="file" id="cv-file" accept=".pdf,.docx,.odt,.txt,.md">
      <span><strong>${c.fichier ? "Remplacer le CV" : "Choisir ton CV"}</strong> ou le déposer ici (PDF, DOCX, ODT, TXT ou MD)</span>
      ${c.fichier ? `<span class="hint">Actuel : ${esc(c.fichier)}</span>` : ""}
    </label>
    <p class="hint" id="cv-msg" aria-live="polite">${c.fichier && !c.texte_present && !c.pdftotext ? "Le texte du PDF n’a pas pu être lu (installe <code>poppler-utils</code>) : colle-le ci-dessous." : ""}</p>
    <label class="field"><span class="field-label">Texte lu par la veille</span>
      <textarea id="cv-text" rows="10" placeholder="Le texte de ton CV apparaît ici une fois le fichier choisi. Tu peux aussi le coller directement.">${esc(c.texte || "")}</textarea>
    </label>
    ${found.length ? `<fieldset class="chips-field"><legend class="field-label">Outils repérés dans ton CV : coche ceux que tu maîtrises</legend>
      <div class="chips">${found.map((s) => `<label class="chip"><input type="checkbox" data-skill-found="${esc(s)}" ${setup.skills.has(s) ? "checked" : ""}> ${esc(s)}</label>`).join("")}</div>
      <p class="hint">Ils seront marqués « acquis » dans ton profil : les kits de candidature les mettent en avant.</p></fieldset>` : ""}`;
}

function stepChercheHTML() {
  const r = setup.draft, f = r.formation, p = r.periode;
  const n = monthsBetween(p.debut, p.fin);
  return `
    <fieldset class="seg-field"><legend class="field-label">Tu cherches</legend>
      <div class="segmented" role="radiogroup">${Object.entries({ stage: "Un stage", alternance: "Une alternance", emploi: "Un premier emploi" }).map(([k, l]) => `
        <label><input type="radio" name="recherche" value="${k}" ${r.recherche === k ? "checked" : ""}> ${l}</label>`).join("")}</div>
    </fieldset>
    <div class="grid-2">
      <label class="field"><span class="field-label">École ou formation</span><input type="text" id="s-ecole" value="${esc(f.ecole || "")}" placeholder="École d’ingénieurs, master…"></label>
      <label class="field"><span class="field-label">Année ou niveau</span><input type="text" id="s-niveau" value="${esc(f.niveau || "")}" placeholder="2e année, M1, césure…"></label>
    </div>
    <label class="check"><input type="checkbox" id="s-fin" ${f.fin_etudes ? "checked" : ""}> <span>C’est ma dernière année : les stages de fin d’études me conviennent</span></label>
    <div class="grid-3">
      <label class="field"><span class="field-label">Début souhaité</span><input type="month" id="s-debut" value="${esc(p.debut || "")}"></label>
      <label class="field"><span class="field-label">Fin souhaitée</span><input type="month" id="s-fin-mois" value="${esc(p.fin || "")}"></label>
      <label class="field"><span class="field-label">Durée (mois)</span><input type="number" id="s-duree" min="1" max="36" value="${esc(p.duree_mois ?? n ?? "")}" placeholder="${n ?? ""}"></label>
    </div>
    <label class="field"><span class="field-label">Souplesse sur les dates</span><input type="text" id="s-souplesse" value="${esc(p.souplesse || "")}" placeholder="Un début en avril est possible, pas de fin après septembre…"></label>
    <label class="field narrow"><span class="field-label">Rémunération minimale (€ par mois)</span><input type="number" id="s-pay" min="0" step="50" value="${esc(r.remuneration_min ?? "")}" placeholder="Laisse vide si aucune"></label>
    <p class="hint">Les offres plus longues ou qui commencent plus tôt sont gardées, avec le point à régler signalé : Filon t’aide à poser la question au recruteur. Celles qui paient moins que ton minimum passent en réserve.</p>`;
}

function stepLieuxHTML() {
  const r = setup.draft;
  return `
    <label class="field"><span class="field-label">Villes ou régions (une par ligne)</span>
      <textarea id="s-lieux" rows="4" placeholder="Par exemple : Lyon">${esc(r.lieux.join("\n"))}</textarea></label>
    <label class="check"><input type="checkbox" id="s-tele" ${r.teletravail ? "checked" : ""}> <span>Télétravail complet accepté, où que soit la structure</span></label>
    <label class="check"><input type="checkbox" id="s-etranger" ${r.etranger ? "checked" : ""}> <span>L’étranger est possible</span></label>
    <div id="rent-fields">${rentFieldsHTML(r.lieux)}</div>`;
}
function rentFieldsHTML(places) {
  if (!places.length) return "";
  return `<fieldset class="rent"><legend class="field-label">Loyer prévu (facultatif)</legend>
    <p class="hint">Pour afficher ce qu’il te reste chaque mois sur chaque offre.</p>
    <div class="grid-3">${places.map((pl) => `<label class="field"><span>${esc(pl)}</span>
      <input type="number" min="0" step="10" data-rent="${esc(pl)}" value="${esc(setup.draft.loyers[pl] ?? "")}" placeholder="€ par mois"></label>`).join("")}</div></fieldset>`;
}

function ideasHTML(key, ideas) {
  const chosen = setup.draft[key];
  const extra = chosen.filter((x) => !ideas.includes(x));
  return `<div class="chips">${ideas.map((x) => `<label class="chip"><input type="checkbox" data-idea="${key}" value="${esc(x)}" ${chosen.includes(x) ? "checked" : ""}> ${esc(x)}</label>`).join("")}</div>
    <input type="text" id="s-${key}-extra" value="${esc(extra.join(", "))}" placeholder="Autres, séparés par des virgules">`;
}

function stepEnviesHTML() {
  const r = setup.draft;
  return `
    <label class="field"><span class="field-label">Domaines et sujets (un par ligne, du plus au moins voulu)</span>
      <textarea id="s-domaines" rows="5" placeholder="Par exemple : traitement automatique des langues">${esc(r.domaines.join("\n"))}</textarea>
      <span class="hint">C’est ce que la veille cherche : sans domaine, elle n’a rien à chercher.</span></label>
    <fieldset class="chips-field"><legend class="field-label">Types de structure</legend>${ideasHTML("structures", STRUCTURE_IDEAS)}</fieldset>
    <fieldset class="chips-field"><legend class="field-label">À éviter (secteurs, pratiques)</legend>${ideasHTML("exclusions", EXCLUSION_IDEAS)}
      <p class="hint">Chaque offre reçoit une note éthique (rien à signaler, à vérifier ou problème) : elle signale, elle n’écarte rien.</p></fieldset>
    <label class="field"><span class="field-label">Langues</span><input type="text" id="s-langues" value="${esc(r.langues || "")}" placeholder="français, anglais C1"></label>
    <div class="grid-2">
      <label class="field"><span class="field-label">Points forts à mettre en avant</span><textarea id="s-forts" rows="3">${esc(r.points_forts || "")}</textarea></label>
      <label class="field"><span class="field-label">Points faibles à aborder franchement</span><textarea id="s-faibles" rows="3" placeholder="Un trou dans le CV, des notes moyennes…">${esc(r.points_faibles || "")}</textarea></label>
    </div>`;
}

function stepFinHTML() {
  const r = setup.draft, p = r.periode;
  const n = p.duree_mois || monthsBetween(p.debut, p.fin);
  const month = (ym) => (ym ? new Intl.DateTimeFormat("fr-FR", { month: "long", year: "numeric" }).format(new Date(`${ym}-15T12:00:00`)) : "");
  const period = [n ? `${n} mois` : "", p.debut ? `à partir de ${month(p.debut)}` : "", p.fin ? `jusqu’à ${month(p.fin)}` : ""].filter(Boolean).join(", ");
  const places = [r.lieux.join(", "), r.teletravail ? "télétravail accepté" : "", r.etranger ? "étranger possible" : ""].filter(Boolean).join(", ");
  // the essentials are always listed, « à remplir » when empty: the veille searches with them
  const row = (label, value, step, missing) => {
    if (!value && !missing) return "";
    const edit = `<button class="linkish recap-edit" type="button" data-step="${STEP_INDEX[step]}" aria-label="Modifier : ${label}">Modifier</button>`;
    return `<dt>${label}</dt><dd>${value ? esc(value) : `<span class="recap-missing">À remplir : ${missing}</span>`} ${edit}</dd>`;
  };
  return `
    <dl class="facts recap">
      ${row("CV", setup.cv?.texte_present || $("#cv-text")?.value ? "fourni" : "pas encore (tu pourras l’ajouter plus tard)", "cv")}
      ${row("Recherche", { stage: "Stage", alternance: "Alternance", emploi: "Premier emploi" }[r.recherche], "cherche")}
      ${row("Période", period, "cherche", "la veille ne sait pas quand tu es disponible")}
      ${row("Formation", [r.formation.niveau, r.formation.ecole].filter(Boolean).join(", "), "cherche")}
      ${row("Lieux", places, "lieux", "la veille ne sait pas où chercher")}
      ${row("Rémunération minimale", r.remuneration_min ? `${r.remuneration_min.toLocaleString("fr-FR")} € par mois` : "", "cherche")}
      ${row("Domaines", r.domaines.join(" ; "), "envies", "la veille n’a rien à chercher")}
      ${row("À éviter", r.exclusions.join(", "), "envies")}
    </dl>
    <label class="check"><input type="checkbox" id="s-regen" ${setup.firstTime ? "checked" : ""}>
      <span>${setup.firstTime ? "Écrire mon profil de recherche à partir de ces réponses" : "Réécrire mon profil de recherche à partir de ces réponses (tes ajouts et ceux de la veille sont gardés, et l’ancien profil est sauvegardé)"}</span></label>
    <details class="advanced"><summary>Réglages avancés</summary>
      <label class="field"><span class="field-label">Horaires de ta veille, affichés dans l’app</span><input type="text" id="s-horaires" value="${esc(r.veille_horaires || "")}" placeholder="lun. et jeu. 9 h"></label>
      <label class="field"><span class="field-label">Dossier de documents à joindre (facultatif)</span><input type="text" id="s-pieces" value="${esc(r.dossier_pieces || "")}" placeholder="/home/toi/Documents/candidatures">
        <span class="hint">Seuls les fichiers de ses sous-dossiers sont proposés, jamais ceux posés directement dedans.</span></label>
    </details>
    <div class="next-steps">
      <h3>Ensuite</h3>
      <p>Les offres arrivent par la <strong>veille</strong> : des tâches planifiées de Claude Code qui cherchent pour toi, remplissent les fiches et préparent les brouillons, sans jamais rien envoyer. La marche à suivre est dans le fichier <code>veille/LISEZMOI.md</code> du dossier de Filon. Sans veille, tu peux ajouter des offres à la main.</p>
    </div>`;
}

/* ---------- reading the form back ---------- */
function readStep() {
  const r = setup.draft, v = (sel) => $(sel)?.value ?? "";
  switch (SETUP_STEPS[setup.step].id) {
    case "cv":
      document.querySelectorAll("[data-skill-found]").forEach((b) => (b.checked ? setup.skills.add(b.dataset.skillFound) : setup.skills.delete(b.dataset.skillFound)));
      break;
    case "cherche":
      r.recherche = document.querySelector('input[name="recherche"]:checked')?.value || "stage";
      r.formation = { ecole: v("#s-ecole").trim(), niveau: v("#s-niveau").trim(), fin_etudes: $("#s-fin").checked };
      r.periode = { debut: v("#s-debut"), fin: v("#s-fin-mois"), duree_mois: v("#s-duree") === "" ? null : Number(v("#s-duree")), souplesse: v("#s-souplesse").trim() };
      r.remuneration_min = v("#s-pay") === "" ? null : Number(v("#s-pay"));
      break;
    case "lieux":
      r.lieux = lines(v("#s-lieux"));
      r.teletravail = $("#s-tele").checked;
      r.etranger = $("#s-etranger").checked;
      document.querySelectorAll("[data-rent]").forEach((i) => { if (i.value === "") delete r.loyers[i.dataset.rent]; else r.loyers[i.dataset.rent] = Number(i.value); });
      Object.keys(r.loyers).forEach((k) => { if (!r.lieux.includes(k)) delete r.loyers[k]; });
      break;
    case "envies":
      r.domaines = v("#s-domaines").split("\n").map((x) => x.trim()).filter(Boolean);
      ["structures", "exclusions"].forEach((k) => {
        r[k] = [...document.querySelectorAll(`[data-idea="${k}"]:checked`)].map((b) => b.value).concat(lines(v(`#s-${k}-extra`)));
      });
      r.langues = v("#s-langues").trim();
      r.points_forts = v("#s-forts").trim();
      r.points_faibles = v("#s-faibles").trim();
      break;
    case "fin":
      r.veille_horaires = v("#s-horaires").trim();
      r.dossier_pieces = v("#s-pieces").trim();
      break;
  }
}

/** Errors that would block the server, said before leaving the step. */
function stepError() {
  const p = setup.draft.periode;
  if (SETUP_STEPS[setup.step].id === "cherche") {
    if (p.debut && p.fin && p.fin < p.debut) return "La fin est avant le début.";
    if (p.duree_mois != null && !(p.duree_mois >= 1 && p.duree_mois <= 36)) return "La durée doit aller de 1 à 36 mois.";
  }
  return "";
}

/* ---------- the first launch keeps you in the setup ---------- */
const firstLaunch = () => state.view === "setup" && setup.firstTime && !state.data.reglages?.configure_le;
/** The tabs say they are off until the first setup is done (the click is caught in setupSetup). */
function lockTabs() {
  const lock = firstLaunch();
  document.querySelectorAll(".masthead .tabs button").forEach((t) => {
    if (lock) { t.setAttribute("aria-disabled", "true"); t.title = "Termine d’abord la configuration"; }
    else if (t.getAttribute("aria-disabled") === "true") { t.removeAttribute("aria-disabled"); t.removeAttribute("title"); }
  });
}

/* ---------- rendering ---------- */
function renderSetup() {
  if (!setup.draft) {
    setup.draft = setupDraft();
    setup.firstTime = !state.data.reglages?.configure_le;
    setup.step = 0;
    loadCv();
  }
  lockTabs();
  const step = SETUP_STEPS[setup.step];
  const body = { cv: stepCvHTML, cherche: stepChercheHTML, lieux: stepLieuxHTML, envies: stepEnviesHTML, fin: stepFinHTML }[step.id]();
  const last = setup.step === SETUP_STEPS.length - 1;
  $("#view-setup").innerHTML = `
    <div class="setup">
      <header class="setup-head">
        <h1 class="section-title">${setup.firstTime ? "Bienvenue dans Filon" : "Configuration"}</h1>
        <p class="hint">${setup.firstTime ? "Quelques questions pour orienter la recherche. Tout se modifie plus tard, depuis Profil." : "Tes réponses actuelles sont préremplies."}</p>
        <ol class="steps">${SETUP_STEPS.map((s, n) => `<li aria-current="${n === setup.step ? "step" : "false"}" class="${n < setup.step ? "done" : ""}"><button type="button" data-step="${n}">${n + 1}. ${s.title}</button></li>`).join("")}</ol>
      </header>
      <form class="setup-form" id="setup-form" novalidate>
        <h2 tabindex="-1">${step.title}</h2>
        ${body}
        <p class="form-error" id="setup-error" role="alert"></p>
        <div class="setup-actions">
          ${setup.step ? '<button class="btn" type="button" data-step-prev>Retour</button>' : (setup.firstTime ? "" : '<button class="btn ghost" type="button" data-setup-cancel>Annuler</button>')}
          <span class="grow"></span>
          ${setup.step === 0 && !setup.cv?.texte_present ? '<button class="btn ghost" type="button" data-step-next>Passer pour l’instant</button>' : ""}
          <button class="btn primary" type="submit">${last ? "Terminer" : "Suivant"}</button>
        </div>
      </form>
    </div>`;
  $("#setup-form h2").focus({ preventScroll: true });
}

async function loadCv() {
  try { setup.cv = await api("/api/cv"); } catch { setup.cv = null; }
  if (state.view === "setup" && SETUP_STEPS[setup.step].id === "cv") renderSetup();
}

async function uploadCv(file) {
  const msg = $("#cv-msg");
  msg.textContent = "Lecture du CV…";
  try {
    let res;
    try {
      res = await fetch("/api/cv", { method: "POST", headers: { "Content-Type": file.type || "application/octet-stream", "X-Filename": encodeURIComponent(file.name) }, body: file });
    } catch { throw new Error("serveur injoignable"); }
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.error || `erreur ${res.status}`);
    setup.cv = data;
    renderSetup();
    $("#cv-msg").innerHTML = data.texte_present ? `CV enregistré : ${plural(data.competences.length, "outil repéré", "outils repérés")}. Relis le texte, corrige-le si besoin.`
      : "CV enregistré, mais son texte n’a pas pu être lu" + (data.pdftotext ? "." : " (installe <code>poppler-utils</code>).") + " Colle-le ci-dessous.";
  } catch (err) {
    msg.textContent = `Échec : ${err.message}`;
  }
}

async function saveCvText() {
  const ta = $("#cv-text");
  if (!ta || ta.value === (setup.cv?.texte || "")) return true;
  try {
    const res = await api("/api/cv-texte", { texte: ta.value });
    setup.cv = { ...setup.cv, ...res, texte: ta.value };
    return true;
  } catch (err) {
    $("#setup-error").textContent = `Le texte du CV n’a pas été enregistré : ${err.message}`;
    return false;
  }
}

async function goStep(n) {
  if (SETUP_STEPS[setup.step].id === "cv" && !(await saveCvText())) return;
  readStep();
  const error = n > setup.step ? stepError() : "";
  if (error) { $("#setup-error").textContent = error; return; }
  setup.step = Math.max(0, Math.min(SETUP_STEPS.length - 1, n));
  renderSetup();
  window.scrollTo(0, 0);
}

async function finishSetup() {
  readStep();
  const btn = $("#setup-form [type=submit]");
  btn.disabled = true;
  try {
    const res = await api("/api/reglages", { reglages: setup.draft, competences: [...setup.skills], regenerer_profil: $("#s-regen").checked });
    const first = setup.firstTime;
    setup.draft = null;
    await refresh();
    lockTabs();
    showView("board");
    toast(first ? "C’est prêt. La veille cherchera à partir de ces réponses." : res.profilEcrit ? "Réglages et profil enregistrés" : "Réglages enregistrés");
  } catch (err) {
    $("#setup-error").textContent = `Échec : ${err.message}`;
    btn.disabled = false;
  }
}

function setupSetup() {
  const view = $("#view-setup");
  view.addEventListener("submit", (e) => {
    e.preventDefault();
    if (setup.step === SETUP_STEPS.length - 1) finishSetup(); else goStep(setup.step + 1);
  });
  view.addEventListener("click", (e) => {
    const t = e.target.closest("button");
    if (!t) return;
    if (t.dataset.step) goStep(Number(t.dataset.step));
    else if (t.hasAttribute("data-step-prev")) goStep(setup.step - 1);
    else if (t.hasAttribute("data-step-next")) goStep(setup.step + 1);
    else if (t.hasAttribute("data-setup-cancel")) { setup.draft = null; showView("profil"); }
  });
  // first launch: the tabs would leave the setup half done, its answers lost at the next reload
  document.addEventListener("click", (e) => {
    const tab = e.target.closest?.(".masthead .tabs button");
    if (!tab || !firstLaunch()) return;
    e.preventDefault();
    e.stopImmediatePropagation();
    toast("Termine d’abord la configuration : tout se modifie ensuite depuis Profil");
    $("#setup-form h2")?.focus();
  }, true);
  view.addEventListener("change", (e) => {
    if (e.target.id === "cv-file" && e.target.files[0]) uploadCv(e.target.files[0]);
  });
  view.addEventListener("input", (e) => {
    if (e.target.id === "s-lieux") {
      readStep();
      $("#rent-fields").innerHTML = rentFieldsHTML(setup.draft.lieux);
    } else if (e.target.id === "s-debut" || e.target.id === "s-fin-mois") {
      const n = monthsBetween($("#s-debut").value, $("#s-fin-mois").value);
      $("#s-duree").placeholder = n ?? "";
      if (n && !$("#s-duree").dataset.touched) $("#s-duree").value = n;
    } else if (e.target.id === "s-duree") {
      e.target.dataset.touched = "1";
    }
  });
  view.addEventListener("dragover", (e) => { if (e.target.closest("#cv-drop")) { e.preventDefault(); $("#cv-drop").classList.add("over"); } });
  view.addEventListener("dragleave", (e) => { if (e.target.closest("#cv-drop")) $("#cv-drop").classList.remove("over"); });
  view.addEventListener("drop", (e) => {
    if (!e.target.closest("#cv-drop")) return;
    e.preventDefault();
    $("#cv-drop").classList.remove("over");
    if (e.dataTransfer.files[0]) uploadCv(e.dataTransfer.files[0]);
  });
  $("#profil-setup").addEventListener("click", () => showView("setup"));
  lockTabs();
}
