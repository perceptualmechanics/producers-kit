#!/usr/bin/env python3
"""macrelease.py: the Mac's release worker. Run the project's release.py on a commit in a clean worktree, and send
back the log and everything it changed, each file with its sha256.

    python3 macrelease.py [--conf worker.json]      one pass: run every release queued and not yet packed

A release is a file queue-release-NAME.tsv in the exchange folder whose first line (not a #comment) is

    COMMIT release [--from N] [--to N]

with the words separated by spaces (a tab-separated line of three fields is a command batch, macqueue.py's). COMMIT
must be in the worker's repo: macloop.sh fetches every bundle in the exchange folder first (mac.py release writes one),
and when worker.json names an `origin`, a missing commit is fetched from there. The files may arrive in any order, so a
release whose commit isn't there yet stays queued ("no ref" in release-progress.tsv) and is tried again next pass. The
worker checks the commit out detached into a fresh worktree, links the cache folder (kept across releases) into the
project at `cache_link`, then runs release.py once per step, so each step has its own wall time, stopping at the first
failure.

It packs macrun-release-NAME.tgz, pass or fail, holding release-NAME/release.log, release-NAME/MANIFEST.json (commit,
steps with exit codes and seconds, every changed or new file, ignored by git or not, with its sha256, every deleted file)
and release-NAME/files/<repo path> for each changed or new file. A packed release is never run again: queue a new NAME.
release-progress.tsv in the exchange folder shows the one running and the last day's.

When cache-NAME.tgz sits beside the queue file (mac.py release --cache DIR writes it), its members (all under cache/)
replace the cache's copies before the steps run; any other member refuses the whole archive.
The tools run from the worker's venv at nice 10, so your own builds and browsers come first.
"""
import fcntl, hashlib, json, os, shlex, subprocess, sys, tarfile, time

HERE = os.path.dirname(os.path.abspath(__file__))


def conf(a):
    p = a[a.index('--conf') + 1] if '--conf' in a else os.path.join(HERE, 'worker.json')
    return json.load(open(p))


def git(c, *a, cwd=None):
    return subprocess.run(['git'] + list(a), cwd=cwd or c['repo'], capture_output=True, text=True)


def queued(ex):
    """[(name, commit, args)] for every queue-release-NAME.tsv not yet packed, oldest first."""
    out = []
    files = sorted((f for f in os.listdir(ex) if f.startswith('queue-release-') and f.endswith('.tsv')),
                   key=lambda f: os.path.getmtime(os.path.join(ex, f)))
    for f in files:
        name = f[len('queue-release-'):-len('.tsv')]
        if os.path.exists(os.path.join(ex, f'macrun-release-{name}.tgz')):
            continue
        words = next((l.split() for l in open(os.path.join(ex, f)) if l.strip() and not l.startswith('#')), [])
        out.append((name, words[0] if words else '', words[1:]))
    return out


def span(args, count):
    """(lo, hi) from "release [--from N] [--to N]", or None when the line asks something else."""
    lo, hi, i = 1, count, 0
    try:
        if not args or args[0] != 'release':
            return None
        rest = args[1:]
        while i < len(rest):
            if rest[i] == '--from': lo = int(rest[i + 1])
            elif rest[i] == '--to': hi = int(rest[i + 1])
            else: return None
            i += 2
    except (IndexError, ValueError):
        return None
    return (lo, hi) if 1 <= lo <= hi <= count else None


def progress(ex, row):
    """release-progress.tsv: this release's row, and the others from the last day."""
    path = os.path.join(ex, 'release-progress.tsv')
    rows, now = {}, time.time()
    if os.path.exists(path):
        for l in open(path):
            x = l.rstrip('\n').split('\t')
            if len(x) == 6 and not l.startswith(('#', 'release\t')) and now - float(x[5]) < 86400:
                rows[x[0]] = x[:4] + [x[5]]
    rows[row[0]] = [str(v) for v in row] + [str(now)]
    tmp = path + '.tmp'
    with open(tmp, 'w') as f:
        f.write('# ' + time.strftime('%Y-%m-%d %H:%M') + '\nrelease\tstate\tstep\telapsed\tupdated\tat\n')
        for r in rows.values():
            f.write('\t'.join(r[:4] + [time.strftime('%m-%d %H:%M', time.localtime(float(r[4]))), r[4]]) + '\n')
    os.replace(tmp, path)


def arrived(c, commit):
    """Is COMMIT in the worker's repo, fetched from `origin` if need be?"""
    here = lambda: git(c, 'rev-parse', '-q', '--verify', commit + '^{commit}').returncode == 0
    if not here() and c.get('origin'):
        git(c, 'fetch', '-q', 'origin', commit)
    return here()


def worktree(c, name, commit):
    """A fresh detached worktree of COMMIT with the cache linked in, or an error string."""
    wt = os.path.join(c['base'], 'rel-' + name)
    if os.path.exists(wt):
        git(c, 'worktree', 'remove', '--force', wt)
    git(c, 'worktree', 'prune')
    r = git(c, 'worktree', 'add', '-q', '--detach', wt, commit)
    if r.returncode:
        return None, f'no worktree of {commit}: {r.stderr.strip()[-200:]}'
    link = os.path.join(wt, c.get('project', '.'), c.get('cache_link', '.cache'))
    os.makedirs(c['cache'], exist_ok=True)
    if not os.path.lexists(link):
        os.symlink(c['cache'], link)
    return wt, None


def take_cache(c, name, say):
    p = os.path.join(c['exchange'], f'cache-{name}.tgz')
    if not os.path.exists(p):
        return
    ok = lambda n: n.startswith('cache/') and '..' not in n.split('/') and len(n) > 6
    with tarfile.open(p) as t:
        members = [m for m in t.getmembers() if m.isfile()]
        bad = [m.name for m in members if not ok(m.name)]
        if bad:
            say(f'# cache-{name}.tgz refused (members outside cache/): {bad[:5]}'); return
        for m in members:
            dest = os.path.join(c['cache'], m.name[len('cache/'):])
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            data = t.extractfile(m).read()
            open(dest + '.tmp', 'wb').write(data); os.replace(dest + '.tmp', dest)
    say(f'# cache-{name}.tgz: {len(members)} files laid over the cache')


def changes(c, wt):
    """(changed or new paths, deleted paths) against the commit, the cache link left out. Files git ignores count: the
    worktree began as the commit alone, so the release made them, and built outputs are often ignored."""
    r = git(c, 'status', '--porcelain=v1', '-z', '--untracked-files=all', '--ignored', cwd=wt)
    link = os.path.normpath(os.path.join(c.get('project', '.'), c.get('cache_link', '.cache')))
    changed, deleted = [], []
    for e in r.stdout.split('\0'):
        if len(e) < 4 or os.path.normpath(e[3:]) == link:
            continue
        (deleted if 'D' in e[:2] else changed).append(e[3:])
    return sorted(changed), sorted(deleted)


# Not stamplib's: install.sh and macloop.sh copy only the four worker files into the Mac's base folder, so this one
# reads nothing from tools/.
def sha256(p):
    h = hashlib.sha256()
    with open(p, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def release(c, name, commit, args):
    ex, t0 = c['exchange'], time.time()
    log_path = os.path.join(c['base'], f'release-{name}.log')
    log = open(log_path, 'w')
    def say(s):
        log.write(s + '\n'); log.flush()
    say(f'# macrelease {name}: {commit} {" ".join(args)}, started {time.strftime("%Y-%m-%d %H:%M:%S")}')
    manifest = {'name': name, 'commit': commit, 'args': args, 'steps': [], 'result': 'FAILED'}
    progress(ex, (name, 'checkout', '-', '0s'))
    wt, err = worktree(c, name, commit)
    if err:
        say('macrelease: ' + err)
    if wt:
        take_cache(c, name, say)
        proj = os.path.join(wt, c.get('project', '.'))
        tool = os.path.join(wt, c.get('tools', 'tools'), 'release.py')
        py = os.path.join(c['venv'], 'bin', 'python3') if os.path.exists(os.path.join(c['venv'], 'bin', 'python3')) else sys.executable
        env = dict(os.environ, PATH=os.path.dirname(py) + os.pathsep + os.environ.get('PATH', ''), KIT_PROJECT=proj,
                   PYTHONUNBUFFERED='1', PYTHONDONTWRITEBYTECODE='1')
        manifest['commit'] = git(c, 'rev-parse', 'HEAD', cwd=wt).stdout.strip()
        r = subprocess.run([py, tool, '--count'], cwd=proj, env=env, capture_output=True, text=True)
        rng = span(args, int(r.stdout.strip())) if r.returncode == 0 and r.stdout.strip().isdigit() else None
        if rng is None:
            say(f'macrelease: the queue line must read "COMMIT release [--from N] [--to N]" within the project\'s steps; got {args} '
                f'(release.py --count: {(r.stdout + r.stderr).strip()[-200:]})')
        else:
            for n in range(rng[0], rng[1] + 1):
                progress(ex, (name, 'running', n, '%.0fs' % (time.time() - t0)))
                cmd = ['nice', '-n', '10', py, tool, '--from', str(n), '--to', str(n)]
                say('$ ' + shlex.join(cmd[3:]))
                t = time.time()
                rc = subprocess.run(cmd, cwd=proj, env=env, stdout=log, stderr=subprocess.STDOUT).returncode
                manifest['steps'].append({'step': n, 'exit': rc, 'seconds': round(time.time() - t, 1)})
                say(f'# step {n}: exit {rc} in {time.time() - t:.0f}s')
                if rc:
                    break
            else:
                manifest['result'] = 'clean'
        changed, deleted = changes(c, wt)
        manifest['files'] = {p: sha256(os.path.join(wt, p)) for p in changed if os.path.isfile(os.path.join(wt, p))}
        manifest['deleted'] = deleted
    manifest['seconds'] = round(time.time() - t0, 1)
    say(f'# macrelease {name}: {manifest["result"]} in {manifest["seconds"]:.0f}s; ' +
        ', '.join(f'step {s["step"]} {s["seconds"]:.0f}s' for s in manifest['steps']))
    log.close()
    tmp = os.path.join(ex, f'.macrun-release-{name}.tgz.tmp')
    mpath = os.path.join(c['base'], f'release-{name}.json')
    json.dump(manifest, open(mpath, 'w'), indent=1)
    with tarfile.open(tmp, 'w:gz') as t:
        t.add(log_path, arcname=f'release-{name}/release.log')
        t.add(mpath, arcname=f'release-{name}/MANIFEST.json')
        for p in manifest.get('files', {}):
            t.add(os.path.join(wt, p), arcname=f'release-{name}/files/{p}')
    os.replace(tmp, os.path.join(ex, f'macrun-release-{name}.tgz'))   # whole or absent: the cloud side polls for it
    progress(ex, (name, manifest['result'], '-', '%.0fs' % manifest['seconds']))
    if wt:
        git(c, 'worktree', 'remove', '--force', wt)
    return f'{name}: {manifest["result"]} in {manifest["seconds"]:.0f}s, packed macrun-release-{name}.tgz'


def main(a):
    c = conf(a)
    os.makedirs(c['base'], exist_ok=True)
    lock = open(os.path.join(c['base'], 'release.lock'), 'w')
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)        # one release at a time: the agent and a hand run share it
    except BlockingIOError:
        print('macrelease: another worker holds the lock'); return 1
    jobs, waiting = queued(c['exchange']), 0
    for name, commit, args in jobs:
        if not arrived(c, commit):
            print(f'{name}: waiting, no ref {commit[:12]}')
            progress(c['exchange'], (name, 'no ref', '-', '0s'))
            waiting += 1
            continue
        print(time.strftime('%H:%M ') + release(c, name, commit, args), flush=True)
    print('releases: ' + ('%d run, %d waiting' % (len(jobs) - waiting, waiting) if jobs else 'none queued'))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
