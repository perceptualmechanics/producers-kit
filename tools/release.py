#!/usr/bin/env python3
"""release.py: run the project's release steps exactly as kit.toml lists them.

    python3 tools/release.py [--project DIR] [--dry] [--from N] [--to N] [--list] [--count]

kit.toml is the one list of steps ([[release.steps]], numbered 1, 2, ... in order). Each step has a `name`, an
optional `what`, a `run` list of commands (run in order from the project folder, stopping at the first non-zero
exit) and an optional `hand`: something a person does by hand, printed and never done. This file holds no list of
its own, so a step added to kit.toml is run without touching it. Why: run by hand, steps get skipped; in the
project this was lifted from, two were skipped twice in one day and only the full check caught it.

--dry prints the commands. --list prints the steps. --count prints how many there are (the Mac worker asks).
--from N resumes at step N.
"""
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kitconf  # noqa: E402


def steps(kit):
    return [(i + 1, s) for i, s in enumerate(kit.get('release.steps', []))]


def main(argv):
    if '--help' in argv or '-h' in argv:
        print(__doc__)
        return 0
    kit = kitconf.load(argv)
    found = steps(kit)
    if not found or not all(isinstance(s.get('run'), list) and s['run'] for _, s in found):
        print('release: kit.toml [[release.steps]] is empty, or a step has no `run` list; fix kit.toml')
        return 2
    if '--count' in argv:
        print(len(found))
        return 0
    dry = '--dry' in argv or '--list' in argv
    lo = int(argv[argv.index('--from') + 1]) if '--from' in argv else 1
    hi = int(argv[argv.index('--to') + 1]) if '--to' in argv else len(found)
    if not 1 <= lo <= hi <= len(found):
        print('release: steps run 1-%d; asked for %d-%d' % (len(found), lo, hi))
        return 2
    for n, s in found:
        if not lo <= n <= hi:
            continue
        print('== step %d: %s%s' % (n, s.get('name', '?'), (': ' + s['what']) if s.get('what') else ''), flush=True)
        if '--list' in argv:
            continue
        for c in s['run']:
            print('   $ ' + re.sub(r'\{(\w+)\}', r'<\1>', c), flush=True)
            if dry:
                continue
            try:
                r = subprocess.run(kit.expand(c), cwd=kit.root, env=kit.env())
                rc = r.returncode
            except OSError as ex:
                print('release: could not start `%s`: %s' % (c, ex))
                rc = 127
            if rc != 0:
                print('release: step %d (%s) stopped: `%s` exited %d' % (n, s.get('name', '?'), c, rc))
                return 1
        if s.get('hand'):
            print('   by hand: ' + s['hand'])
    print('release: steps %d-%d %s' % (lo, hi, 'listed' if dry else 'clean'))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
