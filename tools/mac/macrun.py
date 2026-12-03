#!/usr/bin/env python3
"""macrun.py: run a batch of commands in time-boxed, resumable slices.

Made for a worker that can't keep jobs running between calls. Each line of JOBS is `ID<TAB>command`, run from
--cwd (default: this file's folder). A job whose output file already exists is done and skipped, so calling this
again carries on where the last call stopped. Results land in OUT/ID.out (stdout, then stderr after a line
`--stderr--`, then `--rc N--`).

    python3 macrun.py JOBS OUT [-j 4] [--budget 150] [--cwd DIR]

It starts no new job once the budget (seconds) is spent and waits for the ones running, so keep the budget below
the call's limit by one job's length. Prints how many jobs are done and how many remain.
"""
import os, re, sys, time, shlex, subprocess
from concurrent.futures import ThreadPoolExecutor

SAFE = re.compile(r'[A-Za-z0-9][A-Za-z0-9._+@-]*\Z')   # a job ID or batch name: one portable file name


def bad_ids(ids):
    """The IDs that can't be file names, or appear twice. The one rule: macrun, mac.py and macqueue all read it."""
    seen, out = set(), []
    for i in ids:
        if not SAFE.match(i) or i in seen: out.append(i)
        seen.add(i)
    return out


def make_id(s):
    """A safe ID from any text."""
    return re.sub(r'[^A-Za-z0-9._+@-]', '_', s).lstrip('._+@-') or 'job'


def main(a):
    jobs_f, out = a[0], a[1]
    j = int(a[a.index('-j') + 1]) if '-j' in a else (os.cpu_count() or 1)
    budget = float(a[a.index('--budget') + 1]) if '--budget' in a else 150.0
    cwd = a[a.index('--cwd') + 1] if '--cwd' in a else os.path.dirname(os.path.abspath(__file__))
    os.makedirs(out, exist_ok=True)
    jobs = [l.rstrip('\n').split('\t', 1) for l in open(jobs_f) if l.strip() and not l.startswith('#')]
    bad = bad_ids([i for i, _ in jobs])   # an ID is a file name in OUT
    if bad: print(f'macrun: refused, {len(bad)} job IDs can\'t be file names or repeat (first: {bad[0]!r}); 0 ran, batch stuck'); return 2
    todo = [(i, c) for i, c in jobs if not os.path.exists(os.path.join(out, i + '.out'))]
    t0 = time.time()

    def one(job):
        i, cmd = job
        if time.time() - t0 > budget: return 0
        try:
            r = subprocess.run(shlex.split(cmd), capture_output=True, text=True, cwd=cwd)
            so, se, rc = r.stdout, r.stderr, r.returncode
        except OSError as ex:
            so, se, rc = '', 'could not start: %s' % ex, 127
        tmp = os.path.join(out, i + '.part')
        with open(tmp, 'w') as f: f.write(so + '\n--stderr--\n' + se + f'\n--rc {rc}--\n')
        os.replace(tmp, os.path.join(out, i + '.out'))
        return 1

    with ThreadPoolExecutor(max_workers=max(1, j)) as ex: n = sum(ex.map(one, todo))
    left = sum(1 for i, _ in jobs if not os.path.exists(os.path.join(out, i + '.out')))
    print(f'macrun: {n} ran in {time.time() - t0:.0f}s; {len(jobs) - left} of {len(jobs)} done, {left} left')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
