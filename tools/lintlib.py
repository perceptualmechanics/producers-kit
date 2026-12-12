#!/usr/bin/env python3
"""lintlib.py: what the writing checks share (wordlint, termlint, factlint, stalelint, textlint, synclint, gate).

Nothing here flags anything. Every check reads the texts the same way, through the one reader:

  lines(path)          lines with their chapter (the level-1 heading), heading trail, kind (text, heading, table,
                       comment, fence), level, and whether the line prints; comments are blanked so line numbers hold.
                       A line under a heading named in kit.toml writing.not_printed (an editors' notes section) has
                       prints = False: the prose checks skip it, and export.py leaves it out
  json_strings(path)   a JSON data file read as its string values of three words or more, each with the line of the
                       file it came from (writing.data: the data files say things to readers too)
  allow lines          lists/allow.json, {"<check>": [{"rule": id, "text": exact text on the line, "why": reason}]}:
                       the narrowest written exception, always with its reason
  cli(argv)            the shared command line: [files...] [--project DIR] [-v] [--summary]
  report(...)          prints flags as "file:line: [RULE] message", an excerpt and a fix hint; returns 0 or 1

All the writing checks are report-only: they never rewrite a text. A person (or an agent, through apply.py) fixes it.
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import kitconf  # noqa: E402

# whichever opens first holds the other: "<!--" in a code block or a code span is text to print, not a comment
CODE_OR_COMMENT = re.compile(r"^```.*?(?:^```|\Z)|`[^`\n]+`|(?P<comment><!--.*?-->)", re.S | re.M)


def comments(text):
    """Every comment, as a match."""
    return [m for m in CODE_OR_COMMENT.finditer(text) if m.group("comment")]


def sub_comments(text, repl):
    """The text with each comment replaced by repl(comment), code left as it is."""
    return CODE_OR_COMMENT.sub(lambda m: repl(m.group(0)) if m.group("comment") else m.group(0), text)


def blank_comments(text):
    """Every comment replaced with spaces, newlines kept, so line numbers hold."""
    return sub_comments(text, lambda c: re.sub(r"[^\n]", " ", c))


class Line(object):
    __slots__ = ("no", "text", "raw", "chapter", "heads", "kind", "level", "prints")

    def __repr__(self):
        return "<%d %s %r>" % (self.no, self.kind, self.text[:40])


def lines(path=None, text=None, not_printed=()):
    """Every line of a Markdown file (or of `text`), with where it sits."""
    if text is None:
        with open(path, encoding="utf-8") as f:
            text = f.read()
    rawlines = text.split("\n")
    blanked = blank_comments(text).split("\n")
    out, chap, stack, fence, skip = [], None, [], False, None
    for i, t in enumerate(blanked):
        ln = Line()
        ln.no, ln.text, ln.raw, ln.level = i + 1, t, rawlines[i], 0
        kind = "text"
        if t.startswith("```"):
            fence = not fence
            kind = "fence"
        elif fence:
            kind = "fence"
        elif rawlines[i].lstrip().startswith("<!--") and not t.strip():
            kind = "comment"
        else:
            h = re.match(r"^(#{1,6})\s+(.*?)\s*#*\s*$", t)
            if h:
                kind = "heading"
                level, htext = len(h.group(1)), h.group(2)
                ln.level = level
                while stack and stack[-1][0] >= level:
                    stack.pop()
                stack.append((level, htext))
                if level == 1:
                    chap = htext
                if skip and level <= skip:
                    skip = None
                if not skip and htext in not_printed:
                    skip = level
            elif t.lstrip().startswith("|"):
                kind = "table"
        ln.kind, ln.chapter = kind, chap
        ln.heads = tuple(x for _, x in stack)
        ln.prints = not skip
        out.append(ln)
    return out


def kit_lines(kit, path):
    return lines(path, not_printed=tuple(kit.get("writing.not_printed", [])))


def json_strings(path):
    """[(line no, text)]: every string value of three words or more in a JSON file, keys skipped."""
    raw = open(path, encoding="utf-8").read()
    rawlines = raw.split("\n")
    out, seen = [], set()

    def where(sv):
        probe = json.dumps(sv, ensure_ascii=False)[1:41]
        for i, l in enumerate(rawlines):
            if probe in l:
                return i + 1
        return 0

    def walk(x):
        if isinstance(x, str):
            if len(x.split()) >= 3 and x not in seen:
                seen.add(x)
                out.append((where(x), x.replace("\n", " ")))
        elif isinstance(x, dict):
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    walk(json.loads(raw))
    return out


def plain(text):
    """Heading or cell text without Markdown marks, for comparing names."""
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"[*_`]", "", text)
    return re.sub(r"\s+", " ", text).strip()


def allowed(allow, rule, line):
    return any(a.get("rule") in (rule, "*") and a.get("text") and a["text"] in line for a in allow)


def excerpt(text, start, end, before=50, after=40):
    s = max(0, start - before)
    return (("…" if s else "") + text[s:end + after].strip() + ("…" if end + after < len(text) else ""))[:170]


def cli(argv, doc, value_opts=("--only",)):
    """(kit, files, opts) or None after printing the doc. With no files named, the kit's texts are read."""
    if "-h" in argv or "--help" in argv:
        print(doc)
        return None
    argv = list(argv)
    kit = kitconf.load(argv)
    files, opts = [], {}
    it = iter(argv[1:])
    for a in it:
        if a in value_opts:
            opts[a] = next(it, None)
        elif a.startswith("-"):
            opts[a] = True
        else:
            files.append(os.path.abspath(a))
    return kit, files or kit.texts, opts


def shown_path(kit, path):
    r = os.path.relpath(path, kit.root)
    return path if r.startswith("..") else r


def report(kit, name, flags, opts, hints=None):
    """flags: [(path, line no, rule, message, excerpt)]. Prints them and returns the exit code."""
    hints = hints or {}
    if opts.get("--only"):
        keep = set(opts["--only"].split(","))
        flags = [f for f in flags if f[2] in keep]
    counts = {}
    for path, no, rule, msg, ex in sorted(flags, key=lambda f: (f[0], f[1], f[2])):
        counts[rule] = counts.get(rule, 0) + 1
        if opts.get("--summary"):
            continue
        print("%s:%s: [%s] %s" % (shown_path(kit, path), no, rule, msg))
        if ex:
            print("        > %s" % ex)
    if flags and not opts.get("--summary"):
        used = [r for r in sorted(counts) if hints.get(r)]
        if used:
            print("Fixing a flag")
            for r in used:
                print("  %-12s %s" % (r, hints[r]))
    if flags:
        print("%s: %d flag(s): %s" % (name, len(flags), ", ".join("%s %d" % kv for kv in sorted(counts.items()))))
        return 1
    print("%s: clean" % name)
    return 0
