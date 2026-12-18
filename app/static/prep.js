"use strict";

/* ==========================================================================
   Filon : préparer une candidature, préparer un entretien, voir ce que demandent les offres,
   vérifier que les annonces sont en ligne.
   Les documents détaillés (kits/, entretiens/) sont écrits par la veille, sur demande :
   l'app enregistre la demande dans suivi.json, la veille la traite à son prochain passage.
   Rien n'est jamais envoyé : l'étudiant relit et décide.
   ========================================================================== */

/** « au prochain passage de la veille (lun. et jeu. 9 h) », with the times given at setup. */
const nextRun = () => {
  const h = state.data.reglages?.veille_horaires;
  return `au prochain passage de la veille${h ? ` (${h})` : ""}`;
};
const DOC_KINDS = {
  kit: {
    title: "Kit de candidature",
    ask: "Demander un kit détaillé",
    what: "Pourquoi toi en trois phrases, le projet à présenter et comment, les lignes du CV à adapter, la réponse aux points bloquants.",
    shown: (i) => ["nouveau", "a_faire", "envoye"].includes(i.status),
  },
  entretien: {
    title: "Préparation d’entretien",
    ask: "Demander une préparation",
    what: "Questions techniques probables d’après les missions, ce qu’il faut savoir de l’équipe, ton projet le plus proche raconté en deux minutes, les questions à poser.",
    shown: (i) => ["envoye", "relance", "discussion"].includes(i.status),
  },
};
/** Moving a card here asks the veille for the matching document. */
const AUTO_REQUEST = { a_faire: "kit", discussion: "entretien" };

/** Requests and documents are dated to the second, so a new request the day a kit was written still counts. */
const docDate = (kind, id) => state.data.docs?.[kind]?.[id] || null;
const nowISO = () => { const d = new Date(); return `${todayISO()}T${d.toTimeString().slice(0, 8)}`; };
const day = (iso) => dayLabel(iso.slice(0, 10));
const requested = (kind, id) => entry(id).demandes?.[kind] || null;
const skills = () => state.data.suivi.skills || {};
const SKILL_LABEL = { ok: "acquis", travail: "à travailler" };

/** Copy a draft; where the clipboard is refused, select it for Ctrl+C. */
async function copyDraft(ta) {
  if (!ta) return;
  try { await navigator.clipboard.writeText(ta.value); toast("Message copié"); } catch { ta.select(); toast("Texte sélectionné : Ctrl+C pour copier"); }
}
const copyBlockHTML = (id, text, rows) => `
  <textarea class="draft" id="${id}" rows="${rows}">${esc(text)}</textarea>
  <div class="row add-row"><button class="btn small" type="button" data-copy="${id}">${icons.copy} Copier</button>
  <span class="hint">Rien n’est envoyé : copie-le dans ton mail ou sur le site de l’offre.</span></div>`;

/* ---------- panel sections ---------- */
function prepSectionsHTML(item) {
  if (item.kind !== "offre") return "";
  return Object.entries(DOC_KINDS)
    .filter(([k, d]) => d.shown(item) || docDate(k, item.id) || requested(k, item.id))
    .map(([k, d]) => `
      <section class="panel-section prep">
        <h3>${d.title}</h3>
        ${prepStatusHTML(k, item)}
        <div id="prep-check-${k}"></div>
        <div class="prep-doc prose" id="prep-doc-${k}" hidden></div>
        ${k === "kit" ? kitChecklistHTML(item) : interviewChecklistHTML(item)}
        ${k === "entretien" ? interviewLinksHTML(item) : ""}
      </section>`).join("");
}

/** The interview tab holds the date, the preparation, the questions and the journal together. */
function interviewLinksHTML(item) {
  const n = bankForOffer(item.id).length;
  const train = n ? `<button class="btn small" type="button" data-bank-for="${item.id}">S’entraîner sur ses ${plural(n, "question", "questions")}</button>` : "";
  const goto = isUpcoming(item) ? `<button class="linkish" type="button" data-iv-goto="${item.id}">Tout préparer dans Entretiens</button>` : "";
  return train || goto ? `<div class="row prep-links">${train}${goto}</div>` : "";
}

function prepStatusHTML(kind, item) {
  const d = DOC_KINDS[kind], done = docDate(kind, item.id), asked = requested(kind, item.id);
  if (asked && (!done || asked > done)) {
    return `<p class="prep-status is-wait">Demandé le ${esc(day(asked))} : prêt ${nextRun()}.
      <button class="linkish" type="button" data-prep-cancel="${kind}">Annuler la demande</button></p>`;
  }
  if (done) {
    return `<p class="prep-status">Rédigé par la veille le ${esc(day(done))}.
      <button class="linkish" type="button" data-prep-ask="${kind}">En demander une nouvelle version</button></p>`;
  }
  return `<p class="prep-status">${d.what}</p>
    <button class="btn small primary" type="button" data-prep-ask="${kind}">${d.ask}</button>`;
}

/** Skill chips for the tools an offer cites: acquired, to work on, or not yet sorted (stats view). */
function stackChipsHTML(f) {
  const tools = [...new Set((f?.stack || []).map(canonSkill))];
  if (!tools.length) return "";
  const sk = skills();
  const order = (t) => ({ ok: 0, travail: 1 }[sk[t]] ?? 2);
  return `<ul class="skill-chips">${tools.sort((a, b) => order(a) - order(b)).map((t) => `
    <li class="skill-${sk[t] || "unset"}" title="${sk[t] ? SKILL_LABEL[sk[t]] : "pas encore classé (Profil)"}">${esc(t)}</li>`).join("")}</ul>`;
}
/** Same names as the stats view: the server sends them in besoins.stack, keyed by the raw entries. */
function canonSkill(raw) {
  return state.data.besoins?.alias?.[raw] || raw.replace(/\s*\(.*?\)/g, "").trim();
}

/** Where the convention's ticks go: their own list. Ticks saved before it existed sit in « entretien »
    as « conv-… » keys: still read, and unticking one removes it there too. */
const CONVENTION_KIND = "convention";
const legacyConv = (c) => (c?.entretien || []).filter((k) => k.startsWith("conv-"));

function checklistHTML(kind, item, rows) {
  const c = entry(item.id).coches;
  const done = new Set([...(c?.[kind] || []), ...(kind === "convention" ? legacyConv(c) : [])]);
  return `<ul class="prep-check">${rows.filter((r) => r.body).map((r) => `
    <li><label><input type="checkbox" data-check="${kind}:${r.key}" ${done.has(r.key) ? "checked" : ""}>
      <span><strong>${r.label}</strong> ${r.body}</span></label></li>`).join("")}</ul>`;
}
/** Tick or untick one line of a checklist (panel or interview tab). */
function toggleCheck(id, box) {
  const [kind, key] = box.dataset.check.split(":");
  const coches = { ...(entry(id).coches || {}) };
  const set = new Set(coches[kind] || []);
  if (box.checked) set.add(key); else set.delete(key);
  coches[kind] = [...set];
  if (kind === "convention" && !box.checked && legacyConv(coches).includes(key)) coches.entretien = coches.entretien.filter((k) => k !== key);
  return trySave(id, { coches });
}

function kitChecklistHTML(item) {
  const f = ficheOf(item.id) || {};
  const limit = item.deadline ? `${dayLabel(item.deadline)} (${relative(item.deadline)})` : item.deadlineRaw;
  return checklistHTML("kit", item, [
    { key: "pieces", label: "Pièces et démarche :", body: esc(f.candidature || "à vérifier sur l’annonce") },
    { key: "limite", label: "Date limite :", body: esc(limit || "") },
    { key: "langue", label: "Langue :", body: esc(f.langue || "") },
    { key: "projet", label: "Projet à mettre en avant :", body: esc(item.project || "") },
    { key: "bloquants", label: "À aborder franchement :", body: f.bloquants?.length ? esc(f.bloquants.join(" ; ")) : "" },
    { key: "outils", label: "Outils cités, à reprendre dans le CV :", body: stackChipsHTML(f) },
    { key: "questions", label: "À demander avant de candidater :", body: neededQuestions(item).filter((k) => !questions(item.id)[k]).map((k) => (k === "duree" ? "la durée" : "la rémunération")).join(" et ") },
    { key: "brouillon", label: "Brouillon :", body: item.hasDraft ? "prêt, à relire ci-dessous" : "pas encore écrit" },
  ]);
}

function interviewChecklistHTML(item) {
  const f = ficheOf(item.id) || {};
  return checklistHTML("entretien", item, [
    { key: "missions", label: "Relire les missions :", body: f.missions?.length ? esc(f.missions.join(" ; ")) : "" },
    { key: "outils", label: "Réviser :", body: stackChipsHTML(f) },
    { key: "projet", label: "Raconter en deux minutes :", body: esc(item.project || "") },
    { key: "questions", label: "Questions à poser :", body: `le sujet précis et l’encadrement, l’équipe au quotidien${state.data.periode ? `, la possibilité de faire ${esc(state.data.periode)}` : ""}, une suite possible (thèse, poste).` },
    { key: "lecons", label: "Ce qui a coincé aux entretiens précédents :", body: lessonsHTML(item) },
  ]);
}

/* ---------- questions to ask the recruiter before applying: duration, pay ---------- */
const QUESTION_STATES = { posee: "Question posée", oui: "Accepté", non: "Refusé", repondue: "Réponse reçue" };
const questions = (id) => entry(id).questions || {};
const OPEN_STEPS = ["nouveau", "a_faire", "envoye", "relance", "discussion"];

/** Which questions this offer needs: a duration longer than wanted (or an early start), no pay stated. */
function neededQuestions(item) {
  if (item.kind !== "offre") return [];
  const q = questions(item.id), out = [];
  const period = state.data.reglages?.periode || {};
  if ((period.duree_mois && (item.flags.includes("duree") || item.flags.includes("dates"))) || q.duree) out.push("duree");
  if (item.payMin == null || q.paie) out.push("paie");
  return out;
}

function questionMessage(item, kinds) {
  const asks = [];
  if (kinds.includes("duree")) asks.push(`serait-il envisageable de faire ce stage sur ${state.data.periode} ?`);
  if (kinds.includes("paie")) asks.push("quelle est la rémunération (gratification) prévue ?");
  if (!asks.length) return "";
  const intro = `Bonjour,\n\nL’offre « ${item.title} » m’intéresse beaucoup. Avant de candidater, `;
  return asks.length === 1
    ? `${intro}j’aurais une question : ${asks[0]}\n\nMerci d’avance pour votre réponse,\n`
    : `${intro}j’aurais deux questions :\n- ${asks[0]}\n- ${asks[1]}\n\nMerci d’avance pour vos réponses,\n`;
}

function questionRowHTML(item, kind) {
  const q = questions(item.id)[kind];
  const title = kind === "duree" ? "Durée et dates" : "Rémunération";
  let body;
  if (kind === "duree") {
    const f = ficheOf(item.id) || {};
    const asked = [f.duree || item.duration, f.debut ? `début ${f.debut}` : ""].filter(Boolean).join(", ").replace(/\.+$/, "");
    body = `L’offre : ${esc(asked || "durée non précisée")}. Toi : ${esc(state.data.periode || "—")}. `
      + (item.negociable ? "L’annonce laisse une marge (durée variable ou à discuter)." : "Rien dans l’annonce ne l’ouvre, mais la question coûte peu.");
  } else {
    body = item.payOffer ? `L’annonce : ${esc(item.payOffer)}.` : "L’annonce ne donne pas de montant.";
  }
  let status = "";
  if (!q) {
    status = `<button class="btn small" type="button" data-q="${kind}" data-q-etat="posee">J’ai posé la question</button>`;
  } else if (q.etat === "posee") {
    status = `<span class="q-state">${QUESTION_STATES.posee} le ${esc(dayLabel(q.date))}.</span> `
      + (kind === "duree"
        ? `<button class="btn small" type="button" data-q="duree" data-q-etat="oui">Accepté</button>
           <button class="btn small" type="button" data-q="duree" data-q-etat="non">Refusé</button>`
        : `<form class="q-pay" data-q-pay><label class="visually-hidden" for="q-montant">Montant mensuel</label>
             <input id="q-montant" type="number" min="0" max="20000" step="10" placeholder="€ par mois" inputmode="numeric">
             <button class="btn small" type="submit">Enregistrer</button></form>`);
  } else {
    const what = kind === "paie" && q.montant != null ? `${q.montant.toLocaleString("fr-FR")} € par mois` : QUESTION_STATES[q.etat];
    status = `<span class="q-state is-${q.etat}">${esc(what)}, le ${esc(dayLabel(q.date))}.</span>`;
  }
  return `<li class="q-row"><div><strong>${title}.</strong> ${body}</div>
    <div class="q-actions">${status}${q ? `<button class="linkish" type="button" data-q="${kind}" data-q-etat="">Effacer</button>` : ""}</div></li>`;
}

/** What to write to the recruiter: the follow-up when one is due, the questions before applying. */
function questionsSectionHTML(item) {
  return relanceSectionHTML(item) + recruiterQuestionsHTML(item);
}

function recruiterQuestionsHTML(item) {
  const kinds = neededQuestions(item);
  if (!kinds.length || !OPEN_STEPS.includes(item.status) && !Object.keys(questions(item.id)).length) return "";
  const pending = kinds.filter((k) => !questions(item.id)[k]);
  return `
    <section class="panel-section questions">
      <h3>À demander au recruteur</h3>
      <ul class="q-list">${kinds.map((k) => questionRowHTML(item, k)).join("")}</ul>
      ${pending.length ? `<details class="q-message"><summary>Message prêt à copier</summary>
        ${copyBlockHTML("q-text", questionMessage(item, pending), 7)}</details>` : ""}
    </section>`;
}

/* ---------- a follow-up ready to copy, when an application waits for one ---------- */
const SENT_ENTRY = /^(Candidature envoyée|Premier message envoyé)$/;
function relanceMessage(item) {
  const sent = (entry(item.id).history || []).filter((h) => SENT_ENTRY.test(h.text)).map((h) => h.date).sort().pop();
  const project = item.project ? `, d’autant que mon expérience (${item.project.replace(/\.+$/, "")}) rejoint vos missions` : "";
  return `Bonjour,\n\nJe me permets de revenir vers vous au sujet de ma candidature à l’offre « ${item.title} »${sent ? `, envoyée le ${dayLabel(sent)}` : ""}. `
    + `Elle m’intéresse toujours beaucoup${project}.\n\n`
    + "Pourriez-vous me dire où en est le recrutement ? Je reste disponible pour un échange quand cela vous convient.\n\nBien cordialement,\n";
}
function relanceSectionHTML(item) {
  const n = entry(item.id).nextAction;
  if (item.kind !== "offre" || item.status !== "envoye" || !/^relancer\b/i.test(n?.label || "")) return "";
  const due = n.date <= todayISO();
  return `
    <section class="panel-section relance">
      <h3>Relance</h3>
      <p class="hint">${due ? "C’est le moment de relancer." : `Relance prévue ${esc(relative(n.date))}.`} Une fois le message parti, passe la fiche en « Relancé ».</p>
      <details class="q-message" ${due ? "open" : ""}><summary>Message de relance prêt à copier</summary>
        ${copyBlockHTML("relance-text", relanceMessage(item), 9)}</details>
    </section>`;
}

/* ---------- after « Clos : acceptée »: what is left before the first day ---------- */
function conventionSectionHTML(item) {
  if (item.kind !== "offre" || item.status !== "clos" || entry(item.id).closeReason !== "acceptée") return "";
  const r = state.data.reglages || {};
  const paid = questions(item.id).paie?.montant;
  const pay = paid != null ? `${paid.toLocaleString("fr-FR")} € par mois` : item.payMin != null ? item.pay : "";
  const others = items().filter((o) => o.id !== item.id && o.kind === "offre" && ["envoye", "relance", "discussion"].includes(o.status));
  const stage = !r.recherche || r.recherche === "stage";
  const rows = [
    { key: "conv-dates", label: "Dates :", body: `celles de la convention sont celles convenues${state.data.periode ? `, dans ta période (${esc(state.data.periode)})` : ""}.` },
    { key: "conv-paie", label: "Gratification :", body: `le montant est écrit${pay ? ` (annoncé : ${esc(pay)})` : ""}.` },
    { key: "conv-tuteur", label: "Tuteur en entreprise :", body: "son nom et son contact sont indiqués." },
    { key: "conv-ecole", label: "Référent à l’école :", body: `il est désigné${r.formation?.ecole ? ` (${esc(r.formation.ecole)})` : ""}.` },
    { key: "conv-envoi", label: "Circuit :", body: "la convention est demandée à l’école, remplie et transmise à l’entreprise." },
    { key: "conv-signee", label: "Signatures :", body: "toi, l’entreprise et l’école ont signé, avant le premier jour." },
    { key: "conv-autres", label: "Autres candidatures :", body: others.length ? `${plural(others.length, "est encore ouverte", "sont encore ouvertes")} : préviens-les, puis clos-les.` : "" },
  ];
  const message = "Bonjour,\n\nMerci pour l’attention portée à ma candidature. J’ai accepté une autre proposition et je retire donc ma candidature à l’offre « [intitulé] ».\n\nBien cordialement,\n";
  return `
    <section class="panel-section convention">
      <h3>${stage ? "Convention de stage" : "Avant le premier jour"}</h3>
      <p class="hint">Proposition acceptée. Ce qui reste à régler, souvent la dernière source de retard :</p>
      ${checklistHTML(CONVENTION_KIND, item, rows)}
      ${others.length ? `<details class="q-message"><summary>Message pour retirer tes autres candidatures</summary>
        ${copyBlockHTML("conv-text", message, 6)}</details>` : ""}
    </section>`;
}

/* ---------- after a refusal: ask what was missing (the answer goes in the journal) ---------- */
const REFUS_FRESH_DAYS = 30;   // later than that, a request for feedback rarely gets one: folded
function refusMessage(item) {
  const met = (entry(item.id).journal || []).length > 0 || (entry(item.id).history || []).some((h) => /^Réponse reçue$/.test(h.text));
  return `Bonjour,\n\nMerci pour votre réponse${met ? " et pour le temps consacré à nos échanges" : ""} concernant l’offre « ${item.title} ». `
    + "Je la comprends, même si je regrette de ne pas rejoindre votre équipe.\n\n"
    + "Si vous en avez la possibilité, pourriez-vous me dire en quelques mots ce qui a manqué à ma candidature ? "
    + "Votre retour m’aidera pour les prochaines.\n\nBien cordialement,\n";
}
function refusSectionHTML(item) {
  if (item.kind !== "offre" || item.status !== "clos" || entry(item.id).closeReason !== "refus") return "";
  const closed = (entry(item.id).history || []).filter((h) => /^Clos : refus/.test(h.text)).map((h) => h.date).sort().pop();
  const fresh = !closed || daysBetween(closed, todayISO()) <= REFUS_FRESH_DAYS;
  return `
    <section class="panel-section refus">
      <h3>Demander un retour</h3>
      <p class="hint">${fresh ? "Un refus est l’occasion de savoir ce qui a manqué : beaucoup de recruteurs répondent en deux lignes."
        : `Le refus date d’il y a ${daysBetween(closed, todayISO())} jours : une demande de retour a peu de chances d’aboutir, mais rien ne l’empêche.`}
        Note la réponse dans « Après l’entretien », rubrique « Ce qui a coincé » : les prochaines préparations s’en servent, et les statistiques comptent les retours.</p>
      <details class="q-message" ${fresh ? "open" : ""}><summary>Message prêt à copier</summary>
        ${copyBlockHTML("refus-text", refusMessage(item), 8)}</details>
    </section>`;
}

/* ---------- after an interview: what was asked, what went wrong (read by the next preparations) ---------- */
const JOURNAL_LABELS = { questions: "Questions posées", coince: "Ce qui a coincé", ressenti: "Ressenti" };

function journalSectionHTML(item) {
  return conventionSectionHTML(item) + refusSectionHTML(item) + interviewJournalSectionHTML(item);
}
function interviewJournalSectionHTML(item) {
  const list = entry(item.id).journal || [];
  if (item.kind !== "offre" || (!list.length && !["discussion", "clos"].includes(item.status))) return "";
  const entries = list.map((j, i) => `
    <li class="journal-entry"><div class="grow"><span class="date">${esc(dayLabel(j.date))}</span>
      ${Object.entries(JOURNAL_LABELS).filter(([k]) => j[k]).map(([k, l]) => `<p><strong>${l} :</strong> ${esc(j[k])}</p>`).join("")}</div>
      <button class="btn ghost small remove" data-journal-remove="${i}" aria-label="Supprimer cette entrée" title="Supprimer">${icons.close}</button></li>`).join("");
  return `
    <details class="panel-section" ${list.length ? "open" : ""}>
      <summary>Après l’entretien <span class="count">${list.length || ""}</span></summary>
      <p class="hint">Note-le à chaud : les prochaines préparations d’entretien s’en servent.</p>
      ${entries ? `<ul class="list">${entries}</ul>` : ""}
      <form class="journal-form" id="journal-form">
        <label class="field"><span class="field-label">Date</span><input type="date" id="journal-date" value="${todayISO()}"></label>
        ${Object.entries(JOURNAL_LABELS).map(([k, l]) => `<label class="field"><span class="field-label">${l}</span><textarea id="journal-${k}" rows="2"></textarea></label>`).join("")}
        <button class="btn small" type="submit">Ajouter au journal</button>
      </form>
    </details>`;
}

/** « Ce qui a coincé » in the journals of the other offers, newest first. */
function lessonsHTML(item) {
  const all = items().filter((o) => o.id !== item.id).flatMap((o) => (entry(o.id).journal || []).filter((j) => j.coince).map((j) => ({ o, j })));
  if (!all.length) return "";
  all.sort((a, b) => b.j.date.localeCompare(a.j.date));
  return `<ul class="tri-list">${all.slice(0, 4).map(({ o, j }) => `<li>${esc(j.coince)} <span class="muted">(${esc(orgShort(o))})</span></li>`).join("")}</ul>`;
}

/** What Filon found to reread in a document the veille wrote (controle.py), or "". */
function controleHTML(c) {
  if (!c || !(c.outils?.length || c.chiffres?.length || c.a_completer?.length)) return "";
  const li = [];
  if (c.outils?.length) li.push(`<li><strong>${c.outils.length > 1 ? "Outils absents" : "Outil absent"} de ton CV et de ton profil :</strong> ${esc(c.outils.join(", "))}. Vérifie que le texte ne te ${c.outils.length > 1 ? "les" : "l’"}attribue pas.</li>`);
  if (c.chiffres?.length) li.push(`<li><strong>${c.chiffres.length > 1 ? "Chiffres introuvables" : "Chiffre introuvable"}</strong> dans ton CV, ton profil, l’annonce ou ton journal : ${esc(c.chiffres.join(", "))}. Garde-${c.chiffres.length > 1 ? "les" : "le"} seulement s’${c.chiffres.length > 1 ? "ils sont exacts" : "il est exact"}.</li>`);
  if (c.a_completer?.length) li.push(`<li><strong>À compléter :</strong> ${c.a_completer.map((x) => `[${esc(x)}]`).join(", ")}.</li>`);
  return `<div class="check-note" role="note"><p>À relire avant de t’en servir</p><ul>${li.join("")}</ul></div>`;
}

/** Load the documents the veille wrote into the open panel. */
async function loadPrepDocs(item) {
  for (const kind of Object.keys(DOC_KINDS)) {
    const slot = $(`#prep-doc-${kind}`);
    if (!slot || !docDate(kind, item.id)) continue;
    try {
      const { text, controle } = await api(`/api/doc/${kind}/${item.id}`);
      if (state.openId !== item.id || !text) continue;
      slot.innerHTML = markdown(text);
      slot.hidden = false;
      $(`#prep-check-${kind}`).innerHTML = controleHTML(controle);
    } catch { /* the checklist below still helps */ }
  }
}

/** Patch for moveTo: moving to « À faire » or « En discussion » asks the veille for the matching document. */
function autoRequest(item, status) {
  const kind = AUTO_REQUEST[status];
  if (item.kind !== "offre" || !kind || docDate(kind, item.id) || requested(kind, item.id)) return null;
  return { kind, demandes: { [kind]: nowISO() }, note: `, ${DOC_KINDS[kind].title.toLowerCase()} demandé à la veille` };
}

/* ---------- stats: what the offers ask for ---------- */
const offersOf = (n, total) => `<span class="visually-hidden"> ${n > 1 ? "offres" : "offre"}${total ? ` sur ${total}` : ""}</span>`;
/** One row per tool the offers cite (Statistiques), or one row per tool with where you stand on it (Profil). */
function needsRowHTML(s, b, toggles) {
  const sk = skills();
  const who = esc(s.offers.map((id) => orgShort(itemById(id) || { org: id })).join(", "));
  if (toggles) {
    return `
    <li class="needs-row needs-row-skill">
      <span class="needs-name" title="${who}">${esc(s.name)}</span>
      <span class="hint needs-cited">${plural(s.n, "offre", "offres")}</span>
      <span class="needs-toggle" role="group" aria-label="${esc(s.name)} : où tu en es">
        ${Object.entries(SKILL_LABEL).map(([etat, label]) => `<button type="button" data-skill="${esc(s.name)}" data-etat="${etat}" aria-pressed="${sk[s.name] === etat}">${label}</button>`).join("")}
      </span>
    </li>`;
  }
  return `
    <li class="needs-row">
      <span class="needs-name" title="${who}">${esc(s.name)}<span class="visually-hidden"> :</span></span>
      <span class="bar-track" aria-hidden="true"><span class="bar-fill" style="width:${Math.round((s.n / b.n) * 100)}%"></span></span>
      <span class="needs-n">${s.n}${offersOf(s.n, b.n)}</span>
    </li>`;
}

const PROFIL_SYNTAX = "Mise en forme : <code>## Titre</code>, <code>**gras**</code>, <code>- élément de liste</code>. L’aperçu à côté montre ce que lit la veille ; <kbd>Ctrl</kbd>+<kbd>S</kbd> enregistre.";
/** Profil: where you stand on the tools the offers ask for. The kits read it. */
function renderProfilNeeds() {
  const field = $("#profil-text")?.closest(".field");
  if (field && !$("#profil-syntax")) field.insertAdjacentHTML("beforeend", `<p class="hint profil-syntax" id="profil-syntax">${PROFIL_SYNTAX}</p>`);
  const el = $("#profil-needs");
  const b = state.data.besoins;
  const main = (b?.stack || []).filter((s) => s.n >= 2);
  const head = `<h2>Les outils que demandent les offres</h2>`;
  if (!main.length) {
    el.innerHTML = `<section class="needs">${head}
      <p class="hint">Ils apparaîtront ici dès que deux offres citeront le même outil : tu pourras dire lesquels tu maîtrises.</p></section>`;
    return;
  }
  el.innerHTML = `
    <section class="needs">
      ${head}
      <p class="hint">Dis où tu en es sur chacun : les kits de candidature mettent en avant ce que tu maîtrises et ne promettent pas le reste. Leur fréquence est dans <button class="linkish" type="button" data-goto="stats">Statistiques</button>.</p>
      <ul class="needs-list profil-needs-list">${main.map((s) => needsRowHTML(s, b, true)).join("")}</ul>
    </section>`;
}

/** A small bar chart read as a list: « 4 mois : 6 offres ». */
function condBarsHTML(rows) {
  rows = rows.filter((r) => r.value);
  const max = Math.max(1, ...rows.map((r) => r.value));
  return `<ul class="cond-list">${rows.map((r) => `
    <li class="bar-row">
      <span class="bar-label" title="${esc(r.label)}">${esc(r.label)}<span class="visually-hidden"> :</span></span>
      <span class="bar-track" aria-hidden="true"><span class="bar-fill" style="width:${(r.value / max) * 100}%"></span></span>
      <span class="bar-value">${r.value}${offersOf(r.value)}</span>
    </li>`).join("")}</ul>`;
}

/** The tools most asked for; the long tail is one click away. */
const TOP_TOOLS = 10;
function besoinsHTML() {
  const b = state.data.besoins;
  if (!b?.n) return "";
  const sk = skills();
  const main = b.stack.filter((s) => s.n >= 2);
  const top = main.slice(0, TOP_TOOLS), rest = main.slice(TOP_TOOLS);
  const once = b.stack.filter((s) => s.n < 2).map((s) => s.name);
  const more = rest.length + once.length;
  const cond = (title, counts) => (Object.values(counts).some(Boolean) ? `<section class="chart"><h3>${title}</h3>${condBarsHTML(Object.entries(counts).map(([label, value]) => ({ label, value })))}</section>` : "");
  const fourMonths = b.duree[b.dureeOk] || 0, endOfStudies = b.niveau[b.niveauFin] || 0;
  const todo = main.filter((s) => sk[s.name] === "travail").map((s) => s.name);
  return `
    <section class="needs">
      <h2>Ce que demandent les offres</h2>
      <p class="hint">D’après les ${b.n} fiches lues par la veille : ${fourMonths} entrent dans « ${esc(b.dureeOk.toLowerCase())} », ${endOfStudies} demandent un niveau de fin d’études.
        Tu peux dire où tu en es sur chaque outil dans <button class="linkish" type="button" data-goto="profil">ton profil</button>.</p>
      ${todo.length ? `<p class="needs-todo"><strong>À travailler :</strong> ${esc(todo.join(", "))}.</p>` : ""}
      <div class="needs-cols">
        <div>
          <h3>Outils et compétences cités</h3>
          ${main.length ? `<ul class="needs-list plain">${top.map((s) => needsRowHTML(s, b, false)).join("")}</ul>` : `<p class="hint">Aucun outil n’est cité par deux offres ou plus.</p>`}
          ${more ? `<details class="side-fold needs-more">
            <summary>${plural(more, "autre outil", "autres outils")}</summary>
            ${rest.length ? `<ul class="needs-list plain">${rest.map((s) => needsRowHTML(s, b, false)).join("")}</ul>` : ""}
            ${once.length ? `<p class="hint">Cités une seule fois : ${esc(once.join(", "))}.</p>` : ""}
          </details>` : ""}
        </div>
        <div class="needs-cond">
          ${cond("Durée", b.duree)}
          ${cond("Niveau demandé", b.niveau)}
          ${cond("Début", b.debut)}
        </div>
      </div>
    </section>`;
}

/* ---------- veille view: are the offers still online ---------- */
function renderOnlineStatus() {
  const el = $("#online-status");
  const on = state.data.online || {};
  const gone = items().filter(isGone);
  const open = items().some((i) => i.kind === "offre" && i.status !== "clos");
  if (!open && !gone.length) {
    el.innerHTML = `<p class="hint">Aucune annonce à vérifier pour l’instant : Filon regarde si elles sont toujours en ligne dès que tu suis des offres.</p>`;
    return;
  }
  const when = on.verifie_le ? `Annonces vérifiées le ${dayLabel(on.verifie_le.slice(0, 10))} à ${on.verifie_le.slice(11, 16)}` : "Annonces jamais vérifiées";
  const verify = `<button class="btn small" type="button" id="verify-now">Vérifier maintenant</button>`;
  el.innerHTML = gone.length
    ? `<details class="side-fold">
        <summary><strong class="gone-text">${plural(gone.length, "annonce retirée", "annonces retirées")}</strong></summary>
        <p class="hint">${when}. À clore dans Candidatures :</p>
        <ul class="gone-list">${gone.map((i) => `<li><button class="linkish" type="button" data-open="${i.id}">${esc(orgShort(i))} : ${esc(i.title)}</button></li>`).join("")}</ul>
        ${verify}
      </details>`
    : `<p class="hint">${when}.</p>${verify}`;
}

async function verifyNow(btn) {
  btn.disabled = true;
  btn.textContent = "Vérification en cours…";
  try {
    const { online } = await api("/api/verifier", {});
    state.data.online = online;
    const n = items().filter(isGone).length;
    toast(n ? `${plural(n, "annonce retirée", "annonces retirées")}` : "Toutes les annonces vérifiables sont en ligne");
    renderBoard();
  } catch (err) {
    toast(`Vérification impossible : ${err.message}`);
  }
  renderOnlineStatus();
  $("#verify-now")?.focus();
}

/** Record a question asked or answered; the board is refreshed since an answer changes pay and flags. */
async function setQuestion(id, kind, value) {
  const prev = questions(id)[kind] ?? null;
  if (!(await trySave(id, { questions: { [kind]: value } }))) return;
  await refreshItems();
  rerender(id);
  if (value?.etat === "posee") {
    const n = itemById(id);
    if (n && ["nouveau", "a_faire"].includes(n.status) && !entry(id).nextAction) {
      await trySave(id, { nextAction: { date: addDays(todayISO(), 7), label: "Relancer la question" } });
      rerender(id);
    }
  }
  toast(value ? "Réponse enregistrée" : "Effacé", async () => { await saveItem(id, { questions: { [kind]: prev } }); await refreshItems(); rerender(id); });
}

/* ---------- events ---------- */
function setupPrep() {
  $("#panel-inner").addEventListener("click", async (e) => {
    const id = state.openId;
    const ask = e.target.closest("[data-prep-ask]"), cancel = e.target.closest("[data-prep-cancel]");
    const gone = e.target.closest("[data-close-gone]");
    if (gone) return moveTo(gone.dataset.closeGone, "clos", { reason: "annonce retirée" });
    const bankFor = e.target.closest("[data-bank-for]");
    if (bankFor) return openBankFor(bankFor.dataset.bankFor);
    const goto = e.target.closest("[data-iv-goto]");
    if (goto) return openInterview(goto.dataset.ivGoto);
    const qb = e.target.closest("[data-q]");
    if (qb && id) return setQuestion(id, qb.dataset.q, qb.dataset.qEtat ? { etat: qb.dataset.qEtat, date: todayISO() } : null);
    const copy = e.target.closest("[data-copy]");
    if (copy) return copyDraft(document.getElementById(copy.dataset.copy));
    const jr = e.target.closest("[data-journal-remove]");
    if (jr && id) {
      const idx = Number(jr.dataset.journalRemove), removed = entry(id).journal[idx];
      if (!(await trySave(id, { journalRemove: idx }))) return;
      renderPanel();
      toast("Entrée supprimée", async () => { await saveItem(id, { journalAdd: removed }); renderPanel(); });
      return;
    }
    if (!id || !(ask || cancel)) return;
    const kind = (ask || cancel).dataset.prepAsk || cancel.dataset.prepCancel;
    if (await trySave(id, { demandes: { [kind]: ask ? nowISO() : null } })) {
      renderPanel();
      if (ask) toast(`${DOC_KINDS[kind].title} demandé : prêt ${nextRun()}`);
    }
  });
  $("#panel-inner").addEventListener("submit", async (e) => {
    const id = state.openId;
    if (!id) return;
    if (e.target.matches("[data-q-pay]")) {
      e.preventDefault();
      const v = $("#q-montant").value;
      if (v === "" || Number(v) < 0) return $("#q-montant").focus();
      setQuestion(id, "paie", { etat: "repondue", date: todayISO(), montant: Math.round(Number(v)) });
    } else if (e.target.id === "journal-form") {
      e.preventDefault();
      const j = { date: $("#journal-date").value || todayISO() };
      Object.keys(JOURNAL_LABELS).forEach((k) => { j[k] = $(`#journal-${k}`).value.trim(); });
      if (!Object.keys(JOURNAL_LABELS).some((k) => j[k])) return $("#journal-questions").focus();
      if (await trySave(id, { journalAdd: j })) { renderPanel(); toast("Ajouté au journal d’entretien"); }
    }
  });
  $("#panel-inner").addEventListener("change", (e) => {
    const box = e.target.closest("[data-check]");
    if (box && state.openId) toggleCheck(state.openId, box);
  });
  $("#stats").addEventListener("click", (e) => {
    if (e.target.closest("[data-goto]")) return showView(e.target.closest("[data-goto]").dataset.goto);
    const open = e.target.closest("a[data-open]");          // « Ta semaine »: a card of the coming days
    if (open) { e.preventDefault(); openFromLink(open.dataset.open); }
  });
  $("#profil-needs").addEventListener("click", async (e) => {
    const go = e.target.closest("[data-goto]");
    if (go) return showView(go.dataset.goto);
    const b = e.target.closest("[data-skill]");
    if (!b) return;
    const etat = b.getAttribute("aria-pressed") === "true" ? null : b.dataset.etat;
    try {
      const res = await api("/api/skill", { name: b.dataset.skill, etat });
      state.data.suivi.skills = res.skills;
      renderProfilNeeds();
      $(`#profil-needs [data-skill="${CSS.escape(b.dataset.skill)}"][data-etat="${b.dataset.etat}"]`)?.focus();
    } catch (err) {
      toast(`Échec de l’enregistrement : ${err.message}`);
    }
  });
  $("#view-digests").addEventListener("click", (e) => {
    if (e.target.closest("#verify-now")) return verifyNow(e.target.closest("#verify-now"));
    const o = e.target.closest("[data-open]");
    if (o) { showView("board"); openPanel(o.dataset.open); }
  });
  renderOnlineStatus();
}
