#!/usr/bin/env python3
"""stalelint: pointers and counts that a change elsewhere left behind.

    python3 tools/stalelint.py [files...] [--project DIR] [--summary] [--refs] [--counts]

Exit code 0 when clean, 1 when anything is flagged, 2 on a usage error. Report-only: it never rewrites the text.
--refs lists every cross-reference it read and where it resolved. --counts lists every count and its number.

What it flags
  X1  a cross-reference to a section no printed text has: "(see Watering)" when no heading is called Watering;
      'see "Watering"'; a link to "#watering" in a file with no heading of that slug
  X2  a cross-reference whose first part is real but whose next part isn't under it: "(see Beds, Paths)" when the
      Beds section has no heading called Paths
  C1  a count stated in words that differs from lists/counts.json: "the five crops" beside six
  C2  a number in counts.json that the text's own headings contradict (the table is stale, or the text is)

How it reads the texts
  - A cross-reference is "(see A)", "(see A, B)" or 'see "A"'. A is any heading in any text; each part after it must
    be a heading under the part before it. Reading stops at the first part that starts with a lower-case word
    ("(see Beds, above)"), and "(see above)", which starts with one and names no heading, isn't a reference. Bold and italic marks are ignored.
  - A count is found by the phrases in counts.json, where (NUM) stands for a number word up to ninety-nine or digits.
    "compute": {"under": "Heading", "level": N} counts the headings of level N under that heading.

Fixing a flag
  X1, X2  point at the heading's real name (run with --refs to see what was found), or restore the heading
  C1      correct the number in the sentence
  C2      update "n" in counts.json if the change was meant, and then C1 finds every stale sentence
A pointer that is right but can't be resolved goes in lists/allow.json under "stalelint", with the reason.
"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lintlib  # noqa: E402

HINTS = {
    "X1": "point at the heading's real name (--refs shows what was read), or restore the heading",
    "X2": "the section exists but the part after it isn't under it: fix the pointer or the heading",
    "C1": "correct the number in the sentence",
    "C2": "update counts.json if the change was meant; then C1 finds every stale sentence",
}
ONES = ("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen "
        "eighteen nineteen").split()
TENS = "twenty thirty forty fifty sixty seventy eighty ninety".split()
NUMS = {w: i for i, w in enumerate(ONES + [t + ("-" + o if o != "zero" else "") for t in TENS for o in ONES[:10]])}
NUM_RE = r"(\d+|%s)" % "|".join(sorted(NUMS, key=len, reverse=True))
SEE = re.compile(r"\(see ([^()]+)\)", re.I)
SEE_Q = re.compile(r"\bsee [\"“]([^\"”]+)[\"”]", re.I)
LINK = re.compile(r"\]\(#([^)\s]+)\)")


def key(s):
    return lintlib.plain(s).strip(" .,:;\"“”'").lower()


def slug(text):
    s = re.sub(r"[*_`\[\]()]", "", text).lower()
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")


def heads_of(lines):
    return [(ln.level, key(ln.heads[-1]), tuple(key(h) for h in ln.heads[:-1]), ln.no) for ln in lines
            if ln.kind == "heading" and ln.prints]


def resolve(parts, index):
    """(code or None, how far it resolved)."""
    first = [h for h in index if h[1] == key(parts[0])]
    if not first:
        return "X1", parts[0]
    prev, prev_name = key(parts[0]), parts[0]
    for p in parts[1:]:
        p = p.strip()
        if not p or p[0].islower():
            break                                       # prose: "(see Beds, above)"
        if not any(h[1] == key(p) and prev in h[2] for h in index):
            return "X2", "%s under %s" % (p, prev_name)
        prev, prev_name = key(p), p
    return None, " > ".join(parts)


def lint_refs(path, lines, index, allow, flags, seen):
    slugs = {slug(ln.heads[-1]) for ln in lines if ln.kind == "heading" and ln.prints}
    for ln in lines:
        if ln.kind in ("comment", "fence", "heading") or not ln.prints:
            continue
        found = [(m, [x.strip().strip("*_") for x in m.group(1).split(",")]) for m in SEE.finditer(ln.text)]
        found += [(m, [m.group(1).strip()]) for m in SEE_Q.finditer(ln.text)]
        for m, parts in found:
            code, how = resolve(parts, index)
            if code == "X1" and m.re is SEE and parts[0][:1].islower():
                continue                                # prose: "(see above)"
            seen.append((path, ln.no, m.group(0), code or "ok", how))
            if code and not lintlib.allowed(allow, code, ln.text):
                msg = ("no heading is called '%s'" % how) if code == "X1" else ("'%s': no such heading there" % how)
                flags.append((path, ln.no, code, msg, lintlib.excerpt(ln.text, m.start(), m.end())))
        for m in LINK.finditer(ln.text):
            ok = m.group(1) in slugs
            seen.append((path, ln.no, m.group(0), "ok" if ok else "X1", m.group(1)))
            if not ok and not lintlib.allowed(allow, "X1", ln.text):
                flags.append((path, ln.no, "X1", "a link to #%s, and no heading in this file has that slug" % m.group(1),
                              lintlib.excerpt(ln.text, m.start(), m.end())))


def compute(c, index):
    k = c.get("compute")
    if not k:
        return None
    under = key(k["under"])
    return sum(1 for level, name, trail, _ in index if level == k["level"] and under in trail
               and not (k.get("exclude") and re.search(k["exclude"], name)))


def to_int(s):
    return NUMS.get(s.lower(), int(s) if s.isdigit() else None)


def main(argv):
    got = lintlib.cli(argv, __doc__)
    if got is None:
        return 0
    kit, files, opts = got
    allow = kit.allow("stalelint")
    counts = (kit.list("counts", {"counts": []}) or {"counts": []})["counts"]
    parsed = {}
    for p in files:
        if not os.path.exists(p):
            print("stalelint: no such file: %s" % p)
            return 2
        parsed[p] = lintlib.kit_lines(kit, p)
    index = [h for p in files for h in heads_of(parsed[p])]
    flags, seen, cseen = [], [], []
    for p in files:
        lint_refs(p, parsed[p], index, allow, flags, seen)
    for c in counts:
        got_n = compute(c, index)
        n = c.get("n", got_n)
        if got_n is not None and c.get("n") is not None and got_n != c["n"]:
            flags.append((kit.master, 0, "C2", "%s: counts.json says %d %s; the headings give %d" % (c["id"], c["n"], c["what"], got_n), ""))
        if n is None:
            continue
        pats = [re.compile(ph.replace("(NUM)", NUM_RE), re.I) for ph in c["phrases"]]
        notl = re.compile(c["not_line"]) if c.get("not_line") else None
        for p in files:
            for ln in parsed[p]:
                if ln.kind in ("comment", "fence") or not ln.prints or (notl and notl.search(ln.text)):
                    continue
                done = set()
                for pat in pats:
                    for m in pat.finditer(ln.text):
                        v = to_int(m.group(1))
                        if v is None or m.start() in done:
                            continue
                        done.add(m.start())
                        cseen.append((p, ln.no, c["id"], m.group(0), v, n))
                        if v != n and not lintlib.allowed(allow, "C1", ln.text):
                            flags.append((p, ln.no, "C1", "%s: the text says %d (\"%s\"); there are %d %s" % (c["id"], v, m.group(0), n, c["what"]),
                                          lintlib.excerpt(ln.text, m.start(), m.end())))
    if opts.get("--refs"):
        for p, no, ref, state, how in seen:
            print("%s:%s: %-4s %s -> %s" % (lintlib.shown_path(kit, p), no, state, ref, how))
    if opts.get("--counts"):
        for p, no, cid, text, v, n in cseen:
            print("%s:%s: %s %r = %d (want %d)" % (lintlib.shown_path(kit, p), no, cid, text, v, n))
    return lintlib.report(kit, "stalelint", flags, opts, HINTS)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
