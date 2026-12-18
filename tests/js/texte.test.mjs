// Text that comes from outside (the veille, an ad page, the bookmarklet) and goes into the page.
import { test } from "node:test";
import assert from "node:assert/strict";
import vm from "node:vm";
import { charge } from "./charge.mjs";

const t = charge();
const fn = (name) => t.get(name);
const plain = (x) => JSON.parse(JSON.stringify(x));   // objects of the vm context, compared as plain data
const NNBSP = " ";                                // fr-FR groups thousands with a narrow no-break space

test("esc : les cinq caractères spéciaux du HTML, null et nombres compris", () => {
  const esc = fn("esc");
  assert.equal(esc(`<img src=x onerror="a('b')">&`), "&lt;img src=x onerror=&quot;a(&#39;b&#39;)&quot;&gt;&amp;");
  assert.equal(esc(null), "");
  assert.equal(esc(undefined), "");
  assert.equal(esc(0), "0");
  assert.equal(esc("déjà"), "déjà");
});

test("markdown : titres, listes imbriquées, tableau et paragraphe", () => {
  const html = fn("markdown")("# Titre\n\nUn paragraphe\nsur deux lignes.\n\n- un\n  - deux\n\n1. trois\n\n| A | B |\n|---|---|\n| 1 | 2 |");
  assert.match(html, /<h1>Titre<\/h1>/);
  assert.match(html, /<p>Un paragraphe sur deux lignes\.<\/p>/);
  assert.match(html, /<ul><li>un<ul><li>deux<\/li><\/ul><\/li><\/ul>/);
  assert.match(html, /<ol><li>trois<\/li><\/ol>/);
  assert.match(html, /<th>A<\/th><th>B<\/th>/);
  assert.match(html, /<td>1<\/td><td>2<\/td>/);
  assert.doesNotMatch(html, /---/);
});

test("markdown : gras, italique, code et liens", () => {
  const html = fn("markdown")("**gras**, *penché*, `code` et [l'annonce](https://example.org/a), puis https://example.org/b.");
  assert.match(html, /<strong>gras<\/strong>/);
  assert.match(html, /<em>penché<\/em>/);
  assert.match(html, /<code>code<\/code>/);
  assert.match(html, /<a href="https:\/\/example.org\/a" target="_blank" rel="noopener noreferrer">l&#39;annonce<\/a>/);
  assert.match(html, /<a href="https:\/\/example.org\/b"[^>]*>https:\/\/example.org\/b<\/a>\.<\/p>/);   // the full stop stays outside
});

test("markdown : le HTML écrit par la veille reste du texte", () => {
  const md = fn("markdown");
  const hostile = [
    "<script>alert(1)</script>",
    "<img src=x onerror=alert(1)>",
    "[x](javascript:alert(1))",
    '[x](https://example.org/"onmouseover="alert(1))',
    "| <b>a</b> | b |\n|---|---|\n| <i>1</i> | 2 |",
    "- <svg onload=alert(1)>",
    "## <iframe src=x>",
    "**<a href=x>y</a>**",
  ];
  for (const src of hostile) {
    const html = md(src);
    assert.doesNotMatch(html, /<(script|img|svg|iframe|b|i)\b/, src);
    assert.doesNotMatch(html, /href="javascript:/i, src);
    assert.doesNotMatch(html, /"\s*onmouseover=/, src);
  }
});

test("salaryText : montant, fourchette, unité, devise", () => {
  const salaryText = fn("salaryText");
  assert.equal(salaryText({ currency: "EUR", value: { minValue: 1200, unitText: "MONTH" } }), `1${NNBSP}200 € par mois`);
  assert.equal(salaryText({ currency: "EUR", value: { minValue: 1200, maxValue: 1500, unitText: "MONTH" } }), `1${NNBSP}200 à 1${NNBSP}500 € par mois`);
  assert.equal(salaryText({ value: { value: 4.35 }, unitText: "HOUR" }), "4,35 € de l’heure");
  assert.equal(salaryText({ currency: "CHF", value: { minValue: 3000, maxValue: 3000, unitText: "MONTH" } }), `3${NNBSP}000 CHF par mois`);
  assert.equal(salaryText({ currency: "EUR", value: {} }), "");
  assert.equal(salaryText(undefined), "");
});

test("jobPostings : trouve les JobPosting dans @graph, des tableaux ou plusieurs scripts", () => {
  const jobPostings = fn("jobPostings");
  const one = JSON.stringify({ "@context": "https://schema.org", "@graph": [{ "@type": "Organization" }, { "@type": "JobPosting", title: "A" }] });
  const two = JSON.stringify([{ "@type": ["JobPosting"], title: "B" }]);
  assert.deepEqual(plain(jobPostings(`${one}\n${two}`)).map((j) => j.title), ["A", "B"]);
  assert.deepEqual(plain(jobPostings(`{ cassé\n${two}`)).map((j) => j.title), ["B"]);   // a broken script is skipped
  const pretty = JSON.stringify({ "@type": "JobPosting", title: "C" }, null, 2);          // spread over several lines
  assert.deepEqual(plain(jobPostings(pretty)).map((j) => j.title), ["C"]);
  assert.equal(jobPostings("").length, 0);
  assert.equal(jobPostings(null).length, 0);
  assert.equal(jobPostings('"texte"').length, 0);
});

test("captureFields : le formulaire « Ajouter une offre » rempli depuis la page", () => {
  const job = {
    "@type": "JobPosting", title: "Stage data | Alpha", hiringOrganization: { name: "Alpha" },
    jobLocation: [{ address: { addressLocality: "Lyon" } }], validThrough: "2027-01-31T23:59:00+01:00",
    baseSalary: { currency: "EUR", value: { minValue: 1300, unitText: "MONTH" } },
  };
  const f = plain(fn("captureFields")({ u: "https://jobs.example.org/1", t: "Titre de l'onglet", s: " texte choisi ", x: "toute la page", j: JSON.stringify(job), o: "" }));
  assert.deepEqual(f, {
    intitule: "Stage data", structure: "Alpha", lieu: "Lyon", remuneration: `1${NNBSP}300 € par mois`,
    date_limite: "2027-01-31", url: "https://jobs.example.org/1", texte_annonce: "texte choisi",
  });
  const bare = plain(fn("captureFields")({ u: "https://x.example/2", t: "Stage – Beta", x: " page ", j: "" }));
  assert.equal(bare.intitule, "Stage");
  assert.equal(bare.texte_annonce, "page");
  assert.equal(bare.date_limite, "");
  const remote = plain(fn("captureFields")({ u: "", t: "", s: "x", j: JSON.stringify({ "@type": "JobPosting", jobLocationType: "TELECOMMUTE" }) }));
  assert.equal(remote.lieu, "Télétravail");
});

test("parseDateLoose et normUrl", () => {
  const parseDateLoose = fn("parseDateLoose"), normUrl = fn("normUrl");
  assert.equal(parseDateLoose("2027-01-31T23:59:00Z"), "2027-01-31");
  assert.equal(parseDateLoose("31/01/2027"), "");
  assert.equal(parseDateLoose(undefined), "");
  assert.equal(normUrl("https://Jobs.Example.org/Offre/12/?utm_source=x#top"), "https://jobs.example.org/offre/12");
  assert.equal(normUrl(null), "");
});

test("bookmarkletCode : un javascript: qui se compile et revient sur ce Filon", () => {
  const code = fn("bookmarkletCode")();
  assert.match(code, /^javascript:/);
  const js = decodeURIComponent(code.slice("javascript:".length));
  assert.doesNotThrow(() => new vm.Script(js));   // compiled only, never run
  assert.match(js, /http:\/\/localhost:8787\/ajout\.html#capture=/);
});

test("neededQuestions et questionMessage : durée trop longue, paie inconnue", () => {
  const neededQuestions = fn("neededQuestions"), questionMessage = fn("questionMessage");
  t.state.data.reglages = { periode: { duree_mois: 4 } };
  t.state.data.periode = "4 mois, de mai à août 2027";
  t.state.data.suivi.items = {};
  const offer = { id: "o-1", kind: "offre", title: "Stage NLP", flags: ["duree"], payMin: null };
  assert.deepEqual(plain(neededQuestions(offer)), ["duree", "paie"]);
  assert.deepEqual(plain(neededQuestions({ ...offer, flags: [], payMin: 1200 })), []);
  assert.deepEqual(plain(neededQuestions({ ...offer, kind: "contact" })), []);
  const two = questionMessage(offer, ["duree", "paie"]);
  assert.match(two, /^Bonjour,\n\nL’offre « Stage NLP » m’intéresse/);
  assert.match(two, /deux questions :\n- serait-il envisageable de faire ce stage sur 4 mois, de mai à août 2027 \?\n- quelle est la rémunération/);
  assert.match(questionMessage(offer, ["paie"]), /une question : quelle est la rémunération/);
  assert.equal(questionMessage(offer, []), "");
  t.state.data.reglages = {};
});
