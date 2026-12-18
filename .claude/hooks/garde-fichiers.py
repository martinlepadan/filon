#!/usr/bin/env python3
"""Claude Code hook (PreToolUse): refuses a read, a search, a write or a shell command that reaches
a protected folder.

Protected, always: donnees/pieces/ and donnees/sauvegardes/ (scanned documents, full copies of the data).
Protected too: every folder listed in .claude/dossiers-proteges.txt (one per line, ~ allowed; this file
is not committed), except the Filon folder itself when it lies inside one of them. That is where to name
the folder that holds the project and also personal documents.

The permission rules of settings.json only see the Read tool: `cat`, `grep -r` or a Python one-liner go
around them. This hook reads the paths written in the command. It is a guard against accidents and against
a web page that gives orders to the veille, not a sandbox: a command built to hide its path can get past it.
"""
from __future__ import annotations

import glob
import itertools
import json
import os
import re
import shlex
import signal
import sys

MAX_FOLDERS = 64           # folders a command may cd into; above, refused (a hook that times out lets the command run)
MAX_GLOB = 500             # glob matches looked at
RECURSIVE = re.compile(r"(^|[\s;&|(])(find|fd|fdfind|rg|ag|tree|du|tar|zip|rsync|locate|updatedb|grep\s+(-\w*[rR]|--recursive)"
                       r"|ls\s+(-\w*R|--recursive)|cp\s+(-\w*[rRa]))\b")


def project_dir(data: dict) -> str:
    return os.path.realpath(os.environ.get("CLAUDE_PROJECT_DIR") or data.get("cwd") or os.getcwd())


def roots(project: str) -> tuple[list[str], list[str]]:
    """(folders protected whole, folders protected except the project)."""
    always = [os.path.join(project, "donnees", "pieces"), os.path.join(project, "donnees", "sauvegardes")]
    listed = []
    try:
        with open(os.path.join(project, ".claude", "dossiers-proteges.txt"), encoding="utf-8") as f:
            for line in f:
                line = line.split("#", 1)[0].strip()
                if line:
                    listed.append(os.path.realpath(os.path.expanduser(os.path.expandvars(line))))
    except OSError:
        pass
    return always, listed


def inside(path: str, root: str) -> bool:
    return path == root or path.startswith(root.rstrip("/") + "/")


def blocked(path: str, project: str, always: list[str], listed: list[str]) -> str | None:
    """The protected folder `path` falls in, or None."""
    path = os.path.realpath(path)
    for root in always:
        if inside(path, root):
            return root
    for root in listed:
        if inside(path, root) and not inside(path, project):
            return root
    return None


def check_path(raw: str, cwd: str, project: str, always: list[str], listed: list[str]) -> str | None:
    raw = os.path.expanduser(os.path.expandvars(raw))
    path = raw if os.path.isabs(raw) else os.path.join(cwd, raw)
    if any(c in raw for c in "*?["):
        matches = list(itertools.islice(glob.iglob(path, recursive=True), MAX_GLOB)) or [path.split("*")[0].split("?")[0].split("[")[0] or "/"]
        return next((r for m in matches if (r := blocked(m, project, always, listed))), None)
    return blocked(path, project, always, listed)


def check_command(cmd: str, cwd: str, project: str, always: list[str], listed: list[str]) -> str | None:
    home = os.path.expanduser("~")
    text = cmd.replace("${HOME}", home).replace("$HOME", home)
    text = re.sub(r"(^|[\s=:'\"(])~(?=/|\s|$)", lambda m: m.group(1) + home, text)
    # 1. a protected folder written out anywhere, even inside a quoted script
    for root in always + listed:
        for m in re.finditer(re.escape(root.rstrip("/")) + r"(?=$|[/\s'\"`;:|&)>])", text):
            rest = re.match(r"[^\s'\"`;|&)>]*", text[m.start():])[0]
            if blocked(rest, project, always, listed):
                return root
    # 2. every word that looks like a path, relative ones included (« .. », « donnees/pieces/x »), read from
    # every folder the command may be in at that point (the one it starts in, and those a cd may lead to).
    # The command is cut on its operators by a lexer that knows quotes: a « ; cd /tmp ; » inside a string is not a cd.
    try:
        lex = shlex.shlex(text.replace("\n", ";"), posix=True, punctuation_chars=True)
        lex.whitespace_split = True
        lex.commenters = ""                                # « a#; cat … » : no comment may hide the rest
        tokens = list(lex)
    except ValueError:                                     # unbalanced quotes (an apostrophe in a heredoc…)
        tokens = None
    segments: list[tuple[list[str], str]] = []
    if tokens is None:                                     # cut without quotes: more pieces, never fewer checks
        parts = re.split(r"(&&|\|\||[;\n|&()])", text)
        unquote = lambda w: re.sub(r"[\\'\"]", "", w)     # noqa: E731  each word checked as written and unquoted
        segments = [(sum(([w, unquote(w)] for w in parts[k].split()), []), parts[k + 1] if k + 1 < len(parts) else "")
                    for k in range(0, len(parts), 2)]
    else:
        current: list[str] = []
        for t in tokens:
            if t and set(t) <= set(";&|()"):
                segments.append((current, t))
                current = []
            else:
                current.append(t)
        segments.append((current, ""))
    # A cd never drops a folder: it only adds the ones it may lead to (as bash reads the path, and as the disk
    # does, through links). Every path is checked from every folder the shell may be in at that point, so a cd
    # that fails, is skipped by a condition, or runs in a subshell cannot hide where a path really points.
    cwds = [cwd]
    for words, _after in segments:
        for here in cwds:
            if (r := check_words(words, text, here, project, always, listed)):
                return r
        if len(words) >= 2 and words[0] in ("cd", "pushd"):
            for target in (os.path.expanduser(w) for w in words[1:] if w != "--"):
                for c in list(cwds):
                    joined = target if os.path.isabs(target) else os.path.join(c, target)
                    cwds += [os.path.normpath(joined), os.path.realpath(joined)]
            cwds = list(dict.fromkeys(cwds))
            if len(cwds) > MAX_FOLDERS:                    # too many to check in time: refused, never let through
                return "(commande trop complexe à vérifier)"
    return None


def check_words(words: list[str], text: str, cwd: str, project: str, always: list[str], listed: list[str]) -> str | None:
    for word in words:
        for part in re.split(r"[=:,]", word) if "=" in word or ":" in word else [word]:
            if part and ("/" in part or part.startswith(".") or part in ("~",)):
                if (r := check_path(part, cwd, project, always, listed)):
                    return r
                full = os.path.realpath(part if os.path.isabs(part) else os.path.join(cwd, part))
                # a folder above a protected one, searched recursively (« find / », « grep -r ~ »)
                if RECURSIVE.search(text) and any(inside(root, full) and not inside(full, project) for root in listed):
                    return next(root for root in listed if inside(root, full))
    return None


def deny(found: str) -> None:
    """Refuse and stop at once. Exit code 2 blocks the tool whatever else was written, and the reason goes to
    Claude on stderr: the refusal does not depend on anything being read on stdout."""
    signal.signal(signal.SIGALRM, signal.SIG_IGN)      # the timer cannot fire in the middle of a refusal
    signal.alarm(0)
    try:
        os.write(2, (f"Dossier protégé ({found}) : Filon n'y touche pas. Si c'est voulu, "
                     "fais-le toi-même, hors de Claude.\n").encode("utf-8"))
    finally:
        os._exit(2)


def main() -> None:
    # Past 6 s (the hook's limit is 10 s, after which the command would run unchecked) the signal handler
    # refuses and exits by itself: no exception that a library could catch and swallow.
    signal.signal(signal.SIGALRM, lambda *_: deny("(vérification trop longue)"))
    signal.alarm(6)
    try:
        data = json.load(sys.stdin)
        tool, args = data.get("tool_name", ""), data.get("tool_input") or {}
        project = project_dir(data)
        cwd = os.path.realpath(data.get("cwd") or project)
        always, listed = roots(project)
        found = None
        if tool == "Bash":
            found = check_command(str(args.get("command", "")), cwd, project, always, listed)
        else:
            for key in ("file_path", "notebook_path", "path"):
                if args.get(key):
                    found = found or check_path(str(args[key]), cwd, project, always, listed)
            if tool == "Glob" and args.get("pattern") and os.path.isabs(str(args["pattern"])):
                found = found or check_path(str(args["pattern"]), cwd, project, always, listed)
    except BaseException:                   # never let a bug in this guard open the door: refused
        deny("(commande non analysable)")
    signal.alarm(0)
    if found:
        deny(found)


if __name__ == "__main__":
    main()
