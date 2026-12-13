"use strict";

/* ==========================================================================
   Filon : la fiche complète d'une offre et l'état de son annonce.
   Partagé par les cartes, le panneau, la pile de tri et les kits.
   Le serveur a déjà normalisé fiches.json : listes en listes, « non indiqué » en null.
   ========================================================================== */

function ficheOf(id) { return state.data.fiches?.[id] || null; }

/** The veille's ethics mark, said in words: ✅ nothing to report, ⚠ to check, ⛔ a problem. */
const ETHICS_WORD = { "✅": ["Rien à signaler", ""], "⚠": ["À vérifier", "is-check"], "⛔": ["Problème", "is-no"] };
function ethicsHTML(e) {
  if (!e) return "";
  const [word, cls] = ETHICS_WORD[e.mark] || ["À vérifier", "is-check"];
  return `<span class="eth-word ${cls}">${word}</span>${e.text ? ` (${esc(e.text.replace(/\.$/, ""))})` : ""}`;
}

const listHTML = (arr, cls = "tri-list") => (arr?.length ? `<ul class="${cls}">${arr.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>` : "");

/** Missions, profil, outils, équipe, candidature: everything below the key facts. */
function ficheSections(item, { inCard } = {}) {
  const f = ficheOf(item.id);
  if (!f) return "";
  const h = inCard ? "h4" : "h3";
  const sec = (title, body, cls = "") => (body ? `<section class="fiche-sec ${cls}"><${h}>${title}</${h}>${body}</section>` : "");
  const more = [["Équipe", f.equipe], ["Candidature", f.candidature], ["Avantages", f.avantages]]
    .filter(([, v]) => v).map(([k, v]) => `<div><dt>${k}</dt><dd>${esc(v)}</dd></div>`).join("");
  return `
    ${sec("Points bloquants", listHTML(f.bloquants), "fiche-warn")}
    <div class="fiche-cols">
      ${sec("Missions", listHTML(f.missions))}
      ${sec("Profil demandé", listHTML(f.profil))}
    </div>
    ${f.stack.length ? `<ul class="fiche-stack" aria-label="Outils cités">${f.stack.map((t) => `<li>${esc(t)}</li>`).join("")}</ul>` : ""}
    ${more ? `<dl class="fiche-more">${more}</dl>` : ""}`;
}

/** The key facts, fiche first, CSV as a fallback. */
function ficheFacts(item) {
  const f = ficheOf(item.id) || {};
  return [
    ["Lieu", f.lieu || item.place],
    ["Début", f.debut],
    ["Durée", f.duree || item.duration],
    ["Rémunération", f.remuneration || item.pay],
    ["Niveau demandé", f.niveau],
    ["Date limite", item.deadline ? dayLabel(item.deadline) : item.deadlineRaw],
    ["Langue", f.langue],
  ].filter(([, v]) => v);
}

/* ---------- is the offer still online (en_ligne.json, written by verifier.py) ---------- */
function onlineOf(item) { return item.kind === "offre" ? state.data.online?.offres?.[item.id] || null : null; }
const isGone = (item) => item.status !== "clos" && onlineOf(item)?.etat === "retiree";

function onlineHTML(item) {
  return isGone(item) ? `${SEP}<span class="gone-pill" title="${esc(onlineOf(item).detail || "")}">annonce retirée</span>` : "";
}
function onlineBannerHTML(item, { withClose = false } = {}) {
  if (!isGone(item)) return "";
  const o = onlineOf(item);
  const when = o.verifie_le || state.data.online?.verifie_le;
  return `<div class="gone-banner" role="note">
      <p><strong>Annonce retirée.</strong> ${when ? `Vérifié le ${esc(dayLabel(when.slice(0, 10)))} : ` : ""}${esc(o.detail || "")}.</p>
      ${withClose ? `<button class="btn small" type="button" data-close-gone="${item.id}">Clore la fiche</button>` : ""}
    </div>`;
}
