#!/usr/bin/env python3
"""Filon dans sa propre fenêtre (GTK 4 + WebKit), sans navigateur.

Le serveur de Filon tourne dans le même processus et s'arrête avec la fenêtre.
S'il tourne déjà (lancé ailleurs), la fenêtre s'en sert tel quel.
Les liens vers l'extérieur (offres, pages publiques) s'ouvrent dans le navigateur habituel.
Rien ne sort de l'ordinateur : la fenêtre ne charge que http://localhost.

  python3 app/fenetre.py              ouvre Filon
  python3 app/fenetre.py --fiche o-12 ouvre Filon sur une fiche (les notifications s'en servent) ;
                                      si la fenêtre est déjà ouverte, elle y va
  python3 app/fenetre.py --selftest   ouvre, vérifie que l'app a démarré, affiche le résultat, ferme

Raccourcis de la fenêtre : Ctrl+Q quitter, Ctrl+W fermer, Ctrl+R ou F5 recharger (après avoir enregistré
ce qui est en cours de saisie), Ctrl+F chercher dans la page, Ctrl+P imprimer,
Ctrl+plus, Ctrl+moins, Ctrl+0 pour le zoom (gardé d'une fois sur l'autre, avec la taille de la fenêtre).

Si GTK 4, libadwaita ou WebKitGTK 6 manquent (retirés depuis l'installation, autre python3),
Filon s'ouvre dans le navigateur par app/launch.sh, avec une notification qui le dit.

Si le défilement se fige pendant un geste au pavé tactile : le rendu DMA-BUF de WebKit est coupé par défaut
(voir plus bas) ; FILON_DMABUF=1 python3 app/fenetre.py le remet, pour comparer.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import threading
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

# WebKitGTK's DMA-BUF renderer can freeze the picture during a continuous input on laptops with
# two GPUs (Intel + NVIDIA): the column only moves once the touchpad gesture ends. Shared memory
# rendering is as smooth for Filon. FILON_DMABUF=1 goes back to the default. Must be set before WebKit starts.
if os.environ.get("FILON_DMABUF") != "1":
    os.environ.setdefault("WEBKIT_DISABLE_DMABUF_RENDERER", "1")


def open_in_browser(reason: str) -> None:
    """No GTK 4, libadwaita or WebKitGTK 6: say so, then hand over to launch.sh (server + usual browser).
    The menu entry still points here, and without a terminal a bare traceback would show nothing."""
    message = (f"La fenêtre de Filon ne peut pas s'ouvrir ({reason}) : Filon s'ouvre dans ton navigateur. "
               "Relance ./install.sh pour que le menu y mène directement, ou réinstalle GTK 4 et WebKitGTK 6.")
    print(message, file=sys.stderr)
    if "--selftest" in sys.argv:
        sys.exit(1)
    if shutil.which("notify-send"):
        try:
            subprocess.run(["notify-send", "-a", "Filon", "Filon s'ouvre dans le navigateur", message], timeout=5,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except (OSError, subprocess.SubprocessError):
            pass
    args = sys.argv[1:]
    card = args[args.index("--fiche") + 1] if "--fiche" in args[:-1] else ""
    launcher = Path(__file__).resolve().with_name("launch.sh")
    os.execvp("bash", ["bash", str(launcher), *([f"?fiche={card}"] if re.fullmatch(r"[oc]-[a-z0-9-]+", card) else [])])


try:
    import gi

    gi.require_version("Gtk", "4.0")
    gi.require_version("Adw", "1")
    gi.require_version("WebKit", "6.0")
    from gi.repository import Adw, Gdk, Gio, GLib, Gtk, WebKit
except (ImportError, ValueError) as e:   # ValueError: « Namespace WebKit not available »
    open_in_browser(str(e) or type(e).__name__)

sys.path.insert(0, str(Path(__file__).resolve().parent))
import server  # noqa: E402

APP_ID = "io.filon.Filon"          # also StartupWMClass in the .desktop file, so the dock shows the Filon icon
BASE = f"http://localhost:{server.PORT}"
DATA = Path(GLib.get_user_data_dir()) / "filon"       # WebKit storage: the theme chosen in the app, etc.
CACHE = Path(GLib.get_user_cache_dir()) / "filon"
PREFS = Path(GLib.get_user_config_dir()) / "filon" / "fenetre.json"
ZOOMS = [0.67, 0.75, 0.8, 0.9, 1.0, 1.1, 1.25, 1.5, 1.75, 2.0]
# --paper and --ink of style.css: the view is painted with the page's own background before its first
# frame (no white flash in dark mode), and the « Filon ne répond pas » page uses them too
PAPER = {False: "#e3e1da", True: "#1a1918"}
INK = {False: "#141414", True: "#e8e5dd"}
# Run before a reload or closing: what is being typed is saved first. False when the page is not Filon's.
FLUSH = "if (typeof flushSaves !== 'function') return false; await flushSaves(); return true;"


def alive() -> bool:
    try:
        with urllib.request.urlopen(f"{BASE}/api/ping", timeout=1) as r:
            return r.status == 200
    except OSError:
        return False


def start_server() -> ThreadingHTTPServer | None:
    """Start Filon's server in a thread, unless one already answers. None when an existing one is reused."""
    if alive():
        return None
    server.ensure_data()       # a fresh clone: create donnees/ and the empty CSV files
    server.sauvegarde.daily()  # the day's copy of the data, as server.py does at startup
    srv = ThreadingHTTPServer(("127.0.0.1", server.PORT), server.Handler)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, name="filon-server", daemon=True).start()
    return srv


def load_prefs() -> dict:
    try:
        data = json.loads(PREFS.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_prefs(prefs: dict) -> None:
    try:
        PREFS.parent.mkdir(parents=True, exist_ok=True)
        PREFS.write_text(json.dumps(prefs), encoding="utf-8")
    except OSError:
        pass   # losing the window size is not worth an error


class Filon(Adw.Application):
    def __init__(self, selftest: bool):
        flags = Gio.ApplicationFlags.HANDLES_COMMAND_LINE | (Gio.ApplicationFlags.NON_UNIQUE if selftest else 0)
        super().__init__(application_id=APP_ID, flags=flags)
        self.fiche: str | None = None   # a card to open (--fiche), from a notification
        self.selftest = selftest
        self.window: Gtk.ApplicationWindow | None = None
        self.view: WebKit.WebView | None = None
        self.srv: ThreadingHTTPServer | None = None
        self.closing = False
        self.asking = False             # waiting for the page before closing
        self.dialog: Adw.AlertDialog | None = None
        self.reload_guard = 0           # a reload waiting for the page to save
        self.search: Gtk.SearchBar | None = None
        self.prefs = load_prefs()
        self.opened_outside: list[str] = []   # selftest: links that would have opened in the browser
        self.report: dict = {}

    # ---------- start ----------
    def do_command_line(self, cmdline):
        args = cmdline.get_arguments()
        if "--fiche" in args:
            i = args.index("--fiche")
            card = args[i + 1] if i + 1 < len(args) else ""
            self.fiche = card if server.ID_RE.fullmatch(card) else None
        self.activate()
        return 0

    def do_activate(self):
        if self.window:   # second launch (menu, notification): show the open window
            if self.fiche:
                self.view.evaluate_javascript(f"window.filonOpen && window.filonOpen({json.dumps(self.fiche)})", -1)
                self.fiche = None
            self.window.present()
            return
        try:
            self.srv = start_server()
        except OSError as e:   # port taken by something that is not Filon
            return self.fail(f"Le port {server.PORT} est occupé ({e.strerror}). Ferme l'autre programme ou change VEILLE_PORT.")
        self.build_window()
        if self.srv:                     # the « + Filon » bookmark sends its ad here rather than to a browser tab
            server.WINDOW_CAPTURE = self.capture_from_browser
        self.view.load_uri(BASE + (f"/?fiche={self.fiche}" if self.fiche else "/"))
        self.fiche = None
        self.window.present()
        if self.selftest:
            GLib.timeout_add(25000, self.selftest_timeout)

    def capture_from_browser(self, raw: str) -> bool:
        """Called from a server thread: the ad goes to the page, in the GTK thread, and the window comes up."""
        if not self.view or self.closing:
            return False
        GLib.idle_add(self.show_capture, raw)
        return True

    def show_capture(self, raw: str) -> bool:
        if self.view:
            self.view.evaluate_javascript(f"window.filonCapture && window.filonCapture({json.dumps(raw)})", -1)
            self.window.present()
        return False

    def fail(self, message: str):
        print(message, file=sys.stderr)
        win = Gtk.ApplicationWindow(application=self, title="Filon")
        label = Gtk.Label(label=message, wrap=True, margin_top=24, margin_bottom=24, margin_start=24, margin_end=24)
        win.set_child(label)
        win.present()

    def build_window(self):
        win = Gtk.ApplicationWindow(application=self, title="Filon")
        win.set_default_size(self.prefs.get("width", 1440), self.prefs.get("height", 920))
        if self.prefs.get("maximized"):
            win.maximize()
        win.connect("close-request", self.on_close_request)

        session = WebKit.NetworkSession.new(str(DATA / "webkit"), str(CACHE / "webkit"))
        view = WebKit.WebView(network_session=session)
        settings = view.get_settings()
        settings.set_enable_developer_extras(False)
        settings.set_javascript_can_open_windows_automatically(False)
        settings.set_enable_back_forward_navigation_gestures(False)
        view.set_zoom_level(self.prefs.get("zoom", 1.0))
        view.connect("decide-policy", self.on_decide_policy)
        view.connect("create", lambda *_: None)          # never a second WebKit window
        view.connect("close", lambda _v: self.request_close())   # window.close() from the page
        view.connect("load-failed", self.on_load_failed)
        view.connect("web-process-terminated", lambda v, _r: v.reload())
        view.connect("load-changed", self.on_load_changed)
        if self.selftest:
            view.connect("load-changed", self.on_selftest_load)
        view.set_vexpand(True)
        self.window, self.view = win, view
        self.paint_background()
        Adw.StyleManager.get_default().connect("notify::dark", self.paint_background)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        box.append(self.build_search())
        box.append(view)
        win.set_child(box)
        self.add_actions()

    def build_search(self) -> Gtk.SearchBar:
        """Ctrl+F: a search bar over the page. Enter goes to the next match, Shift+Enter to the previous one."""
        entry = Gtk.SearchEntry(placeholder_text="Chercher dans la page", hexpand=True)
        bar = Gtk.SearchBar(child=entry, show_close_button=True)
        bar.connect_entry(entry)
        find = self.view.get_find_controller()
        options = WebKit.FindOptions.CASE_INSENSITIVE | WebKit.FindOptions.WRAP_AROUND

        def changed(e):
            e.remove_css_class("error")
            if e.get_text():
                find.search(e.get_text(), options, 1000)
            else:
                find.search_finish()

        def key(_ctrl, keyval, _code, mods):
            if keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter) and mods & Gdk.ModifierType.SHIFT_MASK:
                find.search_previous()
                return True
            return False

        entry.connect("search-changed", changed)
        entry.connect("activate", lambda _e: find.search_next())
        entry.connect("next-match", lambda _e: find.search_next())
        entry.connect("previous-match", lambda _e: find.search_previous())
        entry.connect("stop-search", lambda _e: bar.set_search_mode(False))
        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", key)
        entry.add_controller(keys)
        find.connect("failed-to-find-text", lambda _f: entry.add_css_class("error"))
        find.connect("found-text", lambda _f, _n: entry.remove_css_class("error"))

        def toggled(b, _param):
            if not b.get_search_mode():
                find.search_finish()
                self.view.grab_focus()
        bar.connect("notify::search-mode-enabled", toggled)
        self.search = bar
        self.search_entry = entry
        return bar

    def add_actions(self):
        def act(name, callback, accels):
            a = Gio.SimpleAction.new(name, None)
            a.connect("activate", lambda *_: callback())
            self.add_action(a)
            self.set_accels_for_action(f"app.{name}", accels)
        act("quit", self.request_close, ["<Control>q"])
        act("close", self.request_close, ["<Control>w"])
        act("reload", self.reload_page, ["<Control>r", "F5"])
        act("find", self.open_search, ["<Control>f"])
        act("print", self.print_page, ["<Control>p"])
        act("zoom-in", lambda: self.zoom(+1), ["<Control>plus", "<Control>equal", "<Control>KP_Add"])
        act("zoom-out", lambda: self.zoom(-1), ["<Control>minus", "<Control>KP_Subtract"])
        act("zoom-reset", lambda: self.zoom(0), ["<Control>0", "<Control>KP_0"])

    # ---------- theme ----------
    def dark(self) -> bool:
        """The theme the page shows: the one chosen in Filon (remembered), else the system's."""
        theme = self.prefs.get("theme")
        if theme in ("light", "dark"):
            return theme == "dark"
        return Adw.StyleManager.get_default().get_dark()

    def paint_background(self, *_args):
        rgba = Gdk.RGBA()
        rgba.parse(PAPER[self.dark()])
        self.view.set_background_color(rgba)

    def on_load_changed(self, view, event):
        """Once a page is there, remember the theme chosen in it, for the background of the next start."""
        if event != WebKit.LoadEvent.FINISHED:
            return

        def got(v, result):
            try:
                value = v.call_async_javascript_function_finish(result)
            except GLib.Error:
                return
            self.prefs["theme"] = value.to_string() if value.is_string() else "auto"
            self.paint_background()
        view.call_async_javascript_function("return localStorage.getItem('filon-theme');", -1, None, None, None, None, got)

    # ---------- behaviour ----------
    def reload_page(self):
        """Ctrl+R, F5: what is being typed is saved first, as when closing (the page's own pagehide save
        can be cut short by the reload). The « ne répond pas » page goes back to Filon instead."""
        if self.reload_guard:
            return
        self.reload_guard = GLib.timeout_add(2000, self.do_reload)   # a page that does not answer
        self.view.call_async_javascript_function(FLUSH, -1, None, None, None, None, self.on_flushed)

    def on_flushed(self, view, result):
        try:
            is_filon = view.call_async_javascript_function_finish(result).to_boolean()
        except GLib.Error:
            is_filon = True
        if not self.reload_guard:      # too late: already reloaded
            return
        GLib.source_remove(self.reload_guard)
        self.do_reload(is_filon)

    def do_reload(self, is_filon: bool = True):
        self.reload_guard = 0
        if is_filon:
            self.view.reload()
        else:
            self.view.load_uri(BASE + "/")
        return False

    def open_search(self):
        self.search.set_search_mode(True)
        self.search_entry.grab_focus()
        self.search_entry.select_region(0, -1)

    def print_page(self):
        if not self.selftest:
            WebKit.PrintOperation.new(self.view).run_dialog(self.window)

    def zoom(self, step: int):
        cur = self.view.get_zoom_level()
        if step == 0:
            new = 1.0
        else:
            i = min(range(len(ZOOMS)), key=lambda k: abs(ZOOMS[k] - cur))
            new = ZOOMS[max(0, min(len(ZOOMS) - 1, i + step))]
        self.view.set_zoom_level(new)

    def on_decide_policy(self, _view, decision, kind):
        """Pages of Filon stay in the window; any other address opens in the usual browser."""
        if kind not in (WebKit.PolicyDecisionType.NAVIGATION_ACTION, WebKit.PolicyDecisionType.NEW_WINDOW_ACTION):
            return False
        uri = decision.get_navigation_action().get_request().get_uri()
        if kind == WebKit.PolicyDecisionType.NAVIGATION_ACTION and (uri.startswith(BASE + "/") or uri == BASE or uri.startswith("about:")):
            return False
        decision.ignore()
        if uri.startswith(("http://", "https://", "mailto:")) and not uri.startswith(BASE):
            self.open_outside(uri)
        return True

    def open_outside(self, uri: str):
        if self.selftest:
            self.opened_outside.append(uri)
            return
        Gtk.UriLauncher.new(uri).launch(self.window, None, None, None)

    def on_load_failed(self, view, _event, uri, error):
        if not uri.startswith(BASE):
            return False
        dark = self.dark()
        scheme = "dark" if dark else "light"
        view.load_html(f"""<!doctype html><meta charset="utf-8"><meta name="color-scheme" content="{scheme}">
            <body style="font:16px system-ui;padding:40px;max-width:560px;background:{PAPER[dark]};color:{INK[dark]}">
            <h1 style="font-weight:600">Filon ne répond pas</h1>
            <p>Le serveur local n'a pas répondu ({GLib.markup_escape_text(error.message)}).</p>
            <p><a href="{BASE}/" style="color:inherit">Réessayer</a> (Ctrl+R) ou ferme puis rouvre Filon.</p></body>""", BASE + "/")
        return True

    # ---------- closing: save what is being typed, ask if the profile is not saved ----------
    def request_close(self):
        if self.closing or not self.view:
            if self.window:
                self.window.close()
            return
        if self.asking:
            return
        self.asking = True
        # if the page does not answer (broken, still loading), close anyway after 4 s
        self.close_guard = GLib.timeout_add(4000, self.finish_close)
        self.view.call_async_javascript_function(
            "if (typeof flushSaves === 'function') await flushSaves();"
            "return JSON.stringify({ dirty: typeof profilDirty !== 'undefined' && profilDirty,"
            " theme: localStorage.getItem('filon-theme') });",
            -1, None, None, None, None, self.on_page_ready_to_close)

    def on_close_request(self, _win):
        if self.closing or not self.view:
            return False
        self.request_close()
        return True                     # wait for the page

    def on_page_ready_to_close(self, view, result):
        if not self.asking:
            return
        GLib.source_remove(self.close_guard)
        try:
            page = json.loads(view.call_async_javascript_function_finish(result).to_string())
            dirty = page.get("dirty") is True
            self.prefs["theme"] = page.get("theme") or "auto"   # the theme picked in the app, for the next start
        except (GLib.Error, ValueError, AttributeError):
            dirty = False
        if not dirty:
            return self.finish_close()
        dialog = Adw.AlertDialog(heading="Profil non enregistré",
                                 body="Le profil a des modifications non enregistrées. Quitter quand même ?")
        dialog.add_response("rester", "Rester")
        dialog.add_response("quitter", "Quitter sans enregistrer")
        dialog.set_response_appearance("quitter", Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.set_default_response("rester")
        dialog.set_close_response("rester")
        self.dialog = dialog
        dialog.connect("response", self.on_dialog_answer)   # Échap answers « rester » too
        dialog.present(self.window)

    def on_dialog_answer(self, _dialog, response):
        self.dialog = None
        if response == "quitter":
            self.finish_close()
        else:
            self.asking = False

    def finish_close(self):
        self.asking = False
        self.closing = True
        self.remember_window()
        self.window.close()
        return False

    def remember_window(self):
        win = self.window
        prefs = {"zoom": round(self.view.get_zoom_level(), 2), "maximized": win.is_maximized(),
                 "theme": self.prefs.get("theme", "auto")}
        if not win.is_maximized():
            prefs["width"], prefs["height"] = win.get_width(), win.get_height()
        else:
            prefs["width"], prefs["height"] = self.prefs.get("width", 1440), self.prefs.get("height", 920)
        if not self.selftest:
            save_prefs(prefs)

    def do_shutdown(self):
        server.WINDOW_CAPTURE = None
        if self.srv:
            self.srv.shutdown()
            self.srv.server_close()
        Adw.Application.do_shutdown(self)

    # ---------- selftest ----------
    # 1. the app boots and a link to another site goes to the browser
    # 2. a note typed just before closing is saved (pending autosave flushed)
    # 3. an unsaved profile makes the window ask; « Rester » keeps it open
    # 4. a note typed just before Ctrl+R is saved too
    def on_selftest_load(self, view, event):
        if event == WebKit.LoadEvent.FINISHED and not self.report:
            GLib.timeout_add(1500, self.selftest_step1)

    def js(self, body, then):
        self.view.call_async_javascript_function(body, -1, None, None, None, None,
                                                 lambda v, r: then(json.loads(v.call_async_javascript_function_finish(r).to_string())))

    def selftest_step1(self):
        self.js("""
          const link = document.createElement('a');
          link.href = 'https://example.org/offre'; link.target = '_blank'; link.rel = 'noopener';
          document.body.append(link); link.click(); link.remove();
          openPanel('o-2'); await new Promise(r => setTimeout(r, 300));
          const notes = document.querySelector('#notes');
          notes.value = (notes.value ? notes.value + ' ' : '') + 'note-autotest';
          notes.dispatchEvent(new Event('input'));
          profilDirty = true;
          return JSON.stringify({ title: document.title, items: state.data.items.length,
            fiches: Object.keys(state.data.fiches).length, attente: pending.size });""", self.selftest_step2)
        return False

    def selftest_step2(self, value):
        self.report.update(value)
        self.request_close()                     # profile dirty: the dialog must come up
        GLib.timeout_add(1500, self.selftest_step3)

    def selftest_step3(self):
        self.report["dialogue_profil"] = self.dialog is not None
        dialog = self.dialog
        if dialog:                               # what Échap does: answer « Rester », then the dialog goes
            dialog.emit("response", "rester")
            dialog.force_close()
        GLib.timeout_add(500, self.selftest_step4)
        return False

    def selftest_step4(self):
        self.report["reste_ouverte"] = not self.closing and self.window.is_visible()
        self.js("""profilDirty = false;
          return JSON.stringify({ note_enregistree: (entry('o-2').notes || '').includes('note-autotest'), attente: pending.size });""",
                self.selftest_reload)
        return False

    def selftest_reload(self, value):
        self.report.update(value)
        self.js("""openPanel('o-2'); await new Promise(r => setTimeout(r, 300));
          const notes = document.querySelector('#notes');
          notes.value += ' note-rechargement';
          notes.dispatchEvent(new Event('input'));
          return JSON.stringify({ attente_avant_rechargement: pending.size });""", self.selftest_reload2)

    def selftest_reload2(self, value):
        self.report.update(value)
        self.reload_page()                       # Ctrl+R right after typing, before the autosave
        GLib.timeout_add(3000, self.selftest_after_reload)

    def selftest_after_reload(self):
        self.js("""return JSON.stringify({ note_gardee_au_rechargement: (entry('o-2').notes || '').includes('note-rechargement') });""",
                self.selftest_step5)
        return False

    def selftest_step5(self, value):
        self.report.update(value)
        self.report["serveur"] = "intégré" if self.srv else "déjà lancé, réutilisé"
        self.report["liens_externes"] = self.opened_outside
        print(json.dumps(self.report, ensure_ascii=False))
        self.request_close()

    def selftest_timeout(self):
        if not self.closing:
            print(json.dumps({"erreur": "auto-test inachevé en 25 s", **self.report}, ensure_ascii=False))
            self.quit()
        return False


def main() -> int:
    selftest = "--selftest" in sys.argv
    return Filon(selftest).run(sys.argv)


if __name__ == "__main__":
    sys.exit(main())
