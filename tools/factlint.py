#!/usr/bin/env python3
"""factlint: a fact that was corrected once must not come back.

    python3 tools/factlint.py [files...] [--project DIR] [--summary] [--list]

Exit code 0 when clean, 1 when anything is flagged, 2 on a usage error. --list prints the facts and stops.
Report-only: it never rewrites the text.

What it flags (the list is lists/facts.json)
  K1  a known-wrong claim is in the text again
  K2  a corrected wording that must stay in the master is gone ("must_stay")

How it reads the text
  - A wrong claim is searched one line at a time, in every text and every JSON data file (kit.toml writing.data).
  - An entry's "except" pattern is tried on the sentence that holds the match; if it matches, the sentence already
    says the right thing, and is let through.
  - Comments are skipped.

Fixing a flag
  K1  write the fact the flag gives. If the sentence is right and the pattern is too wide, add an "except" to the
      entry, or an allow line in lists/allow.json under "factlint", with the reason.
  K2  the corrected sentence was cut or reworded. Put it back, or change the entry's "keep" pattern to the new wording.
  A new correction: add it to facts.json in the same pass, with its source.
"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lintlib  # noqa: E402

HINTS = {
    "K1": "a corrected fact is back: write the fact the flag gives (source in facts.json)",
    "K2": "a corrected sentence is gone from the master: restore it, or update the entry's \"keep\" pattern",
}


def sentence_at(text, s, e):
    a = max(text.rfind(". ", 0, s), text.rfind("? ", 0, s), text.rfind("! ", 0, s), text.rfind(" | ", 0, s))
    ends = [x for x in (text.find(". ", e), text.find("? ", e), text.find("! ", e), text.find(" | ", e)) if x != -1]
    b = min(ends) + 1 if ends else len(text)
    return text[a + 1 if a != -1 else 0:b]


def load(kit):
    data = kit.list("facts", {"facts": []}) or {"facts": []}
    for f in data["facts"]:
        f["_wrong"] = re.compile(f["wrong"])
        f["_except"] = re.compile(f["except"]) if f.get("except") else None
    for k in data.get("must_stay", []):
        k["_keep"] = re.compile(k["keep"])
    return data


def scan(path, texts, data, allow, flags):
    """texts: [(line no, text)]"""
    for no, text in texts:
        for f in data["facts"]:
            for m in f["_wrong"].finditer(text):
                sent = sentence_at(text, m.start(), m.end())
                if f["_except"] and f["_except"].search(sent):
                    continue
                if lintlib.allowed(allow, f["id"], text):
                    continue
                flags.append((path, no, "K1", "%s: '%s'. %s" % (f["id"], m.group(0)[:60], f["right"]),
                              lintlib.excerpt(text, m.start(), m.end())))


def main(argv):
    got = lintlib.cli(argv, __doc__)
    if got is None:
        return 0
    kit, files, opts = got
    data, allow = load(kit), kit.allow("factlint")
    if opts.get("--list"):
        for f in data["facts"]:
            print("%-26s %s\n%26s source: %s" % (f["id"], f["right"], "", f.get("source", "?")))
        return 0
    flags = []
    for p in files:
        if not os.path.exists(p):
            print("factlint: no such file: %s" % p)
            return 2
        scan(p, [(ln.no, ln.text) for ln in lintlib.kit_lines(kit, p) if ln.kind != "comment"], data, allow, flags)
    whole = "\n".join(ln.text for ln in lintlib.kit_lines(kit, kit.master))
    for k in data.get("must_stay", []):
        if not k["_keep"].search(whole):
            flags.append((kit.master, 0, "K2", "%s: nothing in the master matches /%s/ any more. %s" % (k["id"], k["keep"], k["right"]), ""))
    for p in kit.data_files:
        scan(p, lintlib.json_strings(p), data, allow, flags)
    return lintlib.report(kit, "factlint", flags, opts, HINTS)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
