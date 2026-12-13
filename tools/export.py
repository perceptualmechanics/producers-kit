#!/usr/bin/env python3
"""export.py: the exporter skeleton. Turns the master into the project's text outputs; nothing else writes them.

    python3 tools/export.py [--project DIR] [--dest DIR] [--clean]

Reads the master (kit.toml project.master; or export.sources, a list of files read in order as one book, for a
manuscript kept one file a chapter), leaves out every section kit.toml's writing.not_printed names, and writes into
export.dest (default out/export):
  book.md        the reader edition: the whole master with every comment taken out (one shown in code is text, and stays)
  intro.md       the short layer: the chapter marked <!-- @intro --> (one screen that gets a reader started)
  chapters/      one file a chapter (NN-slug.md), the deep layer, for anyone who wants one part
  outline.json   every heading: level, title, slug, line in the master

Each output opens with a line saying it is built, and from what. Each is stamped (stamplib) with the master as its
source, so freshness.py can tell an output that is behind the master (STALE) from one edited by hand (EDITED).
--dest writes somewhere else and stamps nothing there (freshness rebuilds into a temp folder this way and compares).
--clean removes files in the destination that this run did not write (a renamed chapter's old file); without it
they stay, and freshness reports them as ORPHAN.

This is a skeleton: add an output by adding a function that returns {relative path: text} to OUTPUTS. Keep every
rule about the text in the master and the lists, not here (README, principle 2).
"""
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kitconf  # noqa: E402
import stamplib  # noqa: E402
from lintlib import blank_comments, comments, kit_lines, sub_comments  # noqa: E402  (one reading, the lints' and the exporter's)

HEADING = re.compile(r'^(#{1,6})\s+(.*?)\s*#*\s*$')


def slug(text):
    s = re.sub(r'[*_`\[\]()]', '', text).lower()
    return re.sub(r'[^a-z0-9]+', '-', s).strip('-') or 'section'


def reader_edition(md):
    """The master as a reader sees it: comments out, runs of blank lines folded, no trailing spaces."""
    text = sub_comments(md, lambda c: '')
    lines = [l.rstrip() for l in text.split('\n')]
    text = re.sub(r'\n{3,}', '\n\n', '\n'.join(lines)).strip('\n')
    return text + '\n'


def chapters(md):
    """[(title, raw text)] split at each level-1 heading outside a code fence and a comment; text before the first is
    '(front)'. The text keeps its comments (the @intro mark is one)."""
    out, title, buf, fence = [], '(front)', [], False
    for line, seen in zip(md.split('\n'), blank_comments(md).split('\n')):
        if seen.startswith('```'):
            fence = not fence
        m = None if fence else re.match(r'^# (\S.*)$', seen)
        if m:
            if ''.join(buf).strip():
                out.append((title, '\n'.join(buf)))
            title, buf = m.group(1).strip(), [line]
        else:
            buf.append(line)
    if ''.join(buf).strip():
        out.append((title, '\n'.join(buf)))
    return out


def outline(md):
    rows, fence = [], False
    for i, line in enumerate(blank_comments(md).split('\n')):
        if line.startswith('```'):
            fence = not fence
        h = None if fence else HEADING.match(line)
        if h:
            rows.append({'level': len(h.group(1)), 'title': h.group(2), 'slug': slug(h.group(2)), 'line': i + 1})
    return rows


def header(kit, what):
    return '<!-- %s. Built by export.py from %s. Edit that, not this. -->\n\n' % (what, os.path.basename(kit.master))


def out_book(kit, md):
    return {'book.md': header(kit, kit.name) + reader_edition(md)}


def out_intro(kit, md):
    for title, text in chapters(md):
        if any(re.match(r'<!--\s*@intro\b', c.group(0)) for c in comments(text)):
            return {'intro.md': header(kit, kit.name + ', the short layer') + reader_edition(text)}
    return {}


def out_chapters(kit, md):
    got = {}
    for n, (title, text) in enumerate(c for c in chapters(md) if c[0] != '(front)'):
        got['chapters/%02d-%s.md' % (n + 1, slug(title))] = header(kit, title) + reader_edition(text)
    return got


def out_outline(kit, md):
    return {'outline.json': json.dumps(outline(md), indent=1, ensure_ascii=False) + '\n'}


OUTPUTS = [out_book, out_intro, out_chapters, out_outline]


def sources(kit):
    """The master, or, for a manuscript kept one file a chapter, export.sources: the files read in order as one book."""
    return kit.globbed(kit.get('export.sources', [])) or [kit.master]


def build(kit):
    md = ''
    for p in sources(kit):
        # a section under writing.not_printed is blanked, not cut, so outline.json still gives lines in the master
        md += '\n'.join(ln.raw if ln.prints else '' for ln in kit_lines(kit, p)).rstrip('\n') + '\n\n'
    files = {}
    for fn in OUTPUTS:
        files.update(fn(kit, md))
    return files


def main(argv):
    if '-h' in argv or '--help' in argv:
        print(__doc__)
        return 0
    kit = kitconf.load(argv)
    dest = argv[argv.index('--dest') + 1] if '--dest' in argv else kit.path(kit.get('export.dest', 'out/export'))
    dest = os.path.abspath(dest)
    files = build(kit)
    for rel, text in sorted(files.items()):
        p = os.path.join(dest, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, 'w', encoding='utf-8') as f:
            f.write(text)
        stamplib.record(p, sources(kit), by='export.py')
    removed = 0
    if '--clean' in argv:
        for d, _, names in os.walk(dest):
            for n in names:
                r = os.path.relpath(os.path.join(d, n), dest)
                if r not in files:
                    os.remove(os.path.join(d, n))
                    stamplib.forget(os.path.join(d, n))
                    removed += 1
    print('export: %d files into %s%s' % (len(files), os.path.relpath(dest, kit.root) if dest.startswith(kit.root) else dest,
                                          ', %d old files removed' % removed if removed else ''))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
