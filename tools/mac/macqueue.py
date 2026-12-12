#!/usr/bin/env python3
"""macqueue.py: the Mac worker's command queue. Run the next slice of the first unfinished batch, pack a finished
one, and write progress.tsv.

A batch is "run these commands at this commit": a line NAME<TAB>COMMIT<TAB>JOBS in its own queue-NAME.tsv in the
exchange folder (mac.py send or mac.py run writes one per batch, so no file is ever rewritten in place). COMMIT is a
commit already fetched into the worker's repo (macloop.sh fetches every bundle in the exchange first); JOBS is a jobs
file (macrun.py's format) in the exchange folder. Each batch gets a worktree, wt-NAME, at COMMIT, runs its jobs from
the worktree's project folder, and writes its outputs to out-NAME/ (both under the worker's base folder). When a
batch has no job left, its outputs are packed as macrun-NAME.tgz in the exchange folder and the batch is marked done.
Each call works for at most BUDGET seconds, and only one works at a time.

    python3 macqueue.py [--conf worker.json] [--budget 140] [-j 4]
    python3 macqueue.py [--conf worker.json] --status NOTE     only rewrite progress.tsv, with NOTE

progress.tsv, one line per batch not yet collected (and those packed in the last day): batch, state (queued, running,
done, stuck, no ref), done, total, jobs a minute (over its last 200 outputs), the expected finish, the time of the line.

The settings are worker.json beside this file (install.sh writes it from kit.toml [mac]).
"""
import fcntl, glob, json, os, subprocess, sys, tarfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from macrun import bad_ids  # noqa: E402  (install.sh copies both into the base folder)

# homemade, in seconds. macrun.py starts no job once its budget is spent but waits for those running, so each batch is
# handed its share of the pass less RESERVE, kept for those last jobs and the packing; a batch is started only when at
# least SLICE would be left for its jobs.
RESERVE = 20
SLICE = 5


def conf(a):
    p = a[a.index('--conf') + 1] if '--conf' in a else os.path.join(HERE, 'worker.json')
    return json.load(open(p))


def sh(cmd, cwd=None):
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)


def batches(ex):
    out, seen = [], set()
    for f in sorted(glob.glob(os.path.join(ex, 'queue-*.tsv')), key=os.path.getmtime):
        if os.path.basename(f).startswith('queue-release-'):
            continue                                   # macrelease.py's
        for l in open(f):
            x = l.rstrip('\n').split('\t')
            if not l.strip() or l.startswith('#') or len(x) != 3 or x[0] in seen: continue
            name, ref, jobs = x
            # NAME names files and a worktree, JOBS is read from the exchange folder and COMMIT is an argument to git:
            # a line mac.py couldn't have written (macrun's one file-name rule) is refused, not run.
            if bad_ids([name]) or bad_ids([jobs]) or ref.startswith('-'):
                print(f'{os.path.basename(f)}: REFUSED {l.strip()!r}: not a safe name, jobs file or commit'); continue
            seen.add(name); out.append(x)
    return out


def total(ex, jobs):
    try: return sum(1 for l in open(os.path.join(ex, jobs)) if l.strip() and not l.startswith('#'))
    except OSError: return 0


def progress(c, lines, state, note=''):
    ex, now, rows = c['exchange'], time.time(), []
    for name, ref, jobs in lines:
        packed = os.path.join(ex, f'macrun-{name}.tgz')
        if os.path.exists(packed) and now - os.path.getmtime(packed) > 86400: continue
        out = os.path.join(c['base'], 'out-' + name)
        ts = sorted(os.path.getmtime(p) for p in glob.glob(os.path.join(out, '*.out')))
        n, tot = len(ts), total(ex, jobs)
        st = 'done' if os.path.exists(packed) else state.get(name, 'running' if n else 'queued')
        last = ts[-200:]; rate = (len(last) - 1) / (last[-1] - last[0]) * 60 if len(last) > 1 and last[-1] > last[0] else 0
        eta = time.strftime('%m-%d %H:%M', time.localtime(now + (tot - n) / rate * 60)) if rate and st != 'done' and tot > n else '-'
        rows.append([name, st, str(tot if st == 'done' else n), str(tot), f'{rate:.1f}', eta, time.strftime('%m-%d %H:%M', time.localtime(now))])
    tmp = os.path.join(ex, '.progress.tmp')
    with open(tmp, 'w') as f:
        f.write(f'# {time.strftime("%Y-%m-%d %H:%M")} {note or "running"}\nbatch\tstate\tdone\ttotal\tjobs/min\tfinish\tupdated\n')
        for r in rows: f.write('\t'.join(r) + '\n')
    os.replace(tmp, os.path.join(ex, 'progress.tsv'))


def main(a):
    c = conf(a)
    ex, base = c['exchange'], c['base']
    os.makedirs(base, exist_ok=True)
    lines = batches(ex)
    def done(n):   # done here, or packed by any worker sharing the exchange folder
        return os.path.exists(os.path.join(base, 'done-' + n)) or os.path.exists(os.path.join(ex, f'macrun-{n}.tgz'))
    if '--status' in a:
        progress(c, lines, {}, a[a.index('--status') + 1]); pending = [n for n, _, _ in lines if not done(n)]
        print('queue: ' + (', '.join(pending) + ' pending' if pending else 'empty')); return 0
    lock = open(os.path.join(base, 'queue.lock'), 'w')
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)        # two passes at once would each run the same jobs
    except BlockingIOError:
        print('macqueue: another worker holds the lock'); return 1
    budget = float(a[a.index('--budget') + 1]) if '--budget' in a else 140.0
    j = int(a[a.index('-j') + 1]) if '-j' in a else 4
    # Share the Mac with your own work: at most the exchange folder's mac-jobs.txt workers (default: worker.json "jobs"),
    # run at low priority, so your builds and browsers come first.
    try: cap = int(open(os.path.join(ex, 'mac-jobs.txt')).read().split()[0])
    except (OSError, ValueError, IndexError): cap = int(c.get('jobs', 3))
    j = str(max(1, min(j, cap)))
    t0, state = time.time(), {}
    for name, ref, jobs in lines:
        if done(name): continue
        left = budget - (time.time() - t0)
        if left < RESERVE + SLICE: break
        wt = os.path.join(base, 'wt-' + name)
        if not os.path.isdir(wt):
            r = sh(['git', 'worktree', 'add', '-f', '--detach', wt, ref], cwd=c['repo'])
            if r.returncode: print(f'{name}: STUCK, no ref {ref[:12]}: {r.stderr.strip()[-200:]}'); state[name] = 'no ref'; continue
        out = os.path.join(base, 'out-' + name)
        progress(c, lines, state)
        r = sh(['nice', '-n', '10', sys.executable, os.path.join(HERE, 'macrun.py'), os.path.join(ex, jobs), out, '-j', j,
                '--budget', str(int(left - RESERVE)), '--cwd', os.path.join(wt, c.get('project', '.'))])
        print(f'{name}: {r.stdout.strip() or "no output; " + r.stderr.strip()[-300:]}')
        if 'left' not in r.stdout: print(f'{name}: STUCK, skipped this pass'); state[name] = 'stuck'; continue   # a crash or a refusal: don't spin on it
        if r.stdout.strip().endswith(' 0 left'):
            tmp = os.path.join(ex, f'.macrun-{name}.tgz.tmp')
            with tarfile.open(tmp, 'w:gz') as t: t.add(out, arcname='out-' + name)
            os.replace(tmp, os.path.join(ex, f'macrun-{name}.tgz'))      # whole or absent: the cloud side polls for it
            open(os.path.join(base, 'done-' + name), 'w').close()
            sh(['git', 'worktree', 'remove', '--force', wt], cwd=c['repo'])
            print(f'{name}: DONE, packed macrun-{name}.tgz')
    pending = [n for n, _, _ in lines if not done(n)]
    progress(c, lines, state, 'running' if pending else 'queue empty')
    print('queue: ' + (', '.join(pending) + ' pending' if pending else 'empty'))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
