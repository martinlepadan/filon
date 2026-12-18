"use strict";

/* ==========================================================================
   Filon : faire entrer des offres sans attendre la veille.
   - Le favori « + Filon » : sur une page d'annonce, il ouvre Filon avec le formulaire d'ajout
     déjà rempli (données structurées JobPosting de la page) et le texte de l'annonce.
     Les données passent dans l'adresse (#capture=…), jamais par le réseau : rien n'est ajouté
     sans que tu cliques sur « Ajouter ». Si la fenêtre de Filon est ouverte, ajout.html lui passe
     l'annonce (par le serveur local) et l'onglet se ferme ; sinon Filon s'ouvre dans le navigateur.
   - Le texte de l'annonce, gardé dans annonces/<id>.txt : lisible même si l'annonce disparaît,
     et la veille s'en sert pour écrire la fiche des offres ajoutées dans l'app.
   - Les entreprises suivies : leurs offres lues par les API publiques des sites carrière
     (entreprises.py), sans IA.
   ========================================================================== */

/* ---------- the bookmarklet ---------- */
function bookmarkletCode() {
  // Kept short: it only collects, Filon parses. 30 000 characters of text are plenty for an ad.
  const js = `(()=>{const m=(s)=>(document.querySelector(s)||{}).content||"";`
    + `const d={u:location.href,t:document.title,s:String(getSelection()).slice(0,30000),`
    + `x:(document.querySelector("main,article,[role=main]")||document.body).innerText.slice(0,30000),`
    + `j:[...document.querySelectorAll('script[type="application/ld+json"]')].map((e)=>e.textContent).join("\\n").slice(0,60000),`
    + `o:m('meta[property="og:title"]')};`
    + `window.open("${location.origin}/ajout.html#capture="+encodeURIComponent(JSON.stringify(d)),"filon")})()`;
  return `javascript:${encodeURIComponent(js)}`;
}

/** The JobPosting objects of a page's JSON-LD, wherever they hide (@graph, arrays). */
function jobPostings(raw) {
  const out = [];
  const walk = (o) => {
    if (Array.isArray(o)) return o.forEach(walk);
    if (!o || typeof o !== "object") return;
    const type = [].concat(o["@type"] || []);
    if (type.includes("JobPosting")) out.push(o);
    if (o["@graph"]) walk(o["@graph"]);
  };
  for (const chunk of String(raw || "").split("\n")) {
    try { walk(JSON.parse(chunk)); } catch { /* one script per line; a broken one is skipped */ }
  }
  if (!out.length) { try { walk(JSON.parse(raw)); } catch { /* not JSON */ } }
  return out;
}
const htmlText = (html) => {
  const doc = new DOMParser().parseFromString(String(html || ""), "text/html");
  doc.querySelectorAll("li").forEach((li) => li.prepend("- "));
  doc.querySelectorAll("br, p, li, h1, h2, h3, h4, div").forEach((el) => el.append("\n"));
  return (doc.body.textContent || "").replace(/\n{3,}/g, "\n\n").trim();
};
function salaryText(s) {
  const v = s?.value || {};
  const lo = v.minValue ?? v.value, hi = v.maxValue;
  if (lo == null) return "";
  const unit = { MONTH: "par mois", YEAR: "par an", HOUR: "de l’heure", DAY: "par jour", WEEK: "par semaine" }[v.unitText || s.unitText] || "";
  const n = (x) => Number(x).toLocaleString("fr-FR");
  return `${n(lo)}${hi && hi !== lo ? ` à ${n(hi)}` : ""} ${s.currency === "EUR" || !s.currency ? "€" : s.currency} ${unit}`.trim();
}

/** What the bookmarklet sent -> the fields of « Ajouter une offre ». */
function captureFields(d) {
  const job = jobPostings(d.j)[0] || {};
  const place = [].concat(job.jobLocation || [])[0]?.address || {};
  const title = (job.title || d.o || d.t || "").split(/\s+[|–—]\s+/)[0].trim();
  const text = (d.s || "").trim() || htmlText(job.description) || (d.x || "").trim();
  return {
    intitule: title,
    structure: job.hiringOrganization?.name || "",
    lieu: place.addressLocality || (job.jobLocationType === "TELECOMMUTE" ? "Télétravail" : ""),
    remuneration: salaryText(job.baseSalary),
    date_limite: parseDateLoose(job.validThrough),
    url: d.u || "",
    texte_annonce: text,
  };
}
const parseDateLoose = (s) => (/^\d{4}-\d{2}-\d{2}/.test(s || "") ? s.slice(0, 10) : "");
const normUrl = (u) => String(u || "").split(/[?#]/)[0].replace(/\/+$/, "").toLowerCase();

/** #capture=… in the address: open the add form, filled. Also when Filon is already open in that tab. */
function checkCapture() {
  if (!location.hash.startsWith("#capture=")) return false;
  let raw = "";
  try { raw = decodeURIComponent(location.hash.slice(9)); } catch { /* broken link */ }
  history.replaceState(null, "", location.pathname + (state.view && state.view !== "board" ? `#${state.view}` : ""));
  showCapture(raw);
  return true;
}

/** What the bookmark collected (a JSON string) -> the add form, filled. Also called by Filon's window,
    when the bookmark sends the ad to it (ajout.html). */
function showCapture(raw) {
  let d = null;
  try { d = JSON.parse(raw); } catch { /* broken */ }
  if (!d || typeof d !== "object") return;
  if (!state.data?.reglages?.configure_le) { toast("Fais d’abord la configuration de Filon"); return; }
  openOfferDialog(captureFields(d), "capture");
}
window.filonCapture = showCapture;

/** Fill the add form (from a capture, or from an offer found at a followed company). */
function fillOfferForm(fields, origin) {
  const form = $("#offer-form");
  for (const [k, v] of Object.entries(fields)) if (form.elements[k] && v) form.elements[k].value = v;
  $("#offer-origin").value = origin || "";
  $("#offer-ad").open = !!fields.texte_annonce;
  $("#offer-ad-state").textContent = fields.texte_annonce ? `(${fields.texte_annonce.length.toLocaleString("fr-FR")} caractères gardés)` : "(facultatif)";
  const known = fields.url && items().find((i) => i.kind === "offre" && normUrl(i.url) === normUrl(fields.url));
  const box = $("#offer-known");
  box.hidden = !known;
  if (known) {
    box.innerHTML = `<p><strong>Déjà suivie :</strong> ${esc(orgShort(known))}, « ${esc(known.title)} » (${COLUMN_BY_ID[known.status].title}).</p>
      <div class="row"><button class="btn small" type="button" data-known-open="${known.id}">Ouvrir la fiche</button>
      ${fields.texte_annonce ? `<button class="btn small" type="button" data-known-keep="${known.id}">Garder ce texte pour cette fiche</button>` : ""}</div>`;
  }
}

async function keepAdText(id, text) {
  try {
    const res = await api(`/api/annonce/${id}`, { texte: text });
    state.data.annonces = res.annonces;
    return true;
  } catch (err) {
    toast(`Échec : ${err.message}`);
    return false;
  }
}

/* ---------- the kept text of an ad, in the panel ---------- */
function adSectionHTML(item) {
  if (item.kind !== "offre") return "";
  const when = state.data.annonces?.[item.id];
  const fromApp = /(Ajoutée à la main|Ajoutée depuis le navigateur|Repérée chez une entreprise suivie)\.$/.test(item.remarks || "");
  const noFiche = !ficheOf(item.id) && fromApp
    ? `<p class="hint">La fiche complète sera écrite ${when ? "à partir de ce texte" : "d’après l’annonce"} ${nextRun()}.</p>` : "";
  if (!when) {
    return `<details class="panel-section"><summary>Texte de l’annonce</summary>${noFiche}
      <p class="hint">Colle le texte de l’annonce pour le garder, même si elle est retirée.</p>
      <form id="ad-form"><label class="visually-hidden" for="ad-text">Texte de l’annonce</label>
        <textarea class="notes" id="ad-text" rows="5" maxlength="200000"></textarea>
        <button class="btn small" type="submit">Garder ce texte</button></form></details>`;
  }
  return `<details class="panel-section" id="ad-section"><summary>Texte de l’annonce <span class="count">gardé le ${esc(shortDate(when.slice(0, 10)))}</span></summary>${noFiche}
    <div class="ad-text" id="ad-text-view">Chargement…</div></details>`;
}
async function loadAdText(item) {
  const sec = $("#ad-section");
  if (!sec) return;
  sec.addEventListener("toggle", async () => {
    if (!sec.open || sec.dataset.loaded) return;
    sec.dataset.loaded = "1";
    try {
      const { text } = await api(`/api/annonce/${item.id}`);
      if (state.openId === item.id) $("#ad-text-view").textContent = text || "";
    } catch (err) { $("#ad-text-view").textContent = `Lecture impossible : ${err.message}`; }
  });
}

/* ---------- reposted and old offers ---------- */
const OLD_DAYS = 60;
function ageOf(item) {
  if (item.kind !== "offre" || !item.premiereVue) return null;
  return daysBetween(item.premiereVue, todayISO());
}
function repostPillHTML(item) {
  if (item.status === "clos") return "";
  if (item.republiee) return `${SEP}<span class="dup-pill" title="Revue ${item.republiee.fois} fois depuis le ${esc(dayLabel(item.republiee.premiere))}">republiée</span>`;
  const age = ageOf(item);
  return age >= OLD_DAYS && ["nouveau", "a_faire"].includes(item.status) ? `${SEP}<span class="dup-pill" title="Vue pour la première fois il y a ${age} jours">ancienne</span>` : "";
}
function ageFactHTML(item) {
  const age = ageOf(item);
  if (age == null || (age < 14 && !item.republiee)) return "";
  const r = item.republiee;
  let text = `Vue pour la première fois le ${esc(dayLabel(item.premiereVue))} (il y a ${age} jours)`;
  if (r) {
    text += `, revue le ${esc(dayLabel(r.derniere))}${r.sites.length ? ` (${esc(r.sites.join(", "))})` : ""}.
      <span class="linked-sub">Une offre republiée est parfois difficile à pourvoir, parfois déjà pourvue et laissée en ligne : demande où en est le recrutement avant d’y passer du temps.</span>`;
  } else if (age >= OLD_DAYS && item.status !== "clos") {
    text += `. <span class="linked-sub">En ligne depuis plus de deux mois : vérifie qu’elle est toujours ouverte avant d’y passer du temps.</span>`;
  }
  return text;
}

/* ---------- followed companies (Veille view) ---------- */
function watch() { return state.data.entreprises || { suivies: [], trouvees: {}, resultats: {} }; }
const watchNew = () => Object.entries(watch().trouvees || {}).filter(([, f]) => f.etat === "nouvelle")
  .map(([url, f]) => ({ url, ...f })).sort((a, b) => String(b.publiee || "").localeCompare(String(a.publiee || "")));

/** Contract types as the career sites write them (in English), said in French. */
const CONTRACT_FR = {
  intern: "stage", internship: "stage", "full-time": "CDI", fulltime: "CDI", "full time": "CDI", permanent: "CDI",
  "part-time": "temps partiel", "part time": "temps partiel", parttime: "temps partiel", temporary: "CDD", contract: "CDD",
  contractor: "freelance", freelance: "freelance", apprenticeship: "alternance", apprentice: "alternance", "working student": "alternance",
};
const contractFr = (c) => CONTRACT_FR[String(c || "").trim().toLowerCase()] || c;

function renderWatchStatus() {
  const w = watch(), n = w.suivies.length, fresh = watchNew().length;
  $("#watch-status").innerHTML = `
    <p class="hint">${n ? `${plural(n, "entreprise suivie", "entreprises suivies")}${fresh ? `, <strong>${plural(fresh, "offre à regarder", "offres à regarder")}</strong>` : ""}` : "Aucune entreprise suivie."}</p>
    <button class="btn small" type="button" id="watch-open" aria-pressed="${state.digest === null && state.watchOpen === true}">Entreprises suivies</button>`;
}

function renderWatch() {
  state.watchOpen = true;
  state.digest = null;
  renderDigestList();
  renderWatchStatus();
  const w = watch();
  const fresh = watchNew();
  const setAside = (etat) => Object.entries(w.trouvees || {}).filter(([, f]) => f.etat === etat).map(([url, f]) => ({ url, ...f }));
  const ignored = setAside("ignoree");
  const dropped = setAside("ecartee");          // sorted out by the veille, not by you
  const when = w.verifie_le ? `Dernière lecture le ${dayLabel(w.verifie_le.slice(0, 10))} à ${w.verifie_le.slice(11, 16)}.` : "Jamais lues pour l’instant.";
  const offerRow = (f, actions) => `<li class="watch-offer">
      <div class="grow"><span class="linked-name">${esc(f.titre)}</span><br>
      <span class="linked-sub">${esc(f.entreprise)}${f.lieu ? `, ${esc(f.lieu)}` : ""}${f.contrat ? `, ${esc(contractFr(f.contrat))}` : ""}${f.publiee ? `, publiée le ${esc(shortDate(f.publiee))}` : ""}</span></div>
      <div class="row">${extLinkHTML({ url: f.url, kind: "offre" }, "Voir", "btn small")}${actions}</div></li>`;
  const companies = w.suivies.map((c) => {
    const r = w.resultats?.[c.cle];
    const res = r ? (r.erreur ? `<span class="gone-text">${esc(r.erreur)}</span>`
      : `${plural(r.offres, "offre", "offres")} en ligne, ${r.retenues} pour toi${r.remarque ? ` (${esc(r.remarque)})` : ""}`) : "pas encore lue";
    return `<li><div class="grow"><span class="linked-name">${esc(c.nom)}</span><br>
      <span class="linked-sub">${esc(w.sites?.[c.ats] || c.ats)}, ${res}${c.source === "sources.md" ? ", depuis sources.md" : ""}</span></div>
      ${c.source === "app" ? `<button class="btn ghost small remove" type="button" data-watch-remove="${esc(c.cle)}" aria-label="Ne plus suivre ${esc(c.nom)}" title="Ne plus suivre">${icons.close}</button>` : ""}</li>`;
  }).join("");
  $("#digest-body").innerHTML = `
    <h2 class="watch-title">Entreprises suivies</h2>
    <p>Filon lit directement la liste des offres que ces entreprises publient (Ashby, Greenhouse, Lever, Workable, SmartRecruiters, Recruitee, Teamtailor, Welcome Kit, Workday), sans passer par l’IA ni dépenser ton accès à Claude.
      Il garde celles qui ressemblent à ce que tu cherches : le type de poste et tes lieux. La veille s’en sert aussi à chaque passage.</p>
    <div class="row watch-actions"><button class="btn primary small" type="button" id="watch-run" ${w.suivies.length ? "" : "disabled"}>Lire les offres maintenant</button>
      <span class="hint">${esc(when)}</span></div>
    <h3 class="watch-h">Offres à regarder</h3>
    ${fresh.length ? `<ul class="list watch-list">${fresh.map((f) => offerRow(f, `
      <button class="btn small" type="button" data-watch-add="${esc(f.url)}">Ajouter aux candidatures</button>
      <button class="btn ghost small" type="button" data-watch-ignore="${esc(f.url)}">Ignorer</button>`)).join("")}</ul>`
      : `<p class="empty">Rien de nouveau${w.verifie_le ? " depuis la dernière lecture" : ""}.</p>`}
    <h3 class="watch-h">Entreprises</h3>
    ${companies ? `<ul class="list">${companies}</ul>` : `<p class="empty">Ajoute une entreprise ci-dessous. Celles de <code>sources.md</code> dont l’adresse vient de l’un de ces sites sont suivies d’office.</p>`}
    <form class="watch-form" id="watch-form">
      <label class="field"><span class="field-label">Page carrière</span><input id="watch-url" type="url" required placeholder="https://jobs.ashbyhq.com/entreprise"></label>
      <label class="field"><span class="field-label">Nom (facultatif)</span><input id="watch-name" maxlength="80"></label>
      <button class="btn small" type="submit">Suivre</button>
    </form>
    <p class="hint">Adresses reconnues : jobs.ashbyhq.com/…, boards.greenhouse.io/… (ou job-boards), jobs.lever.co/…, apply.workable.com/…, careers.smartrecruiters.com/…, &lt;entreprise&gt;.recruitee.com, &lt;entreprise&gt;.teamtailor.com, welcomekit.co/…, &lt;entreprise&gt;.wd1.myworkdayjobs.com/…</p>
    ${ignored.length ? `<details><summary>Offres ignorées (${ignored.length})</summary><ul class="list watch-list">${ignored.map((f) => offerRow(f,
      `<button class="btn ghost small" type="button" data-watch-restore="${esc(f.url)}">Remettre</button>`)).join("")}</ul></details>` : ""}
    ${dropped.length ? `<details><summary>Écartées par la veille (${dropped.length})</summary><ul class="list watch-list">${dropped.map((f) => offerRow(f,
      `<button class="btn ghost small" type="button" data-watch-restore="${esc(f.url)}">Remettre</button>`)).join("")}</ul></details>` : ""}`;
}

async function watchApi(path, body) {
  try {
    const res = await api(path, body);
    state.data.entreprises = res.entreprises;
    renderWatch();
    return true;
  } catch (err) {
    toast(`Échec : ${err.message}`);
    return false;
  }
}

async function watchRun(btn) {
  btn.disabled = true;
  btn.textContent = "Lecture en cours…";
  if (await watchApi("/api/entreprises/verifier", {})) {
    const n = watchNew().length;
    toast(n ? `${plural(n, "offre à regarder", "offres à regarder")}` : "Rien de nouveau chez les entreprises suivies");
  } else {
    renderWatch();
  }
}

function addFromWatch(url) {
  const f = watch().trouvees?.[url];
  if (!f) return;
  openOfferDialog({ intitule: f.titre, structure: f.entreprise, lieu: f.lieu, url }, "entreprises");
}

/* ---------- events ---------- */
function setupCapture() {
  const link = $("#bookmarklet");
  link.href = bookmarkletCode();
  link.addEventListener("click", (e) => { e.preventDefault(); toast("Glisse ce bouton dans la barre de favoris de ton navigateur"); });
  $("#bookmarklet-copy").addEventListener("click", async () => {
    try { await navigator.clipboard.writeText(bookmarkletCode()); toast("Code copié : crée un favori et colle-le comme adresse"); }
    catch { toast("Copie impossible : fais glisser le bouton à la place"); }
  });
  $("#offer-dialog").addEventListener("click", async (e) => {
    const open = e.target.closest("[data-known-open]"), keep = e.target.closest("[data-known-keep]");
    if (open) { $("#offer-dialog").close(); openFromLink(open.dataset.knownOpen); }
    if (keep && await keepAdText(keep.dataset.knownKeep, $("#offer-ad-text").value)) {
      $("#offer-dialog").close();
      openFromLink(keep.dataset.knownKeep);
      toast("Texte de l’annonce gardé");
    }
  });
  $("#panel-inner").addEventListener("submit", async (e) => {
    if (e.target.id !== "ad-form" || !state.openId) return;
    e.preventDefault();
    const text = $("#ad-text").value.trim();
    if (!text) return $("#ad-text").focus();
    if (await keepAdText(state.openId, text)) { renderPanel(); toast("Texte de l’annonce gardé"); }
  });
  $("#view-digests").addEventListener("click", (e) => {
    const t = e.target;
    if (t.closest("#watch-open")) return renderWatch();
    if (t.closest("#watch-run")) return watchRun(t.closest("#watch-run"));
    const add = t.closest("[data-watch-add]");
    if (add) return addFromWatch(add.dataset.watchAdd);
    const ign = t.closest("[data-watch-ignore]"), back = t.closest("[data-watch-restore]");
    if (ign || back) {
      const url = (ign || back).dataset.watchIgnore || back.dataset.watchRestore;
      return watchApi("/api/entreprises", { trouvee: url, etat: ign ? "ignoree" : "nouvelle" });
    }
    const rm = t.closest("[data-watch-remove]");
    if (rm) return watchApi("/api/entreprises", { retirer: rm.dataset.watchRemove });
  });
  $("#view-digests").addEventListener("submit", async (e) => {
    if (e.target.id !== "watch-form") return;
    e.preventDefault();
    if (await watchApi("/api/entreprises", { ajouter: $("#watch-url").value.trim(), nom: $("#watch-name").value.trim() })) {
      toast("Entreprise suivie : « Lire les offres maintenant » pour voir ce qu’elle publie");
    }
  });
  window.addEventListener("hashchange", checkCapture);
  checkCapture();
}
