/* Statistiques : la semaine écoulée, et ce que paient les offres (et si la paie change les réponses).
   Lu après app.js : s'appuie sur items(), entry(), nextAction(), todayISO(), addDays(), daysBetween(),
   dayLabel(), plural(), esc(), bars(). */

/* ---------- the week: what was done in the last seven days, what comes in the next seven ---------- */
const WEEK_SENT = /^(Candidature envoyée|Premier message envoyé)$/;
const WEEK_ANSWER = /^(Réponse reçue|Clos : (refus|acceptée))$/;

/** History entries of every card dated between from and to (inclusive, ISO dates). */
function historyBetween(all, from, to) {
  return all.flatMap((i) => (entry(i.id).history || [])
    .filter((h) => h.date >= from && h.date <= to)
    .map((h) => ({ ...h, item: i })));
}

function weekCounts(all, from, to) {
  const h = historyBetween(all, from, to);
  return {
    sent: h.filter((x) => WEEK_SENT.test(x.text)).length,
    followed: h.filter((x) => x.text === "Relance envoyée").length,
    answers: h.filter((x) => WEEK_ANSWER.test(x.text)).length,
    refusals: h.filter((x) => /^Clos : refus/.test(x.text)).length,
    found: all.filter((i) => i.kind === "offre" && i.seen >= from && i.seen <= to).length,
  };
}

function weekHTML(all) {
  const today = todayISO();
  const from = addDays(today, -6), prevFrom = addDays(today, -13), prevTo = addDays(today, -7);
  const now = weekCounts(all, from, today);
  const before = weekCounts(all, prevFrom, prevTo);
  const coming = all
    .map((i) => ({ i, n: nextAction(i) }))
    .filter(({ n }) => n && n.date > today && n.date <= addDays(today, 7))
    .sort((a, b) => a.n.date.localeCompare(b.n.date));
  const deadlines = all.filter((i) => i.deadline && ["nouveau", "a_faire"].includes(i.status)
    && i.deadline >= today && i.deadline <= addDays(today, 7));

  const done = [];
  if (now.found) done.push(`la veille a trouvé ${plural(now.found, "offre", "offres")}`);
  if (now.sent) done.push(`${plural(now.sent, "candidature est partie", "candidatures sont parties")} (${before.sent} la semaine d’avant)`);
  if (now.followed) done.push(`${plural(now.followed, "relance", "relances")}`);
  if (now.answers) done.push(`${plural(now.answers, "réponse reçue", "réponses reçues")}${now.refusals ? `, dont ${plural(now.refusals, "refus", "refus")}` : ""}`);
  let sentence = done.length
    ? `Ces sept derniers jours, ${done.join(", ")}.`
    : "Rien de noté ces sept derniers jours : ni envoi, ni réponse, ni nouvelle offre.";
  if (!now.sent && before.sent) sentence += ` La semaine d’avant, ${plural(before.sent, "candidature était partie", "candidatures étaient parties")}.`;
  const nextLines = [
    ...coming.map(({ i, n }) => ({ date: n.date, text: `${n.label} : ${orgShort(i)}`, id: i.id })),
    ...deadlines.filter((i) => !coming.some(({ i: c, n }) => c.id === i.id && n.date === i.deadline))   // already the next action
      .map((i) => ({ date: i.deadline, text: `Date limite : ${orgShort(i)}, ${i.title}`, id: i.id })),
  ].sort((a, b) => a.date.localeCompare(b.date)).slice(0, 8);
  const refusNoFeedback = all.filter((i) => i.kind === "offre" && i.status === "clos" && entry(i.id).closeReason === "refus"
    && !(entry(i.id).journal || []).some((j) => j.coince)
    && (entry(i.id).history || []).some((h) => /^Clos : refus/.test(h.text) && h.date >= addDays(today, -30)));
  return `
    <section class="week">
      <h2>Ta semaine</h2>
      <p>${esc(sentence)}</p>
      ${nextLines.length ? `<h3>Les sept prochains jours</h3>
        <ul class="week-next">${nextLines.map((l) => `<li><span class="date">${esc(dayLabel(l.date))}</span>
          <a href="?fiche=${esc(l.id)}" data-open="${esc(l.id)}">${esc(l.text)}</a></li>`).join("")}</ul>`
        : `<p class="hint">Rien de prévu ces sept prochains jours.</p>`}
      ${refusNoFeedback.length ? `<p class="hint">${plural(refusNoFeedback.length, "refus récent n’a", "refus récents n’ont")} pas encore de retour noté.
        La fiche propose un message pour le demander (section « Demander un retour »).</p>` : ""}
    </section>`;
}

/* ---------- pay: what the offers pay, and whether it changes the answers ---------- */
const PAY_BANDS = [
  { label: "moins de 700 €", max: 699 },
  { label: "700 à 999 €", max: 999 },
  { label: "1 000 à 1 499 €", max: 1499 },
  { label: "1 500 à 2 499 €", max: 2499 },
  { label: "2 500 € et plus", max: Infinity },
];
/** The band of an offer's monthly pay (its upper bound, as the filter « paie OK » does), or null if unknown. */
function payBand(item) {
  if (item.kind !== "offre" || item.payMin == null) return null;
  const top = item.payMax ?? item.payMin;
  return PAY_BANDS.find((b) => top <= b.max).label;
}

function payChartHTML(offers) {
  const known = offers.filter((o) => o.payMin != null);
  if (!known.length) return "";
  const min = state.data.reglages?.remuneration_min;
  const below = min ? known.filter((o) => (o.payMax ?? o.payMin) < min).length : 0;
  const unknown = offers.length - known.length;
  const notes = [
    unknown ? `${plural(unknown, "offre n’indique", "offres n’indiquent")} pas de montant.` : "",
    min ? `${below ? plural(below, "offre est", "offres sont") : "Aucune n’est"} sous ton minimum (${min.toLocaleString("fr-FR").replace(/ /g, " ")} €).` : "",
  ].filter(Boolean).join(" ");
  return `<section class="chart"><h2>Rémunération par mois</h2>${bars(PAY_BANDS.map((b) => ({
    label: b.label, value: known.filter((o) => payBand(o) === b.label).length })))}
    ${notes ? `<p class="hint">${esc(notes)}</p>` : ""}</section>`;
}
