#!/usr/bin/env python3
"""termlint: hold the project's vocabulary to lists/terms.json.

    python3 tools/termlint.py [files...] [--project DIR] [--only CODE[,CODE]] [--summary]

Exit code 0 when clean, 1 when anything is flagged, 2 on a usage error. Report-only: it never rewrites the text.
Each file is read alone, as a reader who opens only that file would meet it; with kit.toml writing.read_in_order =
true the files are read as one book, front to back (a novel's chapters), so a term glossed in one is known in the next.

For each core term in terms.json it flags:
  T1  a term used before its gloss, or used and never glossed in that file
  T2  a term glossed more than once outside the glossary and the term's home section (the section that teaches it
      in full): say it once, then use it
  T6  a retired name (terms.json "retired"), with the name to use instead
  T7  a term the file uses that its glossary doesn't list (when terms.json names a "glossary" heading and the file has
      it): the glossary is the one place a reader who opens a chapter alone can look

How a term is read (terms.json, one entry a term)
  term         the term as it prints
  use          patterns for a use of the term (default: the term itself, on word boundaries)
  sig          patterns for a gloss: running text that explains it ("a <term> is", "<term>, the ...")
  home         headings whose sections teach the term in full; reaching one counts as the gloss, and nothing in them is
               a repeat
A glossary entry is a line under the glossary heading that opens with the term in bold ("**Term.** ...").

Fixing a flag
  T1  gloss the term at its first use, or move the gloss up.
  T2  delete the repeated definition; keep the term.
  T6  use the current name.
  T7  add the term to the glossary.
"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lintlib  # noqa: E402

HINTS = {
    "T1": "gloss the term at its first use, or move the gloss above it",
    "T2": "delete the repeated definition; keep the term",
    "T6": "a retired name: use the current one",
    "T7": "add the term to the glossary",
}


def load(kit):
    data = kit.list("terms", {"terms": []}) or {"terms": []}
    for t in data["terms"]:
        t["_use"] = [re.compile(p) for p in (t.get("use") or [r"\b%s\b" % re.escape(t["term"])])]
        t["_sig"] = [re.compile(p) for p in t.get("sig", [])]
    for r in data.get("retired", []):
        r["_re"] = re.compile(r["re"])
    return data


def uses(t, text):
    return any(r.search(text) for r in t["_use"])


def lint(path, lines, data, allow, flags):
    glossary = data.get("glossary")
    in_gloss = lambda ln: bool(glossary) and glossary in ln.heads
    has_glossary = bool(glossary) and any(ln.kind == "heading" and lintlib.plain(ln.heads[-1]) == glossary for ln in lines)
    gloss_leads = [lintlib.plain(m.group(1)) for ln in lines if in_gloss(ln) and ln.kind == "text"
                   for m in [re.match(r"^\s*(?:[-*]\s+)?\*\*([^*]+)\*\*", ln.text)] if m]
    for t in data["terms"]:
        home = set(t.get("home", []))
        first_use, glosses, counted = None, [], []
        for ln in lines:
            if ln.kind in ("comment", "fence") or not ln.prints or in_gloss(ln):
                continue
            if home & set(ln.heads):
                glosses.append(ln.no)
                continue
            if ln.kind == "heading":
                continue
            if any(r.search(ln.text) for r in t["_sig"]):
                glosses.append(ln.no)
                counted.append(ln)
            elif first_use is None and uses(t, ln.text) and not lintlib.allowed(allow, "T1", ln.text):
                first_use = ln
        if first_use is not None:
            if not glosses:
                flags.append((path, first_use.no, "T1", "'%s' is used and never glossed in this file" % t["term"], first_use.text.strip()[:150]))
            elif min(glosses) > first_use.no:
                flags.append((path, first_use.no, "T1", "'%s' is used before its gloss (gloss at line %d)" % (t["term"], min(glosses)),
                              first_use.text.strip()[:150]))
        for ln in counted[1:]:
            if not lintlib.allowed(allow, "T2", ln.text):
                flags.append((path, ln.no, "T2", "'%s' glossed again (first at line %d)" % (t["term"], counted[0].no), ln.text.strip()[:150]))
        used = first_use is not None or counted
        if has_glossary and used and not any(uses(t, g) or lintlib.plain(t["term"]).lower() in g.lower() for g in gloss_leads):
            flags.append((path, 0, "T7", "'%s' is used and the glossary ('%s') doesn't list it" % (t["term"], glossary), ""))
    for ln in lines:
        if ln.kind in ("comment", "fence") or not ln.prints:
            continue
        for r in data.get("retired", []):
            for m in r["_re"].finditer(ln.text):
                if not lintlib.allowed(allow, "T6", ln.text):
                    flags.append((path, ln.no, "T6", "retired name '%s': use %s" % (m.group(0), r["use"]),
                                  lintlib.excerpt(ln.text, m.start(), m.end())))


def main(argv):
    got = lintlib.cli(argv, __doc__)
    if got is None:
        return 0
    kit, files, opts = got
    data, allow = load(kit), kit.allow("termlint")
    flags = []
    for p in files:
        if not os.path.exists(p):
            print("termlint: no such file: %s" % p)
            return 2
    if kit.get("writing.read_in_order"):
        # the files are one book read front to back (a novel's chapters): a term glossed in one file is known in the next
        joined, where = [], []
        for p in files:
            for ln in lintlib.kit_lines(kit, p):
                where.append((p, ln.no))
                joined.append(ln.raw)
        got = []
        lint(files[0], lintlib.lines(text="\n".join(joined), not_printed=tuple(kit.get("writing.not_printed", []))), data, allow, got)
        at = lambda m: "%s:%d" % (lintlib.shown_path(kit, where[int(m.group(2)) - 1][0]), where[int(m.group(2)) - 1][1])
        for _, no, code, msg, ex in got:
            p, n = where[no - 1] if no else (files[0], 0)
            msg = re.sub(r"(gloss at|first at) line (\d+)", lambda m: m.group(1) + " " + at(m), msg).replace("in this file", "in these files")
            flags.append((p, n, code, msg, ex))
    else:
        for p in files:
            lint(p, lintlib.kit_lines(kit, p), data, allow, flags)
    return lintlib.report(kit, "termlint", flags, opts, HINTS)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
