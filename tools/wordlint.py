#!/usr/bin/env python3
"""wordlint: hold the text to the project's own word list (lists/wording.json).

    python3 tools/wordlint.py [files...] [--project DIR] [--summary] [--watch] [--only CODE[,CODE]]

Exit code 0 when clean, 1 when anything is flagged, 2 on a usage error. Report-only: it never rewrites the text.

Every entry in lists/wording.json is one word or phrase the project has decided against, with the form to use
instead and the reason. Each entry has a `code` (a short family name you choose, such as W1 for an outdated term or
P1 for a perspective default) and these fields:
  id, code, re     a slug, its family, and the pattern (a Python regular expression, matched within one line)
  form             what to write instead (printed with the flag)
  why              the reason, and where the decision was made (a review, a style guide)
  not_line         a pattern; a line that matches it is let through
  not_in_headings, not_in_tables, not_in_parens, skip_quoted     skip those places
  skip_under       headings; everything under one of them is skipped
  data             true: the entry is also checked in the JSON data files (kit.toml writing.data)
  watch            true: counted and shown with --watch; never fails
  limit_per_chapter  N: the phrase is allowed N times a chapter (a habit, not a mistake); over that, every use flags
A deliberate use goes in lists/allow.json under "wordlint", with the exact text and the reason.

A new word found by a review: add an entry in the same pass as the fix. That is the whole point.
"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lintlib  # noqa: E402


def load(kit):
    data = kit.list("wording", {"entries": []}) or {"entries": []}
    for e in data["entries"]:
        e["_re"] = re.compile(e["re"])
        e["_not"] = re.compile(e["not_line"]) if e.get("not_line") else None
        e["_skip"] = set(e.get("skip_under", []))
    return data


def in_parens(text, pos):
    return text.count("(", 0, pos) > text.count(")", 0, pos)


def in_quotes(text, s, e):
    if text.count('"', 0, s) % 2 == 1:
        return True
    return text.rfind("“", 0, s) > text.rfind("”", 0, s)


def hits(e, text):
    if e["_not"] and e["_not"].search(text):
        return
    for m in e["_re"].finditer(text):
        if e.get("not_in_parens") and in_parens(text, m.start()):
            continue
        if e.get("skip_quoted") and in_quotes(text, m.start(), m.end()):
            continue
        yield m


def lint_text(path, lines, data, allow, flags, watch):
    per_chapter = {}        # (entry id, chapter) -> [(line, match)]
    for ln in lines:
        if ln.kind in ("comment", "fence") or not ln.prints:
            continue
        for e in data["entries"]:
            if e.get("not_in_headings") and ln.kind == "heading":
                continue
            if e.get("not_in_tables") and ln.kind == "table":
                continue
            if e["_skip"] and any(h in e["_skip"] for h in ln.heads):
                continue
            for m in hits(e, ln.text):
                if lintlib.allowed(allow, e["id"], ln.text) or lintlib.allowed(allow, e["code"], ln.text):
                    continue
                if e.get("limit_per_chapter") is not None:
                    per_chapter.setdefault((e["id"], ln.chapter), []).append((ln, m, e))
                    continue
                item = (path, ln.no, e["code"], "%s: '%s'. Write: %s" % (e["id"], m.group(0), e["form"]),
                        lintlib.excerpt(ln.text, m.start(), m.end()))
                (watch if e.get("watch") else flags).append(item)
    for (eid, chapter), got in per_chapter.items():
        e = got[0][2]
        over = len(got) > e["limit_per_chapter"]
        for ln, m, _ in got:
            (flags if over else watch).append((path, ln.no, e["code"], "%s: %d in '%s' (limit %d). Write: %s"
                                               % (eid, len(got), chapter, e["limit_per_chapter"], e["form"]),
                                               lintlib.excerpt(ln.text, m.start(), m.end())))


def lint_data(path, data, allow, flags):
    for no, text in lintlib.json_strings(path):
        for e in data["entries"]:
            if not e.get("data") or e.get("watch"):
                continue
            for m in hits(e, text):
                if lintlib.allowed(allow, e["id"], text):
                    continue
                flags.append((path, no, e["code"], "%s: '%s' in a data file. Write: %s" % (e["id"], m.group(0), e["form"]),
                              lintlib.excerpt(text, m.start(), m.end())))


def main(argv):
    got = lintlib.cli(argv, __doc__)
    if got is None:
        return 0
    kit, files, opts = got
    data, allow = load(kit), kit.allow("wordlint")
    flags, watch = [], []
    for p in files:
        if not os.path.exists(p):
            print("wordlint: no such file: %s" % p)
            return 2
        lint_text(p, lintlib.kit_lines(kit, p), data, allow, flags, watch)
    for p in kit.data_files:
        lint_data(p, data, allow, flags)
    if opts.get("--watch"):
        for path, no, code, msg, ex in sorted(watch):
            print("%s:%s: (watch) [%s] %s" % (lintlib.shown_path(kit, path), no, code, msg))
        print("wordlint: watching %d (not failures)" % len(watch))
    return lintlib.report(kit, "wordlint", flags, opts, data.get("hints", {}))


if __name__ == "__main__":
    sys.exit(main(sys.argv))
