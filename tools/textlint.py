#!/usr/bin/env python3
"""textlint: leftovers, tics, banned words and re-told passages (lists/textlint.json).

    python3 tools/textlint.py [files...] [--project DIR] [--summary] [--counts]

Exit code 0 when clean, 1 when anything is flagged. Report-only: it never rewrites the text.

What it flags
  comment        an HTML comment that isn't a directive the tools read (<!-- @name ... -->, with name in "directives"):
                 a note to self left in the text
  heading-note   a note to self in a heading: "(TBD)", "(draft)", "TODO", "??"
  <tic id>       a construction from "tics", when it repeats more than its limit in a chapter. A chapter may hold
                 `limit` uses, or `rate` uses per 10,000 words, whichever is more (limit 0 and rate 0: banned outright)
  <banned id>    a word from one of the "banned" groups (say "workshop": words about the making of the text, such as
                 "placeholder" or "first draft", which a reader should never meet). A group's "exempt_headings" pattern
                 opens a stretch where its words are the subject (a section for contributors), running to the next
                 heading of the same or a higher level
  <repeat id>    a stock passage from "repeats", told more than its limit in one file. A line counts once
  sentence-twice the same sentence (six words or more) twice in one paragraph
JSON data files (kit.toml writing.data) are read as their string values, held to the tics at limit 0 and the banned words.

A chapter is everything under one level-1 heading. Deliberate exceptions go in lists/allow.json under "textlint":
{"rule": "<rule id>", "text": "<exact text on the line>", "why": "<reason>"}. Keep the list short, with reasons.
"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lintlib  # noqa: E402

COMMENT = re.compile(r"<!--.*?-->", re.S)
HEADING_NOTE = re.compile(r"\((to be|to come|tbd|todo|draft|wip|placeholder|fill in|check|needs)\b"
                          r"|\b(TODO|TBD|FIXME|XXX|TK)\b|\?\?", re.I)
SENT_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z*“\"])")
HINTS = {
    "comment": "a leftover note: take it out, or make it a directive the tools read",
    "heading-note": "a note to self in a heading: settle it, then take the note out",
    "sentence-twice": "the same sentence twice in a paragraph: keep one",
}


def rx(e, key="re"):
    return re.compile(e[key], re.I if "i" in e.get("flags", "") else 0)


def load(kit):
    d = kit.list("textlint", {}) or {}
    for t in d.get("tics", []) + d.get("repeats", []):
        t["_re"] = rx(t)
    for g in d.get("banned", []):
        g["_re"] = re.compile("|".join(g["words"]), re.I if "i" in g.get("flags", "") else 0)
        g["_exempt"] = re.compile(g["exempt_headings"]) if g.get("exempt_headings") else None
    return d


def lint_file(path, kit, d, allow, flags, counts):
    raw = open(path, encoding="utf-8").read()
    directives = set(d.get("directives", []))
    for m in COMMENT.finditer(raw):
        n = raw.count("\n", 0, m.start()) + 1
        c = m.group(0)
        dm = re.match(r"<!--\s*@(\w+)", c)
        if dm and dm.group(1) in directives:
            continue
        if not lintlib.allowed(allow, "comment", c):
            flags.append((path, n, "comment", ("unknown directive @%s (add it to \"directives\" if a tool reads it)" % dm.group(1))
                          if dm else "leftover comment (not a directive)", c[:150]))
    lines = lintlib.kit_lines(kit, path)
    for ln in lines:
        if ln.kind == "heading" and HEADING_NOTE.search(ln.text) and not lintlib.allowed(allow, "heading-note", ln.text):
            flags.append((path, ln.no, "heading-note", "note to self in a heading", ln.text))
    prose = [ln for ln in lines if ln.kind in ("text", "table", "heading") and ln.prints]
    # tics, per chapter
    chapters = {}
    for ln in prose:
        chapters.setdefault(ln.chapter or "(front)", []).append(ln)
    for title, lns in chapters.items():
        words = sum(len(ln.text.split()) for ln in lns)
        for t in d.get("tics", []):
            hits = [(ln, m) for ln in lns for m in t["_re"].finditer(ln.text) if not lintlib.allowed(allow, t["id"], ln.text)]
            cap = max(t.get("limit", 0), int(t.get("rate", 0) * words / 10000.0))
            counts.append((path, title, t["id"], len(hits), cap))
            if len(hits) > cap:
                for ln, m in hits:
                    flags.append((path, ln.no, t["id"], '%s: %d in "%s" (limit %d)' % (t["label"], len(hits), title, cap),
                                  lintlib.excerpt(ln.text, m.start(), m.end())))
    # banned words, with exempt stretches
    for g in d.get("banned", []):
        level = None
        for ln in lines:
            if ln.kind == "heading":
                if level is not None and ln.level <= level:
                    level = None
                if level is None and g["_exempt"] and g["_exempt"].search(ln.text):
                    level = ln.level
            if level is not None or not ln.prints or ln.kind in ("comment", "fence"):
                continue
            for m in g["_re"].finditer(ln.text):
                if not lintlib.allowed(allow, g["id"], ln.text):
                    flags.append((path, ln.no, g["id"], "%s: '%s'" % (g["label"], m.group(0)), lintlib.excerpt(ln.text, m.start(), m.end())))
    # repeats, per file
    for r in d.get("repeats", []):
        hits = [(ln, m) for ln in prose for m in [r["_re"].search(ln.text)] if m and not lintlib.allowed(allow, r["id"], ln.text)]
        if len(hits) > r.get("limit", 1):
            for ln, m in hits:
                flags.append((path, ln.no, r["id"], "%s: told %d times in this file (limit %d)" % (r["label"], len(hits), r.get("limit", 1)),
                              lintlib.excerpt(ln.text, m.start(), m.end())))
    # sentence-twice, per paragraph
    para, start = [], None
    for ln in lines + [None]:
        if ln is not None and ln.kind == "text" and ln.text.strip() and ln.prints:
            para.append(ln)
            continue
        seen = {}
        for pl in para:
            for s in SENT_SPLIT.split(pl.text):
                k = " ".join(re.sub(r"[^\w\s]", "", s.lower()).split())
                if len(k.split()) < 6:
                    continue
                if k in seen and not lintlib.allowed(allow, "sentence-twice", pl.text):
                    flags.append((path, pl.no, "sentence-twice", "the same sentence as line %d" % seen[k], s.strip()[:150]))
                seen.setdefault(k, pl.no)
        para = []


def lint_data(path, d, allow, flags):
    for no, text in lintlib.json_strings(path):
        for t in d.get("tics", []):
            for m in t["_re"].finditer(text):
                if not lintlib.allowed(allow, t["id"], text):
                    flags.append((path, no, t["id"], "%s in a data file (limit 0)" % t["label"], lintlib.excerpt(text, m.start(), m.end())))
        for g in d.get("banned", []):
            for m in g["_re"].finditer(text):
                if not lintlib.allowed(allow, g["id"], text):
                    flags.append((path, no, g["id"], "%s in a data file: '%s'" % (g["label"], m.group(0)), lintlib.excerpt(text, m.start(), m.end())))


def main(argv):
    got = lintlib.cli(argv, __doc__)
    if got is None:
        return 0
    kit, files, opts = got
    d, allow = load(kit), kit.allow("textlint")
    flags, counts = [], []
    for p in files:
        if not os.path.exists(p):
            print("textlint: no such file: %s" % p)
            return 2
        lint_file(p, kit, d, allow, flags, counts)
    for p in kit.data_files:
        lint_data(p, d, allow, flags)
    if opts.get("--counts"):
        for p, title, tid, n, cap in counts:
            if n:
                print("%s: %-28s %-16s %d (limit %d)" % (lintlib.shown_path(kit, p), title[:28], tid, n, cap))
    hints = dict(HINTS)
    hints.update({x["id"]: x.get("hint", x["label"]) for x in d.get("tics", []) + d.get("banned", []) + d.get("repeats", [])})
    return lintlib.report(kit, "textlint", flags, opts, hints)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
