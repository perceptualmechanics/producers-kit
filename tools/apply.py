#!/usr/bin/env python3
"""apply.py: merge agents' edits into the project, exactly, all or none.

    python3 tools/apply.py EDITS_DIR [--project DIR] [--dry]

An agent hands back its changes as data, never as a rewritten file: EDITS_DIR/<track>.json, a list of edits

    [{"file": "book.md", "old": "exact text now in the file", "new": "its replacement", "finding": "why (optional)"}]

Tracks are read in name order (T1, T2, ... then anything else), and each edit is applied to the text as the edits
before it left it. Each edit's `old` must occur exactly once at that moment. If any edit's `old` is missing (an
earlier track changed that text) or occurs more than once (the edit is ambiguous), NOTHING is written: every
conflict is logged to EDITS_DIR/CONFLICTS.md, with the tracks whose earlier edits touched that text, so the edit
can be re-keyed and the whole set applied again. Half a merge is worse than none: it leaves a text no track wrote.
--dry checks and logs, and writes no text either way. Exit 0 when every edit applied (or would apply), 1 otherwise.
"""
import glob
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kitconf  # noqa: E402


def track_order(path):
    """T1, T2, ... T10 by number, then any other track by name."""
    name = os.path.basename(path)[:-5]
    m = re.fullmatch(r'T(\d+)', name)
    return (0, int(m.group(1)), '') if m else (1, 0, name)


def main(argv):
    if len(argv) < 2 or '-h' in argv or '--help' in argv:
        print(__doc__); return 2 if len(argv) < 2 else 0
    kit = kitconf.load(argv)
    edir = os.path.abspath(argv[1])
    dry = '--dry' in argv
    files, applied, conflicts = {}, [], []
    touched = {}  # file -> [(track, new text)] for blame
    tracks = sorted(glob.glob(os.path.join(edir, '*.json')), key=track_order)
    if not tracks:
        print('apply: no edit files (*.json) in %s' % edir)
        return 2
    for path in tracks:
        track = os.path.basename(path)[:-5]
        for i, e in enumerate(json.load(open(path, encoding='utf-8'))):
            f = kit.path(e['file'])
            if os.path.commonpath([os.path.realpath(f), os.path.realpath(kit.root)]) != os.path.realpath(kit.root):
                conflicts.append((track, i, e, 0, ['outside the project'])); continue
            if f not in files:
                if not os.path.exists(f):
                    conflicts.append((track, i, e, 0, ['no such file'])); continue
                files[f] = open(f, encoding='utf-8').read()
            n = files[f].count(e['old'])
            if n != 1:
                blame = [t for t, new in touched.get(f, []) if e['old'][:40] in new or new[:40] in e['old']]
                conflicts.append((track, i, e, n, blame))
                continue
            files[f] = files[f].replace(e['old'], e['new'], 1)
            touched.setdefault(f, []).append((track, e['new']))
            applied.append((track, i))
    write = not dry and not conflicts
    if write:
        for f, text in files.items():
            with open(f, 'w', encoding='utf-8') as out:
                out.write(text)
    with open(os.path.join(edir, 'CONFLICTS.md'), 'w', encoding='utf-8') as out:
        out.write('# Conflicts (%d of %d edits)\n\n' % (len(conflicts), len(conflicts) + len(applied)))
        if conflicts:
            out.write('Nothing was written. Re-key each edit below against the text as it stands, then apply again.\n\n')
        for track, i, e, n, blame in conflicts:
            out.write('- **%s #%d** (%s): `old` occurs %d times%s. %s\n  old: %r\n' % (
                track, i, e['file'], n, (' after ' + ', '.join(sorted(set(blame)))) if blame else '',
                e.get('finding', ''), e['old'][:200]))
    print('apply: %d edits %s, %d conflicts%s' % (len(applied), 'applied' if write else 'not written', len(conflicts),
                                                  ' (dry run)' if dry else ''))
    return 0 if not conflicts else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv))
