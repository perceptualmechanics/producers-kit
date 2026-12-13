#!/usr/bin/env python3
"""verify.py: re-check every ledger entry against the current text.

    python3 tools/ledger/verify.py [--project DIR]            check and report; write nothing
    python3 tools/ledger/verify.py [--project DIR] --write    also set the statuses and rewrite ledger.json and ledger.md

Exit 1 on a warning and, without --write, on a status that no longer matches the text or a ledger.md that is behind.
Read each status change before --write: a check can fail because the line it looks for was reworded, and then the check
is what needs fixing.

The ledger is kit.toml's [ledger] dir (default ledger/). Every finding from every review is recorded once, with the
reviews it was seen in, whether it is still in the text, and what guards it. A finding that comes back is a REPEAT:
its cause was not fixed (check_repeats.py sorts a new review's findings into NEW and REPEAT).

How a status is set
  Each entry may carry "checks": a list of {file, expect, re}. "file" is a key of "sources" in ledger.json (a path
  relative to the project). "expect" is one of
      absent    no line matches the pattern
      present   at least one line matches
      max:N     at most N lines match
      min:N     at least N lines match
  status_set_by "check": all checks pass -> "guarded" if the entry names a guard, else "fixed"; any fails -> "open".
  needs_review: true     the entry stays open, whatever its checks say, until review_clean names a clean fresh review
                         of the changed text (a redesign can pass every search and still read wrong).
  status_set_by "hand":  the status is kept as written (open, wontfix, or a fix with no pattern to search for). Its
                         checks, if any, are still run and shown; a failed check on a "fixed" or "guarded" entry is a warning.
Every "match" pattern is compiled here too, so a broken one fails where qa runs, not first after a review.
"""
import json
import os
import re
import sys
from collections import Counter, OrderedDict

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import kitconf  # noqa: E402

STATUSES = ['open', 'fixed', 'guarded', 'wontfix']
# what a check prints when ledger.md is not what ledger.json writes (freshness.py reads it)
MD_STALE = 'ledger.md does not match ledger.json: run verify.py --write'
CATEGORIES = ['terms', 'repetition', 'voice', 'leftovers', 'rules', 'numbers', 'facts', 'perspective', 'structure', 'process']


def count_lines(text_lines, pattern):
    rx = re.compile(pattern)
    return sum(1 for ln in text_lines if rx.search(ln))


def run_check(chk, texts):
    n = count_lines(texts[chk['file']], chk['re'])
    exp = chk['expect']
    if exp == 'absent':
        ok = n == 0
    elif exp == 'present':
        ok = n > 0
    elif exp.startswith('max:'):
        ok = n <= int(exp[4:])
    elif exp.startswith('min:'):
        ok = n >= int(exp[4:])
    else:
        raise ValueError('unknown expect: ' + exp)
    return n, ok


def verify(kit, data):
    texts = {}
    for key, path in data['sources'].items():
        with open(kit.path(path), encoding='utf-8') as f:
            texts[key] = f.read().split('\n')
    changes, warnings = [], []
    for e in data['entries']:
        for p in e.get('match', []):
            q = p['re'] if isinstance(p, dict) else p
            try:
                re.compile(q, re.I)
            except re.error as ex:
                warnings.append('%s: match pattern %r does not compile (%s)' % (e['id'], q, ex))
        results = []
        for chk in e.get('checks', []):
            n, ok = run_check(chk, texts)
            chk['hits'], chk['ok'] = n, ok
            results.append(ok)
        if e.get('status_set_by') == 'check':
            if not results:
                warnings.append('%s: status is set by check but it has no checks' % e['id'])
                continue
            new = ('guarded' if e.get('guard') else 'fixed') if all(results) else 'open'
            if new != 'open' and e.get('needs_review') and not e.get('review_clean'):
                new = 'open'
                warnings.append('%s: checks pass, but it needs a clean fresh review (set review_clean to the report path)' % e['id'])
            if new != e.get('status'):
                changes.append((e['id'], e.get('status'), new))
                e['status'] = new
            e['verified'] = 'search'
        elif e['status'] in ('fixed', 'guarded') and results and not all(results):
            warnings.append('%s: marked %s by hand, but a check fails' % (e['id'], e['status']))
    return changes, warnings


def cell(s):
    return (s or '').replace('|', '\\|').replace('\n', ' ')


def md_text(kit, data, cats):
    es = data['entries']
    L = []
    w = L.append
    reads = data.get('reads', [])
    w('# %s: findings ledger' % kit.name)
    w('')
    w('One entry per distinct finding, merged across %d reviews%s. The data is `ledger.json`; this page is written by '
      '`verify.py --write`, which overwrites it.' % (len(reads), ' (%s to %s)' % (reads[0], reads[-1]) if reads else ''))
    w('')
    w('**Text checked:** %s.' % ', '.join('`%s` (%s)' % (v, k) for k, v in data['sources'].items()))
    w('')
    w('## Counts')
    w('')
    st = Counter(e['status'] for e in es)
    w('| Status | Entries |')
    w('|---|---|')
    for s in STATUSES:
        w('| %s | %d |' % (s, st.get(s, 0)))
    w('| **all** | **%d** |' % len(es))
    w('')
    ts = Counter(min(e['times_seen'], 3) for e in es)
    w('Seen once: %d. Twice: %d. Three times or more: %d.' % (ts[1], ts[2], ts[3]))
    w('')
    w('## Seen more than once')
    w('')
    w('A finding seen in two or more reviews was fixed by instance, or not fixed. Its cause needs a fix, or a guard. Most-seen first.')
    w('')
    w('| Finding | Seen | Status | Why it kept coming back |')
    w('|---|---|---|---|')
    for e in sorted((e for e in es if e['times_seen'] >= 2), key=lambda e: (-e['times_seen'], e['id'])):
        guard = (' (%s)' % e['guard']) if e.get('guard') else ''
        w('| **%s**: %s | %d | %s%s | %s |' % (e['id'], cell(e['summary']), e['times_seen'], e['status'], guard, cell(e.get('cause'))))
    w('')
    w('## Still open')
    w('')
    w('| Finding | Seen | Reviews | Where it stands |')
    w('|---|---|---|---|')
    for e in sorted((e for e in es if e['status'] == 'open'), key=lambda e: (-e['times_seen'], e['id'])):
        stands = (e.get('fixed_by') or 'no pass has taken it') + ('. ' + e['note'] if e.get('note') else '')
        w('| **%s**: %s | %d | %s | %s |' % (e['id'], cell(e['summary']), e['times_seen'], ', '.join(e['seen']), cell(stands)))
    w('')
    w('## All entries')
    w('')
    w('| id | Category | Seen | Status | Fixed by | Guard |')
    w('|---|---|---|---|---|---|')
    for e in sorted(es, key=lambda e: (cats.index(e['category']), e['id'])):
        w('| %s | %s | %d | %s | %s | %s |' % (e['id'], e['category'], e['times_seen'], e['status'], cell(e.get('fixed_by') or ''), cell(e.get('guard') or '')))
    w('')
    w('## What was searched')
    w('')
    w('Patterns are regular expressions, matched line by line, case-sensitive.')
    w('')
    for e in sorted(es, key=lambda e: e['id']):
        if not e.get('checks'):
            continue
        w('- **%s** (%s, %s)' % (e['id'], e['status'], 'status follows the search' if e.get('status_set_by') == 'check' else 'set by hand; search shown as evidence'))
        for c in e['checks']:
            w('  - `%s` in %s: %s, %d line(s), %s' % (c['re'].replace('`', "'"), c['file'], c['expect'], c.get('hits', -1), 'pass' if c.get('ok') else 'FAIL'))
    w('')
    return '\n'.join(L)


def write_md(kit, data, path, cats):
    with open(path, 'w', encoding='utf-8') as f:
        f.write(md_text(kit, data, cats))


def main(argv):
    kit = kitconf.load(argv)
    write = '--write' in argv
    stale = False
    led = kit.path(kit.get('ledger.dir', 'ledger'))
    path = os.path.join(led, 'ledger.json')
    with open(path, encoding='utf-8') as f:
        data = json.load(f, object_pairs_hook=OrderedDict)
    cats = data.get('categories') or CATEGORIES
    ids = [e['id'] for e in data['entries']]
    dup = [i for i, n in Counter(ids).items() if n > 1]
    if dup:
        print('duplicate ids:', ', '.join(dup))
        return 2
    for e in data['entries']:
        if e['category'] not in cats:
            print('%s: unknown category %s (categories: %s)' % (e['id'], e['category'], ', '.join(cats)))
            return 2
        # an entry added by hand may leave these out: one is counted, the other is open until a check or a hand says more
        e['times_seen'] = len(e['seen'])
        e['status'] = e.get('status') or 'open'
        if e['status'] not in STATUSES:
            print('%s: unknown status %s' % (e['id'], e['status']))
            return 2
    if not write:
        # ledger.md is written from ledger.json alone, so it is current exactly when it reads as ledger.json would write
        # it now (before verify() moves any status): a content check, which a checkout's file times can't fool
        md = os.path.join(led, 'ledger.md')
        try:
            with open(md, encoding='utf-8') as f:
                current = f.read() == md_text(kit, data, cats)
        except OSError:
            current = False
        if not current:
            stale = True
            print(MD_STALE)
    changes, warnings = verify(kit, data)
    for i, old, new in changes:
        print('status  %-36s %s -> %s' % (i, old, new))
    for wmsg in warnings:
        print('warning ' + wmsg)
    st = Counter(e['status'] for e in data['entries'])
    print('%d entries: %s' % (len(data['entries']), ', '.join('%s %d' % (s, st.get(s, 0)) for s in STATUSES)))
    if write:
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
            f.write('\n')
        write_md(kit, data, os.path.join(led, 'ledger.md'), cats)
        print('wrote ledger.json and ledger.md')
    return 1 if warnings or (not write and (changes or stale)) else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
