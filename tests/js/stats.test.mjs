// Statistics: the pay bands, and the week counted from the history the app writes.
import { test, beforeEach } from "node:test";
import assert from "node:assert/strict";
import { charge } from "./charge.mjs";

const t = charge({ today: "2026-12-18" });
const fn = (name) => t.get(name);
const offer = (id, extra = {}) => ({
  id, kind: "offre", title: `Stage ${id}`, org: "Alpha (Paris)", place: "Paris", status: "envoye",
  score: 3, seen: "2026-12-01", payMin: null, payMax: null, flags: [], ...extra,
});

beforeEach(() => {
  t.state.data = { today: "2026-12-18", items: [], suivi: { items: {} }, reglages: {}, fiches: {} };
});

test("payBand : la borne haute décide, sans montant pas de tranche, un contact n'en a pas", () => {
  const band = fn("payBand");
  assert.equal(band(offer("a")), null);
  assert.equal(band({ kind: "contact" }), null);
  assert.equal(band(offer("a", { payMin: 650, payMax: 650 })), "moins de 700 €");
  assert.equal(band(offer("a", { payMin: 650, payMax: 900 })), "700 à 999 €");
  assert.equal(band(offer("a", { payMin: 1000, payMax: 1000 })), "1 000 à 1 499 €");
  assert.equal(band(offer("a", { payMin: 3000, payMax: null })), "2 500 € et plus");
});

test("weekCounts : envois, relances, réponses et refus de la période, offres vues", () => {
  const items = [offer("o-1", { seen: "2026-12-15" }), offer("o-2"), offer("o-3", { seen: "2026-12-05" })];
  t.state.data.suivi.items = {
    "o-1": { history: [{ date: "2026-12-16", text: "Candidature envoyée" }, { date: "2026-12-18", text: "Réponse reçue" }] },
    "o-2": { history: [{ date: "2026-12-10", text: "Candidature envoyée" }, { date: "2026-12-14", text: "Relance envoyée" },
                       { date: "2026-12-17", text: "Clos : refus" }] },
  };
  const w = fn("weekCounts")(items, "2026-12-12", "2026-12-18");
  assert.equal(w.sent, 1);
  assert.equal(w.followed, 1);
  assert.equal(w.answers, 2);
  assert.equal(w.refusals, 1);
  assert.equal(w.found, 1);
});
