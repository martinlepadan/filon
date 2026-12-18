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
import json
import os
import re
import shlex
import sys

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
        matches = glob.glob(path, recursive=True)[:500] or [path.split("*")[0].split("?")[0].split("[")[0] or "/"]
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
    # the folders the command may be in at that point: « cd /tmp/x; cat ../y » reads /tmp/y. A cd that may fail
    # or not carry over (missing folder, « || », a pipe, « & ») keeps the old folder too, and each one is checked.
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
    # A cd is only believed (the old folder dropped) in the plainest case: the command was read with its quotes,
    # has no subshell, $( ), backquotes, braces, heredoc or shell keyword (if, for, while…); every part before
    # it is joined by « ; » (so the cd surely runs); it names one existing folder, by an absolute or ./ path
    # (CDPATH cannot send it elsewhere); and it is followed by « && » (the rest runs only if it worked). Any other cd adds its folder to those checked: a path must be allowed from every folder
    # the shell may be in.
    plain = (tokens is not None and "`" not in text and "$(" not in text and "<<" not in text
             and not any(t in ("(", ")", "{", "}") or t in SHELL_WORDS for t in tokens))
    cwds = [cwd]
    runs_surely = True                                     # every separator so far was « ; »
    for words, after in segments:
        for here in cwds:
            if (r := check_words(words, text, here, project, always, listed)):
                return r
        if len(words) >= 2 and words[0] in ("cd", "pushd"):
            rest = words[1:]
            while rest[:-1] and rest[0] in ("-L", "-P", "-e", "-@"):
                rest = rest[1:]
            if rest[:-1] == ["--"]:
                rest = rest[1:]
            # one operand and nothing else; a path that CDPATH cannot redirect; the next part runs only if cd worked
            one = len(rest) == 1 and not rest[0].startswith("-")
            target = os.path.expanduser(rest[-1])
            new = [os.path.realpath(target if os.path.isabs(target) else os.path.join(c, target)) for c in cwds]
            sure = (plain and runs_surely and one and after in ("&&", "")
                    and (os.path.isabs(target) or target.startswith(("./", "../")))
                    and all(os.path.isdir(n) and os.access(n, os.X_OK) for n in new))
            cwds = list(dict.fromkeys(new if sure else cwds + new))
        runs_surely = runs_surely and after in (";", "")
    return None


SHELL_WORDS = {"if", "then", "else", "elif", "fi", "for", "while", "until", "do", "done", "case", "esac",
               "select", "function", "!", "time", "coproc"}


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


def main() -> None:
    data = json.load(sys.stdin)
    tool, args = data.get("tool_name", ""), data.get("tool_input") or {}
    project = project_dir(data)
    cwd = os.path.realpath(data.get("cwd") or project)
    always, listed = roots(project)
    found = None
    try:
        if tool == "Bash":
            found = check_command(str(args.get("command", "")), cwd, project, always, listed)
        else:
            for key in ("file_path", "notebook_path", "path"):
                if args.get(key):
                    found = found or check_path(str(args[key]), cwd, project, always, listed)
            if tool == "Glob" and args.get("pattern") and os.path.isabs(str(args["pattern"])):
                found = found or check_path(str(args["pattern"]), cwd, project, always, listed)
    except Exception:                       # never let a bug in this guard open the door: refuse if in doubt
        blob = json.dumps(args)
        if ".." in blob or any(root in blob for root in always + listed):
            found = "(chemin non analysable)"
    if found:
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse", "permissionDecision": "deny",
            "permissionDecisionReason": f"Dossier protégé ({found}) : Filon n'y touche pas. Si c'est voulu, "
                                        "fais-le toi-même, hors de Claude."}}, ensure_ascii=False))


if __name__ == "__main__":
    main()
