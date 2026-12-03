#!/usr/bin/env python3
"""synclint: what the text says about a record must match the record, and a record's pins must point at real headings.

    python3 tools/synclint.py [files...] [--project DIR] [--summary] [--seen]

Exit code 0 when clean, 1 when anything is flagged, 2 on a usage error. Report-only: it never rewrites the text.
--seen lists every statement about a record that was read and checked.

A project often keeps facts twice: in the prose, and in a data file that something else reads (a sheet, a table,
a game tool, a web page). lists/sync.json names each data set:
  file      the JSON file, relative to the project
  records   the key of its list of records (omit if the file is the list)
  key       the field that names a record ("name")
  named     true: every record must be named somewhere in the texts
  fields    [{field, label, pattern}]: pattern finds a value the text states for one record; {name} stands for the
            record's name and the first group is the value ("{name}[^.]{0,60}?\\b(\\d+) days")
  pins      the field holding a record's pins: "Heading" or "Heading|Sub" (Sub a heading under Heading), each a place in
            the master the record's text comes from

What it flags
  Y1  a record the texts never name
  Y2  a value the text states for a record that differs from the data ("Radish ... 30 days" against "days": 28)
  Y7  a pin that no longer resolves to a heading in the master (it was renamed or moved)

Fixing a flag
  Y1, Y2  decide which is right, the text or the data, and change the other
  Y7      update the pin to the heading's new name
"""
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lintlib  # noqa: E402

HINTS = {
    "Y1": "a record the texts never name: name it, or retire the record",
    "Y2": "the text and the data disagree: decide which is right and change the other",
    "Y7": "a pin points at a heading the master no longer has: update the pin",
}


def main(argv):
    got = lintlib.cli(argv, __doc__)
    if got is None:
        return 0
    kit, files, opts = got
    allow = kit.allow("synclint")
    sets = (kit.list("sync", {"sets": []}) or {"sets": []})["sets"]
    texts = {}
    for p in files:
        if not os.path.exists(p):
            print("synclint: no such file: %s" % p)
            return 2
        texts[p] = [ln for ln in lintlib.kit_lines(kit, p) if ln.kind not in ("comment", "fence")]
    master = lintlib.kit_lines(kit, kit.master)
    heads = [(lintlib.plain(ln.heads[-1]).lower(), tuple(lintlib.plain(h).lower() for h in ln.heads[:-1]))
             for ln in master if ln.kind == "heading"]
    flags, seen = [], []
    for s in sets:
        path = kit.path(s["file"])
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        recs = data[s["records"]] if s.get("records") else data
        for r in recs:
            name = r[s.get("key", "name")]
            nre = re.compile(r"\b%s\b" % re.escape(name))
            if s.get("named") and not any(nre.search(ln.text) for lns in texts.values() for ln in lns):
                flags.append((path, 0, "Y1", "'%s' is in the data and no text names it" % name, ""))
            for fd in s.get("fields", []):
                pat = re.compile(fd["pattern"].replace("{name}", re.escape(name)))
                for p, lns in texts.items():
                    for ln in lns:
                        for m in pat.finditer(ln.text):
                            said, want = m.group(1), str(r.get(fd["field"]))
                            seen.append((p, ln.no, name, fd["field"], said, want))
                            if said != want and not lintlib.allowed(allow, "Y2", ln.text):
                                flags.append((p, ln.no, "Y2", "%s: the text says %s %s; the data says %s" % (name, said, fd["label"], want),
                                              lintlib.excerpt(ln.text, m.start(), m.end())))
            for pin in r.get(s.get("pins", "pins"), []) if s.get("pins") else []:
                parts = [x.strip().lower() for x in pin.split("|")]
                ok = any(h == parts[0] for h, _ in heads) and all(
                    any(h == parts[i] and parts[i - 1] in trail for h, trail in heads) for i in range(1, len(parts)))
                if not ok:
                    flags.append((path, 0, "Y7", "%s: the pin '%s' resolves to no heading in the master" % (name, pin), ""))
    if opts.get("--seen"):
        for p, no, name, field, said, want in seen:
            print("%s:%s: %s %s = %s (data %s)" % (lintlib.shown_path(kit, p), no, name, field, said, want))
    return lintlib.report(kit, "synclint", flags, opts, HINTS)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
