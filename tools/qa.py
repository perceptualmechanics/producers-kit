#!/usr/bin/env python3
"""qa.py: the whole check, in one command. Run it before calling any pass done.

    python3 tools/qa.py [--project DIR] [-v] [--skip NAME[,NAME]] [--stamp] [-j N]

It runs every check in kit.toml's [[qa.checks]] at once (each is its own process and none reads what another writes,
so the whole check takes about as long as its longest one; -j 1 runs them one after another), and prints one table
with each check's time. A check has:
  name     its row in the table
  run      the command (placeholders as in kitconf.py)
  gating   true (default): a failure fails qa. false: reported, never fails (the ledger's re-check is one)
  after    the name of a check that must finish first (the pipeline row reads the stamp the gate row records)
  stamp    sources (globs): with --stamp, a clean run records "check:<name>" on them, so freshness.py can tell when
           the text has changed since the check last passed

A check that fails prints its own output: first every line that says FAIL, FAILED, STALE, ERROR, EDITED, ORPHAN,
MISSING or MISSED, wherever it sits, then the last 40 lines. So a failure explains itself on any machine, including
the Mac worker, whose log keeps only this. Exit 0 only when every gating check is clean.
"""
import concurrent.futures
import os
import re
import subprocess
import sys
import threading
import time

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import kitconf  # noqa: E402
import stamplib  # noqa: E402

LOUD = re.compile(r'\b(FAIL|FAILED|STALE|ERROR|EDITED|ORPHAN|MISSING|MISSED)\b')
STAMPING = threading.Lock()     # a stamp reads the whole stamps file and writes it back: two at once lose one


def run(kit, chk, srcs):
    """One check: (state, its output lines, seconds)."""
    t = time.time()
    gating = chk.get('gating', True)
    try:
        r = subprocess.run(kit.expand(chk['run']), cwd=kit.root, env=kit.env(), capture_output=True, text=True)
        out, ok = (r.stdout + r.stderr).strip().splitlines(), r.returncode == 0
    except OSError as ex:
        out, ok = ['ERROR: could not start: %s' % ex], False
    if ok and srcs:
        with STAMPING:
            stamplib.record_check(chk['name'], srcs)
    return ('clean' if ok else ('FAIL' if gating else 'report')), out, time.time() - t


def run_after(first, args):
    if first:
        first.result()
    return run(*args)


def main(argv):
    if '-h' in argv or '--help' in argv:
        print(__doc__); return 0
    kit = kitconf.load(argv)
    checks = kit.get('qa.checks', [])
    verbose = '-v' in argv
    skip = set(argv[argv.index('--skip') + 1].split(',')) if '--skip' in argv else set()
    jobs = int(argv[argv.index('-j') + 1]) if '-j' in argv else max(1, len(checks))
    t0 = time.time()
    futures = {}
    # a check waits only on one submitted before it (after), so even -j 1 never waits on a check that can't start
    with concurrent.futures.ThreadPoolExecutor(jobs) as pool:      # threads only wait: each check is its own process
        for c in checks:
            if c['name'] in skip:
                continue
            first = futures.get(c.get('after'))
            srcs = kit.globbed(c.get('stamp')) if '--stamp' in argv else []
            futures[c['name']] = pool.submit(run_after, first, (kit, c, srcs))
    rows, bad = [], False
    for c in checks:
        name = c['name']
        if name in skip:
            rows.append((name, 'skipped', '', '')); continue
        state, out, secs = futures[name].result()
        rows.append((name, state, '%.0fs' % secs, out[-1][:90] if out else ''))
        bad |= state == 'FAIL'
        if state != 'clean' or verbose:
            hits = [l for l in out[:-40] if LOUD.search(l)]
            print('---- %s ----' % name)
            print('\n'.join(out if verbose else hits + out[-40:]))
    print('\n  %-10s %-8s %5s last line' % ('check', 'result', 'time'))
    print('  %s %s %s %s' % ('-' * 10, '-' * 8, '-' * 5, '-' * 60))
    for n, s, t, l in rows:
        print('  %-10s %-8s %5s %s' % (n, s, t, l))
    print('\nqa: %s in %.0fs' % ('FAILED' if bad else 'clean', time.time() - t0))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
