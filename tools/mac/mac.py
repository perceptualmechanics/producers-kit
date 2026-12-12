#!/usr/bin/env python3
"""mac.py: hand work to your Mac's worker and collect it. The cloud (or any machine) orchestrates; the Mac does the work.

    python3 tools/mac/mac.py run NAME --ref COMMIT [--stage DIR] -- COMMAND...
                                         one command at one commit (a one-job batch)
    python3 tools/mac/mac.py send NAME --ref COMMIT --jobs FILE [--worker REF] [--stage DIR] [--full]
                                         a batch: every line of FILE is ID<TAB>command, run from the project folder
    python3 tools/mac/mac.py release NAME --commit SHA [--from N] [--to N] [--cache DIR] [--stage DIR]
                                         the project's release.py on that commit (macrelease.py on the Mac)
    python3 tools/mac/mac.py fetch NAME --tgz PATH [--into DIR]
                                         unpack what the Mac sent back; a release's files are checked against its manifest
    python3 tools/mac/mac.py known       the commits the Mac is known to have, and every batch sent

Run it inside the project's git repository. send, run and release write into DIR (default .kit/mac-NAME under the
repository) the files to put in the Mac's exchange folder (kit.toml [mac] exchange), each under a name never used
before, so no copy is ever rewritten in place:
  bundle-NAME.bundle         the commit (as mac/NAME) and the worker (mac/worker, default HEAD: the Mac loop takes its
                             own scripts from the newest), built against the commits the Mac is known to have
  jobs-NAME.tsv, queue-NAME.tsv           a batch (send, run)
  queue-release-NAME.tsv, cache-NAME.tgz  a release, and optionally a cache folder to lay over the Mac's
and commit.tsv, the list of (staged path, exchange path) to copy, in order (the queue file last: the worker starts on
it). How the files reach the Mac is yours: a synced folder, a file bridge, a USB stick.

A send is recorded at once but counts only once its batch comes back (fetch), so a bundle that never reached the Mac is
never assumed: the next send carries those commits again. --full ignores the record. The record is
.kit/mac-known-refs.txt in the repository, untracked and one for all its worktrees (in its git folder, when that isn't a
.git inside it): SHA<TAB>NAME<TAB>have|sent<TAB>date<TAB>jobs file.
"""
import json, os, re, shutil, subprocess, sys, tarfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))
import kitconf  # noqa: E402
import macrun  # noqa: E402
from stamplib import sha256  # noqa: E402


def git(*a, check=True):
    return subprocess.run(['git'] + list(a), capture_output=True, text=True, check=check).stdout.strip()


def top():
    return git('rev-parse', '--show-toplevel')


def known_file():
    common = os.path.abspath(git('rev-parse', '--git-common-dir'))
    # beside .git; but a git folder kept elsewhere (a .git file points to it) may have other repositories' beside it
    home = os.path.dirname(common) if os.path.basename(common) == '.git' else common
    return os.path.join(home, '.kit', 'mac-known-refs.txt')


def record():
    f = known_file()
    return [l.rstrip('\n').split('\t') for l in open(f) if l.strip() and not l.startswith('#')] if os.path.exists(f) else []


def note(rows):
    os.makedirs(os.path.dirname(known_file()), exist_ok=True)
    with open(known_file(), 'a') as f:
        for r in rows: f.write('\t'.join(r) + '\n')


def opt(a, k, d=None):
    return a[a.index(k) + 1] if k in a else d


def exchange():
    try:
        return kitconf.load().mac()['exchange']
    except SystemExit:
        return kitconf.MAC_DEFAULTS['exchange']


def check_name(name, what):
    if macrun.bad_ids([name]): raise SystemExit(f'mac.py {what}: {name!r} is not a safe file name')
    if what == 'send' and name.startswith('release-'): raise SystemExit(f'mac.py send: {name!r}: a queue file named queue-release-... is a release; pick another name')
    if any(r[1] == name for r in record()): raise SystemExit(f'mac.py {what}: {name!r} was sent before (its result would read as done); pick a new name')


def bundle(name, sha, worker, stage, full):
    R = record()
    have = [] if full else sorted(s for s in {r[0] for r in R if r[2] == 'have'}
                                  if subprocess.run(['git', 'cat-file', '-e', s + '^{commit}'], capture_output=True).returncode == 0)
    os.makedirs(stage, exist_ok=True)
    path = os.path.join(stage, f'bundle-{name}.bundle'); tmp = [f'refs/heads/mac/{name}', 'refs/heads/mac/worker']
    try:
        git('update-ref', tmp[0], sha); git('update-ref', tmp[1], worker)
        r = subprocess.run(['git', 'bundle', 'create', path] + tmp + ['^' + h for h in have], capture_output=True, text=True)
        if r.returncode:   # nothing new for the Mac: still send both refs (the bundle must name them), against their parents
            parents = ['^' + x + '~1' for x in (sha, worker)
                       if subprocess.run(['git', 'rev-parse', '-q', '--verify', x + '~1'], capture_output=True).returncode == 0]
            r = subprocess.run(['git', 'bundle', 'create', path] + tmp + parents, capture_output=True, text=True)
            if r.returncode: raise SystemExit(f'mac.py: git bundle failed: {r.stderr.strip()[-300:]}')
    finally:
        for t in tmp: git('update-ref', '-d', t, check=False)
    need = [l.split()[0][1:] for l in open(path, 'rb').read().split(b'\n\n', 1)[0].decode().splitlines() if l.startswith('-')]
    missing = [p for p in need if not any(subprocess.run(['git', 'merge-base', '--is-ancestor', p, h]).returncode == 0 for h in have)]
    if missing: os.remove(path); raise SystemExit(f'mac.py: the bundle needs {len(missing)} commits the Mac is not known to have ({missing[0][:12]}); nothing written')
    return os.path.basename(path), len(have)


def finish(stage, files, name, verb, detail, sha, worker, jobsf=''):
    ex = exchange()
    open(os.path.join(stage, 'commit.tsv'), 'w').write(''.join(f'{os.path.join(stage, x)}\t{ex}/{x}\n' for x in files))
    day = time.strftime('%Y-%m-%d %H:%M')
    note([[sha, name, 'sent', day, jobsf], [worker, name, 'sent', day, '']])
    print(f'mac.py {verb} {name} ({detail}): {sha[:12]}, worker {worker[:12]}; copy to {ex}, in this order: ' + ', '.join(files)
          + f' (list: {stage}/commit.tsv)')


def send(a, jobs=None):
    name = a[0]; ref = opt(a, '--ref'); jobs = jobs or opt(a, '--jobs')
    stage = opt(a, '--stage', os.path.join(top(), '.kit', f'mac-{name}'))
    if not (ref and jobs): raise SystemExit('mac.py send NAME --ref COMMIT --jobs FILE')
    check_name(name, 'send')
    sha = git('rev-parse', '--verify', ref + '^{commit}'); worker = git('rev-parse', '--verify', opt(a, '--worker', 'HEAD') + '^{commit}')
    body = [l.rstrip('\n').split('\t', 1) for l in open(jobs) if l.strip() and not l.startswith('#')]
    if not body or any(len(x) != 2 for x in body): raise SystemExit(f'mac.py send: {jobs}: every job line is ID<TAB>command')
    bad = macrun.bad_ids([i for i, _ in body])
    if bad: raise SystemExit(f'mac.py send: {len(bad)} job IDs are not safe file names or repeat (first {bad[0]!r}); nothing written')
    b, nhave = bundle(name, sha, worker, stage, '--full' in a)
    shutil.copyfile(jobs, os.path.join(stage, f'jobs-{name}.tsv'))
    open(os.path.join(stage, f'queue-{name}.tsv'), 'w').write(f'{name}\t{sha}\tjobs-{name}.tsv\n')
    finish(stage, [b, f'jobs-{name}.tsv', f'queue-{name}.tsv'], name, 'send', f'{len(body)} jobs, against {nhave} known commits',
           sha, worker, os.path.join(stage, f'jobs-{name}.tsv'))


def run(a):
    if '--' not in a: raise SystemExit('mac.py run NAME --ref COMMIT -- COMMAND...')
    cmd = a[a.index('--') + 1:]; a = a[:a.index('--')]
    stage = opt(a, '--stage', os.path.join(top(), '.kit', f'mac-{a[0]}'))
    os.makedirs(stage, exist_ok=True)
    jf = os.path.join(stage, 'one-job.tsv')
    import shlex
    open(jf, 'w').write(f'{macrun.make_id(a[0])}\t{shlex.join(cmd)}\n')
    send(a + ['--stage', stage], jobs=jf)


def release(a):
    name = a[0]; sha = opt(a, '--commit')
    stage = opt(a, '--stage', os.path.join(top(), '.kit', f'mac-release-{name}'))
    if not sha or not re.fullmatch(r'[0-9a-f]{40}', sha): raise SystemExit('mac.py release NAME --commit SHA (the full sha of a commit)')
    check_name(name, 'release')
    worker = git('rev-parse', '--verify', opt(a, '--worker', 'HEAD') + '^{commit}')
    span = ' '.join(f'{k} {opt(a, k)}' for k in ('--from', '--to') if opt(a, k))
    b, _ = bundle('release-' + name, sha, worker, stage, '--full' in a)
    files = [b]
    if opt(a, '--cache'):
        src = opt(a, '--cache')
        with tarfile.open(os.path.join(stage, f'cache-{name}.tgz'), 'w:gz') as t:
            for base, _, names in os.walk(src):
                for n in sorted(names):
                    p = os.path.join(base, n)
                    t.add(p, arcname='cache/' + os.path.relpath(p, src))
        files.append(f'cache-{name}.tgz')
    open(os.path.join(stage, f'queue-release-{name}.tsv'), 'w').write(f'{sha} release {span}'.rstrip() + '\n')
    finish(stage, files + [f'queue-release-{name}.tsv'], name, 'release', span or 'every step', sha, worker)


def safe_extract(tgz, into, top_name):
    with tarfile.open(tgz) as t:
        ms = t.getmembers()
        for m in ms:
            parts = m.name.split('/')
            if parts[0] != top_name or '..' in parts or m.name.startswith('/') or not (m.isfile() or m.isdir()):
                raise SystemExit(f'mac.py fetch: {tgz} holds {m.name!r}, outside {top_name}/ or not a plain file; nothing extracted')
        t.extractall(into, members=ms, **({'filter': 'data'} if hasattr(tarfile, 'data_filter') else {}))
    return os.path.join(into, top_name)


def fetch(a):
    name = a[0]; tgz = opt(a, '--tgz'); into = opt(a, '--into', os.path.join(top(), '.kit', 'mac-back'))
    if not tgz: raise SystemExit('mac.py fetch NAME --tgz PATH')
    mine = [r for r in record() if r[1] == name]
    if not mine: raise SystemExit(f'mac.py fetch: no batch {name!r} was sent from here (mac.py known)')
    os.makedirs(into, exist_ok=True)
    complete = False
    if os.path.basename(tgz).startswith('macrun-release-'):
        d = safe_extract(tgz, into, f'release-{name}')
        m = json.load(open(os.path.join(d, 'MANIFEST.json')))
        bad = [p for p, h in m.get('files', {}).items()
               if not os.path.exists(os.path.join(d, 'files', p)) or sha256(os.path.join(d, 'files', p)) != h]
        if bad: raise SystemExit(f'mac.py fetch: {len(bad)} files do not match the manifest (first {bad[0]}): do not use this release')
        complete = 'files' in m           # listed only once the commit was checked out: else the Mac may not have it
        steps = ', '.join(f'step {s["step"]} exit {s["exit"]} {s["seconds"]:.0f}s' for s in m['steps'])
        print(f'mac.py fetch {name}: release {m["result"]} at {m["commit"][:12]} ({steps}); {len(m.get("files", {}))} files changed, '
              f'each matching its sha256, {len(m.get("deleted", []))} deleted, in {d}/files (log: {d}/release.log)'
              + ('' if complete else '; NOT checked out, so its commits are not marked as the Mac\'s'))
    else:
        d = safe_extract(tgz, into, f'out-{name}')
        jobsf = next((r[4] for r in mine if len(r) > 4 and r[4]), '')
        ids = [l.split('\t', 1)[0] for l in open(jobsf) if l.strip() and not l.startswith('#')] if jobsf and os.path.exists(jobsf) else []
        if not ids: raise SystemExit(f'mac.py fetch {name}: unpacked in {d}, but its jobs file ({jobsf or "none recorded"}) is gone, so nothing says '
                                     'whether it is complete; its commits are not marked as the Mac\'s')
        outs = {i: open(os.path.join(d, i + '.out')).read() for i in ids if os.path.exists(os.path.join(d, i + '.out'))}
        ok = sum('\n--rc 0--' in v for v in outs.values())
        complete = len(outs) == len(ids)
        print(f'mac.py fetch {name}: {len(outs)} of {len(ids)} outputs ({ok} ok, {len(outs) - ok} failed) in {d}'
              + ('' if complete else '; NOT complete, so its commits are not marked as the Mac\'s'))
    if complete:
        have = {r[0] for r in mine if r[2] == 'have'}
        note([[s, name, 'have', time.strftime('%Y-%m-%d %H:%M'), ''] for s in sorted({r[0] for r in mine if r[2] == 'sent'} - have)])


def known(a):
    R = record(); have = sorted({r[0][:12] for r in R if r[2] == 'have'})
    print(f'{known_file()}: {len(have)} commits the Mac has; batches: ' + ', '.join(sorted({r[1] for r in R})))


if __name__ == '__main__':
    a = sys.argv[1:]
    d = kitconf.pop_project(a)
    if d:
        os.environ['KIT_PROJECT'] = os.path.abspath(d)
    cmds = {'send': send, 'run': run, 'fetch': fetch, 'known': known, 'release': release}
    if not a or a[0] not in cmds: print(__doc__); sys.exit(2)
    sys.exit(cmds[a[0]](a[1:]) or 0)
