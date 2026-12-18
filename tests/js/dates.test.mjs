// Dates of the board: « Aujourd'hui », delays, deadlines. Dates are ISO days (2026-12-18), read at noon.
process.env.TZ = "Europe/Paris";   // before any Date: the change of hour is tested in the user's zone

import { test } from "node:test";
import assert from "node:assert/strict";
import { charge } from "./charge.mjs";

const t = charge({ today: "2026-12-18" });
const fn = (name) => t.get(name);

test("addDays : franchit les mois, les années et le changement d'heure", () => {
  const addDays = fn("addDays");
  assert.equal(addDays("2026-12-18", 1), "2026-12-19");
  assert.equal(addDays("2026-12-31", 1), "2027-01-01");
  assert.equal(addDays("2027-03-01", -1), "2027-02-28");
  assert.equal(addDays("2028-02-28", 1), "2028-02-29");
  assert.equal(addDays("2026-03-28", 1), "2026-03-29");   // the night of the change to summer time
  assert.equal(addDays("2026-03-29", 1), "2026-03-30");
  assert.equal(addDays("2026-10-24", 2), "2026-10-26");   // and back to winter time
});

test("daysBetween : compte des jours entiers, même autour du changement d'heure", () => {
  const daysBetween = fn("daysBetween");
  assert.equal(daysBetween("2026-12-18", "2026-12-18"), 0);
  assert.equal(daysBetween("2026-12-18", "2027-01-01"), 14);
  assert.equal(daysBetween("2026-12-18", "2026-12-11"), -7);
  assert.equal(daysBetween("2026-03-28", "2026-03-30"), 2);
  assert.equal(daysBetween("2026-10-24", "2026-10-26"), 2);
});

test("addDays au-delà de UTC+12 (Nouvelle-Zélande en été)", { todo: "addDays passe par toISOString (UTC) : à midi en UTC+13, la veille" }, () => {
  const before = process.env.TZ;
  process.env.TZ = "Pacific/Auckland";
  try {
    assert.equal(fn("addDays")("2026-12-18", 1), "2026-12-19");
  } finally {
    process.env.TZ = before;
  }
});

test("dayLabel : jour en toutes lettres, le reste tel quel sans lever d'erreur", () => {
  const dayLabel = fn("dayLabel");
  assert.equal(dayLabel("2026-12-11"), "11 décembre 2026");
  assert.equal(dayLabel("2027-01-01"), "1 janvier 2027");
  assert.equal(dayLabel("fin janvier"), "fin janvier");
  assert.equal(dayLabel("2026-13-45"), "2026-13-45");
  assert.equal(dayLabel(""), "");
  assert.equal(dayLabel(null), "");
  assert.equal(dayLabel(undefined), "");
});

test("relative : hier, aujourd'hui, demain, retard, dans n jours, puis la date", () => {
  const relative = fn("relative");
  assert.equal(relative("2026-12-18"), "aujourd’hui");
  assert.equal(relative("2026-12-19"), "demain");
  assert.equal(relative("2026-12-17"), "hier");
  assert.equal(relative("2026-12-15"), "en retard de 3 j");
  assert.equal(relative("2026-12-25"), "dans 7 j");
  assert.equal(relative("2027-01-01"), "dans 14 j");
  assert.match(relative("2027-01-02"), /^le 2 janv/);
});

test("urgency : en retard le jour même, bientôt jusqu'à 3 jours", () => {
  const urgency = fn("urgency");
  assert.equal(urgency("2026-12-17"), "late");
  assert.equal(urgency("2026-12-18"), "late");
  assert.equal(urgency("2026-12-21"), "soon");
  assert.equal(urgency("2026-12-22"), "");
});

test("nextAction : la plus proche entre l'action prévue et la date limite, rien pour une fiche close", () => {
  const nextAction = fn("nextAction");
  t.state.data.suivi.items = { "o-1": { nextAction: { date: "2026-12-30", label: "Relancer" } } };
  const offer = { id: "o-1", kind: "offre", status: "a_faire", deadline: "2026-12-20" };
  assert.deepEqual({ ...nextAction(offer) }, { date: "2026-12-20", label: "Date limite", kind: "deadline" });
  assert.deepEqual({ ...nextAction({ ...offer, deadline: "2027-01-15" }) }, { date: "2026-12-30", label: "Relancer", kind: "action" });
  assert.equal(nextAction({ ...offer, status: "envoye", deadline: "2026-12-20" }).kind, "action");   // sent: the deadline no longer matters
  assert.equal(nextAction({ ...offer, status: "clos" }), null);
  assert.equal(nextAction({ id: "o-9", kind: "offre", status: "nouveau" }), null);
  t.state.data.suivi.items = {};
});

test("monthsBetween : mois inclus, null si l'ordre ou le format ne va pas", () => {
  const monthsBetween = fn("monthsBetween");
  assert.equal(monthsBetween("2027-05", "2027-08"), 4);
  assert.equal(monthsBetween("2026-11", "2027-02"), 4);
  assert.equal(monthsBetween("2027-05", "2027-05"), 1);
  assert.equal(monthsBetween("2027-08", "2027-05"), null);
  assert.equal(monthsBetween("mai", "2027-05"), null);
  assert.equal(monthsBetween("", ""), null);
});

test("veilleProblem : rien si tout va bien, un message si la veille n'est pas passée depuis 6 jours", () => {
  const veilleProblem = fn("veilleProblem");
  t.state.data.veille = { passages: [] };
  assert.equal(veilleProblem(), null);
  t.state.data.veille = { passages: [{ debut: "2026-12-17T07:00", fin: "2026-12-17T07:40", statut: "ok", nouvelles: 2, erreurs: [] }] };
  assert.equal(veilleProblem(), null);
  t.state.data.veille = { passages: [{ debut: "2026-12-12T07:00", fin: "2026-12-12T07:40", statut: "ok", nouvelles: 2, erreurs: [] }] };
  assert.match(veilleProblem(), /pas passée depuis 6 jours/);
  t.state.data.veille = { passages: [{ debut: "2026-12-17T07:00", fin: "2026-12-17T07:40", statut: "erreur", nouvelles: 0, erreurs: ["site en panne"] }] };
  assert.match(veilleProblem(), /site en panne/);
  t.state.data.veille = { passages: [{ debut: "2026-12-17T07:00", fin: "2026-12-17T07:40", statut: "erreur", nouvelles: 3, erreurs: ["une page illisible"] }] };
  assert.equal(veilleProblem(), null);   // offers came in: a partial run is not a problem
  delete t.state.data.veille;
});
