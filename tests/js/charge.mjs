// Loads the scripts of app/static/ into a Node vm context, without a browser and without any dependency:
//
//   node --test tests/js/*.test.mjs
//
// The scripts are read in the order of index.html, each one as its own script, like the browser does:
// one that throws at load time does not stop the others, and what they declare at top level
// (function, const, let) is shared. boot() is never called. The DOM is a stub that absorbs every call,
// so only pure functions are worth testing here; the rest is checked in the browser.
//
// Tests ask for functions by name (t.get("compare")), so a function moved to another file, or a new
// file in index.html, needs no change here. A missing name fails with a clear message.

import { readFileSync } from "node:fs";
import vm from "node:vm";

const STATIC = new URL("../../app/static/", import.meta.url);

/** The scripts of index.html, in order. */
export function scripts() {
  const html = readFileSync(new URL("index.html", STATIC), "utf8");
  return [...html.matchAll(/<script\s+src="\/?([\w.-]+\.js)"/g)].map((m) => m[1]);
}

/** Anything: callable, every property is another one, never a promise, iterates as empty, prints as "". */
function absorbing() {
  const handler = {
    get(_t, key) {
      if (key === Symbol.toPrimitive) return () => "";
      if (key === Symbol.iterator) return function* () {};
      if (key === "then") return undefined;
      if (key === "length") return 0;
      return proxy;
    },
    set: () => true,
    apply: () => proxy,
    construct: () => proxy,
  };
  const proxy = new Proxy(function () {}, handler);
  return proxy;
}

export function charge({ today = "2026-12-18", storage = {} } = {}) {
  const stock = new Map(Object.entries(storage));
  const ctx = {
    console, Intl, URL, URLSearchParams, TextEncoder, TextDecoder, structuredClone,
    setTimeout, clearTimeout, setInterval, clearInterval, queueMicrotask,
    localStorage: {
      getItem: (k) => (stock.has(k) ? stock.get(k) : null),
      setItem: (k, v) => stock.set(k, String(v)),
      removeItem: (k) => stock.delete(k),
    },
    location: { hash: "", search: "", href: "http://localhost:8787/", origin: "http://localhost:8787", pathname: "/" },
    matchMedia: () => ({ matches: false, addEventListener() {}, removeEventListener() {} }),
    fetch: () => Promise.reject(new Error("pas de réseau dans les tests")),
    requestAnimationFrame: (fn) => setTimeout(fn, 0),
    addEventListener() {}, removeEventListener() {},
    // HTML to text (capture.js reads an ad's description): tags dropped, enough for the tests
    DOMParser: class {
      parseFromString(html) {
        return { body: { textContent: String(html).replace(/<[^>]*>/g, "") }, querySelectorAll: () => [] };
      }
    },
  };
  for (const name of ["document", "history", "navigator", "ResizeObserver", "IntersectionObserver", "MutationObserver",
    "Event", "CustomEvent", "KeyboardEvent", "HTMLElement", "Element", "Node", "Notification", "getComputedStyle", "CSS"]) {
    ctx[name] = absorbing();
  }
  ctx.window = ctx;
  vm.createContext(ctx);

  const errors = {};
  for (const file of scripts()) {
    const src = readFileSync(new URL(file, STATIC), "utf8").replace(/^\s*boot\(\);?\s*$/m, "");
    try {
      vm.runInContext(src, ctx, { filename: `app/static/${file}` });
    } catch (err) {
      errors[file] = err;
    }
  }

  const has = (name) => vm.runInContext(`typeof ${name} !== "undefined"`, ctx);
  const get = (name) => {
    if (!/^[A-Za-z_$][\w$]*$/.test(name)) throw new Error(`nom invalide : ${name}`);
    if (!has(name)) {
      const failed = Object.entries(errors).map(([f, e]) => `${f} : ${e.message}`).join(" ; ");
      throw new Error(`« ${name} » introuvable dans app/static/${failed ? ` (erreurs au chargement : ${failed})` : ""}`);
    }
    return vm.runInContext(name, ctx);
  };
  const state = get("state");
  state.data = { today, items: [], suivi: { items: {} }, reglages: {}, fiches: {} };
  return { ctx, errors, has, get, state };
}
