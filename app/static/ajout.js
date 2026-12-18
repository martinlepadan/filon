"use strict";
/* The « + Filon » bookmark opens this page with the ad in the address (#capture=…).
   Filon's window is open: the ad goes to it, and this tab closes. Otherwise: Filon opens here, in the browser.
   Nothing is added yet: the add form opens filled, and waits for « Ajouter ». */
(async () => {
  const hash = location.hash;
  if (!hash.startsWith("#capture=")) { location.replace("/"); return; }
  let raw = "";
  try { raw = decodeURIComponent(hash.slice(9)); } catch { location.replace("/" + hash); return; }
  try {
    const res = await fetch("/api/vers-fenetre", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ capture: raw }) });
    if (res.ok && (await res.json()).fenetre) {
      history.replaceState(null, "", "/ajout.html");
      document.getElementById("msg").textContent = "Annonce envoyée à la fenêtre de Filon : vérifie le formulaire, puis « Ajouter ». Tu peux fermer cet onglet.";
      setTimeout(() => window.close(), 1200);     // works when the bookmark opened this tab
      return;
    }
  } catch { /* old server, or no answer: Filon in the browser */ }
  location.replace("/" + hash);
})();
