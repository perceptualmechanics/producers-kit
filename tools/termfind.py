#!/usr/bin/env python3
"""termfind.py: propose the project's terms from its own text, and find names spelled more than one way.

    python3 tools/termfind.py [files...] [--project DIR] [--min N] [--json FILE]

Report-only. It reads the texts (kit.toml writing.texts, or the files named) and prints two lists for a person to
judge; it never writes terms.json or the text.

  candidates  capitalised words and runs of capitalised words met mid-sentence (so not just a sentence's first word),
              at least --min times (default 3), with how often each is capitalised and how often the same word appears
              in lower case. A coinage ("the Gate", "Lantern Fair") is usually capitalised nearly every time; an ordinary
              word capitalised for emphasis is not. Words already in terms.json are marked as known.
  variants    names that look like one name spelled differently (letters, accents, hyphens, a near miss), with the
              files each spelling is in: a name changed in one chapter and not in another. A possessive is counted
              as its name, a leading "The" is dropped, and a name and its plural are not shown as variants

Accept a candidate by adding it to lists/terms.json (with a "sig" pattern for its gloss); termlint then holds the text to
it. The ratio and similarity cut-offs below are homemade: rough, and meant to be adjusted on real use.
"""
import collections
import difflib
import json
import os
import re
import sys
import unicodedata

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lintlib  # noqa: E402

WORD = r"[A-Z][\w'’-]*"
RUN = re.compile(r"(?<![\w'’-])(%s(?:\s+(?:(?:of|the|de|du|von|van)\s+){0,2}%s)*)" % (WORD, WORD))
SENT_START = re.compile(r"(?:^|[.!?:;]\s+|[\"“(]\s*|^\s*[-*>]\s+|^\s*\d+[.)]\s+)$")
COMMON = set("""I I'm I've I'd I'll A An The This That These Those It Its He She They We You His Her Their Our Your My
Mr Mrs Ms Dr St Monday Tuesday Wednesday Thursday Friday Saturday Sunday January February March April May June July August
September October November December OK Yes No And But Or So If When Then There Here What Who Why How Where""".split())
SIMILAR = 0.86          # homemade: two names this alike (difflib's ratio) are shown as possible variants


def plural_pair(a, b):
    """A name and its plural ("Gate", "Gates") are one term in two forms, not two spellings."""
    x, y = sorted((a, b), key=len)
    return y in (x + 's', x + 'es') or (x.endswith('y') and y == x[:-1] + 'ies')


def fold(s):
    s = unicodedata.normalize('NFKD', s)
    return ''.join(c for c in s if not unicodedata.combining(c)).lower().replace('-', '').replace(' ', '').replace('’', "'")


def main(argv):
    got = lintlib.cli(argv, __doc__, value_opts=('--only', '--min', '--json'))
    if got is None:
        return 0
    kit, files, opts = got
    mn = int(opts.get('--min') or 3)
    caps, where, lower = collections.Counter(), collections.defaultdict(set), collections.Counter()
    for p in files:
        for ln in lintlib.kit_lines(kit, p):
            if ln.kind in ('comment', 'fence') or not ln.prints:
                continue
            text = re.sub(r'[*_`#>]', ' ', ln.text)
            for m in re.finditer(r"\b[a-z][\w'’-]+\b", text):
                lower[m.group(0)] += 1
            if ln.kind == 'heading':
                continue
            for m in RUN.finditer(text):
                if SENT_START.search(text[:m.start()]):
                    words = m.group(1).split()
                    rest = ' '.join(words[1:])          # the run's first word may be a sentence start: keep the rest
                    if not rest or rest.split()[0] in COMMON:
                        continue
                    name = rest
                else:
                    name = m.group(1)
                name = re.sub(r"[’']s$", '', name)        # a possessive is the same name ("the Gate's" is the Gate)
                name = re.sub(r'^The ', '', name)              # "the Gate" and "Gate" are one term
                if name in COMMON or len(name) < 3:
                    continue
                caps[name] += 1
                where[name].add(os.path.basename(p))
    known = set()
    for t in (kit.list('terms', {}) or {}).get('terms', []):
        known.add(t['term'].lower())
    cands = []
    for name, n in caps.items():
        lo = lower[name.lower()] if ' ' not in name else 0
        if n >= mn and n >= 2 * lo:
            cands.append((name, n, lo, sorted(where[name]), name.lower() in known or ('the ' + name.lower()) in known))
    cands.sort(key=lambda c: (-c[1], c[0]))
    print('candidates (capitalised mid-sentence at least %d times, and at least twice as often as in lower case)' % mn)
    print('  %-28s %5s %5s  %-6s %s' % ('term', 'caps', 'lower', 'known', 'files'))
    for name, n, lo, fs, k in cands:
        print('  %-28s %5d %5d  %-6s %s' % (name[:28], n, lo, 'yes' if k else '', ', '.join(fs)))
    names = sorted(n for n in caps if caps[n] >= 2)
    groups, seen = [], set()
    for i, a in enumerate(names):
        if a in seen:
            continue
        g = [a] + [b for b in names[i + 1:] if b not in seen and a != b and not plural_pair(a, b) and (
            fold(a) == fold(b) or (len(a) > 4 and difflib.SequenceMatcher(None, fold(a), fold(b)).ratio() >= SIMILAR
                                   and a.split()[-1][:1] == b.split()[-1][:1] and len(a.split()) == len(b.split())))]
        if len(g) > 1:
            seen.update(g)
            groups.append(g)
    print('\nvariants (names that may be one name spelled differently)')
    for g in groups:
        print('  ' + ' / '.join('%s (%d; %s)' % (x, caps[x], ', '.join(sorted(where[x]))) for x in g))
    if not groups:
        print('  none found')
    if opts.get('--json'):
        out = opts['--json']
        json.dump({'candidates': [dict(term=c[0], caps=c[1], lower=c[2], files=c[3], known=c[4]) for c in cands],
                   'variants': [[dict(name=x, count=caps[x], files=sorted(where[x])) for x in g] for g in groups]},
                  open(out, 'w', encoding='utf-8'), indent=1, ensure_ascii=False)
        print('\nwrote %s' % out)
    print('termfind: %d candidates, %d variant groups (report only: nothing was written to the lists)' % (len(cands), len(groups)))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
