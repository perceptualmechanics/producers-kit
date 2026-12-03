#!/usr/bin/env python3
"""pipeline.py: every check that sits between the master and what readers get. Nothing leaves the machine before it.

    python3 tools/pipeline.py [--project DIR] [-v] [--skip NAME[,NAME]]

Runs, in order, each [[pipeline.checks]] in kit.toml (name, run), and prints one table. A project usually lists:
  freshness   every derived artifact is built from the sources as they are now (freshness.py)
  config      every command kit.toml names exists, every list it reads parses (configcheck.py)
qa.py runs this as one row. Run it alone after a build, before publishing or mirroring. Exit 0 when all are clean.
"""
import os
import subprocess
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kitconf  # noqa: E402


def main(argv):
    if '-h' in argv or '--help' in argv:
        print(__doc__); return 0
    kit = kitconf.load(argv)
    verbose = '-v' in argv
    skip = set(argv[argv.index('--skip') + 1].split(',')) if '--skip' in argv else set()
    rows, bad = [], False
    for c in kit.get('pipeline.checks', []):
        name = c['name']
        if name in skip:
            rows.append((name, 'skipped', '')); continue
        try:
            r = subprocess.run(kit.expand(c['run']), cwd=kit.root, env=kit.env(), capture_output=True, text=True)
            out, rc = (r.stdout + r.stderr).strip().splitlines(), r.returncode
        except OSError as ex:
            out, rc = ['ERROR: could not start: %s' % ex], 127
        state = 'clean' if rc == 0 else 'FAIL'
        bad |= rc != 0
        rows.append((name, state, out[-1][:90] if out else ''))
        if verbose or rc:
            print('---- %s ----' % name)
            print('\n'.join(out[-60:]))
    print('\n  %-10s %-8s last line' % ('check', 'result'))
    print('  %s %s %s' % ('-' * 10, '-' * 8, '-' * 60))
    for n, s, l in rows:
        print('  %-10s %-8s %s' % (n, s, l))
    print('\npipeline: ' + ('FAILED' if bad else 'clean'))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
