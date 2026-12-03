#!/usr/bin/env python3
"""check_repeats.py: mark each finding of a new review NEW or REPEAT against the ledger.

    python3 tools/ledger/check_repeats.py <review summary .md, or a review folder, or a reports folder>
                             [--project DIR] [--ledger ledger.json] [--before READ] [--all] [--no-write]

A review is any read of the work that writes findings as Markdown list items: a cold read by fresh readers, an
editor's notes, an agent's hand-back. The ledger is kit.toml's [ledger] dir (default ledger/) unless --ledger names one.

It prints a table and writes REPEATS.md into the folder (beside the file, if you gave a file).

What it reads
  a .md file      every list item in it (numbered or bulleted), skipping praise and verdict sections
  a folder        any *summary*.md if present, plus each report in reports/ (or the folder's own
                  .md files). From a report it takes the "fixes that matter most" list; if a report
                  has no such list it takes the items under its findings headings.
  --all           also take every item under "What doesn't work" in each report (can be long)

How it matches
  Each ledger entry carries "match": a few patterns for the words that finding is reported in.
  A finding is a REPEAT of the entry with the best score, where
      score = 2 for each of the entry's patterns found in the finding
            + the share of the finding's own words that also appear in the entry's summary
  and the score is at least 2.1 (one pattern plus some shared words), or two patterns hit, or
  the shared-word score alone is high. Anything else is NEW. The match is fuzzy: read the table.
  These numbers are homemade: tuned by hand on one project's reviews, not a standard from anywhere.
  Change them when real use shows they sort wrongly.
  A finding that holds two problems is filed under its best match; REPEATS.md names the others.
  A pattern may be written {"re": "...", "since": "2026-11-17"} to record the read whose wording
  it came from; --before leaves such a pattern out, so a test against an old read stays fair.
  A wrong REPEAT is fixed by tightening that entry's "match" list; a missed one by adding a pattern.

  --before READ   use only what the ledger knew before that read (e.g. --before 2026-11-17):
                  later reads are dropped from "seen", and entries first seen then are dropped.
                  For testing the tool against a read that is already in the ledger.
"""
import json
import os
import re
import sys
from collections import Counter, OrderedDict

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import kitconf  # noqa: E402

SKIP_HEAD = re.compile(r"verdict|what works|what.s wonderful|wonderful|what everyone agreed|for the author|how i.d proceed|"
                       r"not findings|checked and fine|what reads well|protect|the read, as it happened|side by side", re.I)
FIX_HEAD = re.compile(r'fix(es)?\b.*(matter|first|order)|top fixes|fix order', re.I)
FINDING_HEAD = re.compile(r"doesn.t work|findings|serious|moderate|minor|confusion|contradictions|rules problems|tone|perspective|craft|"
                          r"across the books|facts to check|things to check|sim first|wording", re.I)
ITEM = re.compile(r'^(\s*)(?:[-*]|\d+[.)])\s+(.*)$')
STOP = set("""the a an and or of to in on at for with by is are was be it its this that these those as from not no but so if then than
into out up down over under again once more most some any all each every one two three four five who what when where which how why can
could should would will may might must do does did has have had been being also only just very still there here their them they he she
his her you your we our us i me my line lines page say says said make makes give gives fix cut add put move rewrite state settle
decide whether both either against after before between through about without within while because per via etc""".split())


def words(text):
    out = set()
    for w in re.findall(r"[a-zà-ÿ][a-zà-ÿ'’-]{3,}", text.lower()):
        w = w.strip("'’-")
        for suf in ('ings', 'ing', 'ed', 'es', 's'):
            if w.endswith(suf) and len(w) - len(suf) >= 4:
                w = w[:-len(suf)]
                break
        if w not in STOP and len(w) >= 4:
            out.add(w)
    return out


def clean(text):
    text = re.sub(r'\*\*|\*|`', '', text)
    text = re.sub(r'^\(?(?:[ALP]?\d+[–-]?\d*(?:\s*[,/]\s*)?)+\)?[:.]?\s*', '', text)          # leading line numbers
    return re.sub(r'\s+', ' ', text).strip()


def items_of(path, mode):
    """Yield (section, text) findings from one markdown file. mode: 'summary', 'fixes', 'all'."""
    with open(path, encoding='utf-8') as f:
        lines = f.read().split('\n')
    has_fix = any(l.startswith('#') and FIX_HEAD.search(l) for l in lines)
    heads = []            # (level, title)
    stack = []            # (indent, text) of parent list items
    cur = None
    out = []

    def flush():
        nonlocal cur
        if cur:
            out.append(cur)
        cur = None

    def wanted():
        titles = [t for _, t in heads]
        if any(SKIP_HEAD.search(t) for t in titles):
            return False
        if mode == 'summary':
            return len(heads) > 1 or not has_fix
        in_fix = any(FIX_HEAD.search(t) for t in titles)
        in_find = any(FINDING_HEAD.search(t) for t in titles)
        if mode == 'fixes':
            return in_fix if has_fix else in_find
        return in_fix or in_find

    for ln in lines:
        if ln.startswith('#'):
            flush()
            level = len(ln) - len(ln.lstrip('#'))
            heads = [h for h in heads if h[0] < level] + [(level, ln.lstrip('# ').strip())]
            stack = []
            continue
        m = ITEM.match(ln)
        if m:
            flush()
            indent, text = len(m.group(1)), m.group(2)
            stack = [s for s in stack if s[0] < indent]
            if wanted():
                lead = ' '.join(re.sub(r'\*\*', '', s[1]).split(':')[0][:60] + ':' for s in stack)
                cur = dict(section=heads[-1][1] if heads else '', text=(lead + ' ' + text).strip(), indent=indent, kids=0)
                for o in reversed(out):
                    if o['indent'] < indent:
                        o['kids'] += 1
                        break
                    if o['indent'] == 0:
                        break
            stack.append((indent, text))
        elif ln.strip() and cur and not ln.lstrip().startswith('|') and not ln.lstrip().startswith('>'):
            cur['text'] += ' ' + ln.strip()
        elif not ln.strip():
            flush()
    flush()
    # a parent item that only introduces its children ("- **Courtier:**") is not a finding itself
    return [(o['section'], clean(o['text'])) for o in out if not (o['kids'] and len(clean(o['text'])) < 80) and len(clean(o['text'])) > 12]


def gather(target, take_all):
    found = []
    if os.path.isfile(target):
        base = os.path.dirname(os.path.abspath(target))
        for sec, t in items_of(target, 'summary'):
            found.append((os.path.basename(target), sec, t))
        return base, found
    base = os.path.abspath(target)
    summ = [f for f in sorted(os.listdir(base)) if re.search(r'summary|master', f, re.I) and f.endswith('.md')]
    for f in summ:
        for sec, t in items_of(os.path.join(base, f), 'summary'):
            found.append((f, sec, t))
    rdir = os.path.join(base, 'reports') if os.path.isdir(os.path.join(base, 'reports')) else base
    for f in sorted(os.listdir(rdir)):
        if not f.endswith('.md') or f in summ or f.upper().startswith(('REPEATS', 'BRIEF', 'README')):
            continue
        for sec, t in items_of(os.path.join(rdir, f), 'all' if take_all else 'fixes'):
            found.append((f, sec, t))
    return base, found


def load_ledger(path, before):
    with open(path, encoding='utf-8') as f:
        data = json.load(f, object_pairs_hook=OrderedDict)
    entries = []
    for e in data['entries']:
        seen = [s for s in e['seen'] if before is None or s < before]
        if not seen:
            continue
        e = dict(e)
        e['seen'] = seen
        pats = []
        for p in e.get('match', []):
            if isinstance(p, dict):                 # {"re": ..., "since": READ}: wording first met in that read
                if before is not None and p.get('since', '') >= before:
                    continue
                p = p['re']
            pats.append(p)
        e['_rx'] = [re.compile(p, re.I) for p in pats]
        e['_words'] = words(e['summary'])
        entries.append(e)
    return entries


def best_match(text, entries):
    tw = words(text)
    good = []
    for e in entries:
        hits = sum(1 for rx in e['_rx'] if rx.search(text))
        shared = len(tw & e['_words']) / (len(tw) ** 0.5 * len(e['_words']) ** 0.5) if tw and e['_words'] else 0.0
        score = 2 * hits + shared
        if hits >= 2 or (hits == 1 and score >= 2.1) or score >= 0.45:
            good.append((score, e))
    good.sort(key=lambda g: -g[0])
    if not good:
        return None, [], 0.0
    return good[0][1], [g[1] for g in good[1:3]], good[0][0]


WHAT = {
    'fixed': 'It was fixed and is back. The fix was by instance; fix the cause or add a guard.',
    'guarded': 'A lint should catch this. Run the lints; if they pass, the rule has a hole. Widen it.',
    'open': 'Known and still open. No new entry; add this read to "seen".',
    'wontfix': 'Decided to keep. Tell the next readers in the brief, or revisit the decision.',
}


def main(argv):
    d = kitconf.pop_project(argv)
    if d:
        os.environ['KIT_PROJECT'] = os.path.abspath(d)
    args = [a for a in argv if not a.startswith('--')]
    opts = [a for a in argv if a.startswith('--')]
    if not args:
        print(__doc__)
        return 2
    try:
        kit = kitconf.load()
        ledger = os.path.join(kit.path(kit.get('ledger.dir', 'ledger')), 'ledger.json')
    except SystemExit:
        ledger = 'ledger.json'
    before = None
    rest = []
    i = 0
    while i < len(argv):
        if argv[i] == '--ledger':
            ledger = argv[i + 1]
            i += 2
        elif argv[i] == '--before':
            before = argv[i + 1]
            i += 2
        else:
            if not argv[i].startswith('--'):
                rest.append(argv[i])
            i += 1
    target = rest[0]
    take_all = '--all' in opts
    base, found = gather(target, take_all)
    if not found:
        print('no findings found in ' + target)
        return 1
    entries = load_ledger(ledger, before)
    rows = []
    for src, sec, text in found:
        e, also, score = best_match(text, entries)
        rows.append(dict(src=src, sec=sec, text=text, e=e, also=also, score=score))
    n_rep = sum(1 for r in rows if r['e'])
    print('%-7s %-34s %-4s %-8s %-22s %s' % ('', 'ledger id', 'seen', 'status', 'source', 'finding'))
    for r in rows:
        e = r['e']
        print('%-7s %-34s %-4s %-8s %-22s %s' % ('REPEAT' if e else 'NEW', e['id'] if e else '', len(e['seen']) if e else '',
                                                  e['status'] if e else '', r['src'][:22], r['text'][:110]))
    print()
    print('%d findings: %d REPEAT, %d NEW (ledger: %d entries%s)' % (len(rows), n_rep, len(rows) - n_rep, len(entries),
                                                                    ', as known before ' + before if before else ''))
    if '--no-write' in opts:
        return 0
    L = []
    w = L.append
    w('# Repeats check')
    w('')
    w('Findings from `%s`, checked against `%s`%s.' % (target, os.path.relpath(ledger, base), (' as it stood before the %s read' % before) if before else ''))
    w('')
    w('**%d findings: %d REPEAT, %d NEW.** The match is fuzzy (keywords and key phrases); read each row before acting on it.' % (len(rows), n_rep, len(rows) - n_rep))
    w('')
    if before:
        w('This is a test run against an old read. The statuses below are today\'s, after the passes that followed that read; at the time, a "fixed" entry had been fixed once already and an "open" one was open.')
        w('')
    by_status = Counter(r['e']['status'] for r in rows if r['e'])
    w('| Repeats of an entry that is | Findings | What to do |')
    w('|---|---|---|')
    for s in ('fixed', 'guarded', 'open', 'wontfix'):
        if by_status.get(s):
            w('| %s | %d | %s |' % (s, by_status[s], WHAT[s]))
    w('')
    w('## Repeats, most-seen first')
    w('')
    groups = OrderedDict()
    for r in rows:
        if r['e']:
            groups.setdefault(r['e']['id'], []).append(r)
    for eid, rs in sorted(groups.items(), key=lambda kv: (-len(kv[1][0]['e']['seen']), kv[0])):
        e = rs[0]['e']
        w('### %s (seen %d times before; %s)' % (eid, len(e['seen']), e['status']))
        w('')
        w('%s Earlier reads: %s.' % (e['summary'], ', '.join(e['seen'])))
        if e.get('cause'):
            w('')
            w('Why it kept coming back: %s' % e['cause'])
        w('')
        for r in rs:
            also = (' *(also matches: %s)*' % ', '.join(a['id'] for a in r['also'])) if r['also'] else ''
            w('- `%s` %s%s' % (r['src'], r['text'], also))
        w('')
    w('## New')
    w('')
    w('Add each of these to `ledger.json` as a new entry (or to an existing entry, if the match missed it).')
    w('')
    for r in rows:
        if not r['e']:
            w('- `%s` %s' % (r['src'], r['text']))
    w('')
    out = os.path.join(base, 'REPEATS.md')
    with open(out, 'w', encoding='utf-8') as f:
        f.write('\n'.join(L))
    print('wrote ' + out)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
