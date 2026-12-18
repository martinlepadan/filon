// Order of the board, filters, the sorting pile and the rent left: what decides what is seen first.
import { test, beforeEach } from "node:test";
import assert from "node:assert/strict";
import { charge } from "./charge.mjs";

const t = charge({ today: "2026-12-18" });
const fn = (name) => t.get(name);
const plain = (x) => JSON.parse(JSON.stringify(x));

const offer = (id, extra = {}) => ({
  id, kind: "offre", title: `Stage ${id}`, org: "Alpha (Paris)", place: "Paris", status: "nouveau",
  score: 3, seen: "2026-12-10", payMin: null, payMax: null, flags: [], ...extra,
});
const ids = (list) => list.map((i) => i.id);

beforeEach(() => {
  Object.assign(t.state, { sort: "auto", sortDir: 1, kind: "all", pay: "all", query: "" });
  t.state.data = { today: "2026-12-18", items: [], suivi: { items: {} }, reglages: {}, fiches: {} };
});

test("rank et tier : note 5 avant 3 avant 1, contacts P1 avec les meilleures offres", () => {
  const rank = fn("rank"), tier = fn("tier");
  assert.equal(rank(offer("a", { score: 5 })), 0);
  assert.equal(rank(offer("a", { score: undefined })), 5);
  assert.equal(rank({ kind: "contact", priority: 1 }), 0);
  assert.equal(rank({ kind: "contact" }), 2);                  // no priority: P3
  assert.deepEqual([5, 4, 3, 2, 1].map((score) => tier(offer("a", { score }))), [0, 0, 1, 2, 2]);
  assert.deepEqual([1, 2, 3].map((priority) => tier({ kind: "contact", priority })), [0, 1, 2]);
});

test("compare, tri « Note » : 5/5 avant 3/5, puis la date la plus proche, puis le titre", () => {
  const compare = fn("compare");
  t.state.sort = "note";
  const a = offer("o-1", { score: 3, title: "b" }), b = offer("o-2", { score: 5, title: "z" }), c = offer("o-3", { score: 3, title: "a" });
  const d = offer("o-4", { score: 3, title: "y", deadline: "2026-12-20" });
  assert.deepEqual(ids([a, b, c, d].sort(compare)), ["o-2", "o-4", "o-3", "o-1"]);
  t.state.sortDir = -1;                                        // reversed: only the first key flips
  assert.deepEqual(ids([a, b, c, d].sort(compare)), ["o-4", "o-3", "o-1", "o-2"]);
});

test("compare, tri « Conseillé » : par note dans Nouveau, par échéance ailleurs", () => {
  const compare = fn("compare");
  const top = offer("o-1", { score: 5 }), soon = offer("o-2", { score: 2, deadline: "2026-12-19" });
  assert.deepEqual(ids([soon, top].sort(compare)), ["o-1", "o-2"]);
  const later = { ...top, status: "a_faire", deadline: "2027-02-01" }, urgent = { ...soon, status: "a_faire" };
  assert.deepEqual(ids([later, urgent].sort(compare)), ["o-2", "o-1"]);
});

test("compare : rémunération, ajout récent, structure, lieu et étape", () => {
  const compare = fn("compare");
  const a = offer("o-1", { payMin: 1500, seen: "2026-12-01", org: "Zeta", place: "Lyon", status: "envoye" });
  const b = offer("o-2", { payMin: 700, seen: "2026-12-15", org: "zoé", place: "Paris (75)", status: "nouveau" });
  const c = offer("o-3", { payMin: null, seen: "2026-12-10", org: "alpha, SAS", place: "Bordeaux", status: "clos" });
  const order = (sort) => { t.state.sort = sort; return ids([a, b, c].sort(compare)); };
  assert.deepEqual(order("pay"), ["o-1", "o-2", "o-3"]);       // unknown pay last
  assert.deepEqual(order("recent"), ["o-2", "o-3", "o-1"]);
  assert.deepEqual(order("org"), ["o-3", "o-1", "o-2"]);
  assert.deepEqual(order("lieu"), ["o-3", "o-1", "o-2"]);
  assert.deepEqual(order("etape"), ["o-2", "o-1", "o-3"]);
  assert.deepEqual(order("inconnu"), order("auto"));            // a stale sort from localStorage falls back
});

test("compare, tri « Structure » : un nom accentué à sa place alphabétique", () => {
  const compare = fn("compare");
  t.state.sort = "org";
  const a = offer("o-1", { org: "Zeta" }), b = offer("o-2", { org: "Éole" });
  assert.deepEqual(ids([a, b].sort(compare)), ["o-2", "o-1"]);
});

test("SORTS : chaque tri a un libellé", () => {
  const sorts = fn("SORTS");
  for (const [id, s] of Object.entries(sorts)) {
    assert.ok(s.label, id);
    assert.equal(typeof s.keys, "function", id);
  }
  assert.ok("auto" in sorts && "note" in sorts);
});

test("grouped : Nouveau groupé seulement trié par note dans le sens normal", () => {
  const grouped = fn("grouped");
  assert.equal(grouped("nouveau"), true);
  assert.equal(grouped("a_faire"), false);
  t.state.sort = "pay";
  assert.equal(grouped("nouveau"), false);
  t.state.sort = "note"; t.state.sortDir = -1;
  assert.equal(grouped("nouveau"), false);
});

test("payOk et matches : filtres par type, rémunération et recherche", () => {
  const payOk = fn("payOk"), matches = fn("matches");
  t.state.data.reglages = { remuneration_min: 1000 };
  const paid = offer("o-1", { payMin: 900, payMax: 1200, title: "Stage NLP", org: "Alpha" });
  const low = offer("o-2", { payMin: 600, payMax: 800 });
  const unknown = offer("o-3", { title: "Stage data" });
  const contact = { id: "c-1", kind: "contact", title: "Chercheuse", org: "Labo", place: "Rennes" };
  assert.equal(payOk(paid), true);
  assert.equal(payOk(low), false);
  assert.equal(payOk(unknown), false);
  t.state.pay = "ok";
  assert.deepEqual([paid, low, unknown, contact].filter(matches).map((i) => i.id), ["o-1"]);
  t.state.pay = "inconnue";
  assert.deepEqual([paid, low, unknown, contact].filter(matches).map((i) => i.id), ["o-3"]);
  t.state.pay = "all"; t.state.kind = "contact";
  assert.deepEqual([paid, contact].filter(matches).map((i) => i.id), ["c-1"]);
  t.state.kind = "all"; t.state.query = "nlp ALPHA";
  assert.deepEqual([paid, low, unknown].filter(matches).map((i) => i.id), ["o-1"]);
  t.state.query = "rag";
  t.state.data.suivi.items = { "o-2": { notes: "Projet RAG à citer" } };   // the notes are searched too
  assert.deepEqual([paid, low, unknown].filter(matches).map((i) => i.id), ["o-2"]);
});

test("buildOrder : les plus récentes d'abord, une offre à explorer toutes les 1/exploration places", () => {
  const buildOrder = fn("buildOrder");
  const list = Array.from({ length: 8 }, (_, n) => offer(`o-${n + 1}`, { seen: `2026-12-${String(10 + n).padStart(2, "0")}` }));
  t.state.data.items = [...list, offer("o-9", { status: "clos" }), offer("o-10")];
  t.state.data.gouts = { exploration: 0.25, swipes: { "o-10": { choice: "oui" } } };
  t.state.data.affinity = { offers: Object.fromEntries(list.map((o, n) => [o.id, { known: true, percent: n < 2 ? 20 : 80, evidence: 3 }])) };
  const order = plain(buildOrder());
  assert.equal(order.length, 8);                               // closed and already sorted offers are left out
  assert.deepEqual(new Set(order.map((o) => o.id)).size, 8);
  assert.deepEqual(order.filter((o) => o.explore).map((o) => order.indexOf(o) + 1), [4, 8]);
  assert.deepEqual(order.filter((o) => o.explore).map((o) => o.id), ["o-1", "o-2"]);   // the least liked
  assert.equal(order[0].id, "o-8");                            // newest first
  assert.deepEqual(plain(buildOrder()), order);                // same data, same order
});

test("buildOrder : sans offre à explorer, la place revient à la suivante", () => {
  const buildOrder = fn("buildOrder");
  t.state.data.items = [offer("o-1"), offer("o-2"), offer("o-3")];
  t.state.data.gouts = { exploration: 0.5, swipes: {} };
  t.state.data.affinity = { offers: { "o-1": { known: true, percent: 90 }, "o-2": { known: true, percent: 90 }, "o-3": { known: true, percent: 90 } } };
  assert.deepEqual(plain(buildOrder()).map((o) => o.explore), [false, false, false]);
});

test("restOf : rémunération moins le loyer de la ville, rien sans loyer ou sans montant", () => {
  const restOf = fn("restOf");
  t.state.data.reglages = { loyers: { Paris: 800 } };
  assert.deepEqual(plain(restOf(offer("o-1", { ville: "Paris", payMin: 1200 }))), { left: 400, rent: 800 });
  assert.deepEqual(plain(restOf(offer("o-1", { ville: "Paris", payMin: 600 }))), { left: -200, rent: 800 });
  assert.equal(restOf(offer("o-1", { ville: "Lyon", payMin: 1200 })), null);
  assert.equal(restOf(offer("o-1", { ville: "Paris" })), null);
  assert.equal(restOf({ id: "c-1", kind: "contact", ville: "Paris", payMin: 1200 }), null);
});

test("Sélection : une offre gardée semble passée si l'annonce est retirée, la date passée ou 3 semaines sans suite", () => {
  const staleReason = fn("staleReason");
  t.state.data.gouts = { swipes: {
    "o-1": { choice: "oui", date: "2026-12-15" }, "o-2": { choice: "oui", date: "2026-12-15" },
    "o-3": { choice: "coeur", date: "2026-11-20" }, "o-4": { choice: "oui", date: "2026-11-20" }, "o-5": { choice: "non", date: "2026-11-01" } } };
  t.state.data.suivi.items["o-4"] = { nextAction: { date: "2026-12-22", label: "Écrire" } };
  t.state.data.online = { offres: { "o-2": { etat: "retiree" } } };
  assert.equal(staleReason(offer("o-1")), null);                                       // kept 3 days ago
  assert.equal(staleReason(offer("o-1", { deadline: "2026-12-17" })), "date limite passée");
  assert.equal(staleReason(offer("o-2")), "annonce retirée");
  assert.equal(staleReason(offer("o-3")), "gardée depuis 3 semaines sans suite");
  assert.equal(staleReason(offer("o-4")), null);                                       // something planned
  assert.equal(staleReason(offer("o-5")), null);                                       // not kept
  assert.equal(staleReason(offer("o-3", { status: "a_faire" })), null);                // already this week
});

test("contacts à écrire : hors du tableau, sauf affichés ou filtre Contacts", () => {
  const onBoard = fn("onBoard");
  const c = { id: "c-1", kind: "contact", status: "nouveau" }, sent = { id: "c-2", kind: "contact", status: "envoye" };
  assert.equal(onBoard(c), false);
  assert.equal(onBoard(sent), true);
  assert.equal(onBoard(offer("o-1")), true);
  t.state.showContacts = true;
  assert.equal(onBoard(c), true);
  t.state.showContacts = false;
  t.state.kind = "contact";
  assert.equal(onBoard(c), true);
});
