#!/usr/bin/env python3
"""freshness.py: is every derived artifact built from the sources as they are now?

    python3 tools/freshness.py [--project DIR] [-v] [--only FAMILY[,FAMILY]] [--json] [--stamps FILE]

The output families are declared in kit.toml, one [[freshness.families]] table each, with a name and a kind:

  rebuild  run `command` with {dest} set to a temp folder and compare every file it writes with the same file under
           `outputs` (a content check: it can't be fooled by a stamp). A file that differs is STALE, or EDITED when
           its stamp shows it was changed by hand after it was built; a file not on disk is MISSING; a file under
           `outputs` that the rebuild does not make is ORPHAN (nothing builds it, so nothing keeps it current).
  stamps   every stamp whose key matches `match` (a glob, default "*"; check: and remote: keys are never included):
           the artifact unchanged since stamped (else EDITED) and its sources unchanged (else STALE). Files matching
           `files` (a glob) that have no stamp are UNSTAMPED.
  remote   each file in `files` (default: kit.toml [mirror] files) against its remote: stamp, the hash of the copy
           last sent off this machine (mirror.py). A copy older than the file, or never sent, is BEHIND.
  check    every check:<name> stamp (qa.py --stamp): the sources the check was last clean on are unchanged
           (else STALE: the check has not seen the text as it is now)
  ledger   the findings ledger (kit.toml [ledger] dir): verify.py has no status change pending, and ledger.md is
           not older than ledger.json

What the states mean, and which stop a release:
  FRESH      built from the sources as they are now
  STALE      a source changed since it was built: rebuild it                                           (fails)
  EDITED     changed by hand after it was built: fold the edit into the master, then rebuild          (fails)
  MISSING    expected and not on disk                                                                  (fails)
  ORPHAN     on disk where outputs live, and nothing builds it: retire it, or make a build write it   (fails)
  ERROR      the check itself could not run, or the stamps file is damaged                             (fails)
  BEHIND     a remote copy lags the local file: a release step not yet taken (reported; never fails)
  UNSTAMPED  no fingerprint to judge by (reported)

Exit 0 when nothing fails; 1 otherwise.
"""
import contextlib
import fnmatch
import glob
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import kitconf  # noqa: E402
import stamplib  # noqa: E402
sys.path.insert(0, os.path.join(HERE, 'ledger'))
from verify import MD_STALE  # noqa: E402

BAD = {'STALE', 'EDITED', 'MISSING', 'ORPHAN', 'ERROR'}


def sha(path):
    return stamplib.sha256(path)


def first_diff(a, b):
    la, lb = a.splitlines(), b.splitlines()
    for i, (x, y) in enumerate(zip(la, lb)):
        if x != y:
            return 'line %d: disk %r / now %r' % (i + 1, x[:60], y[:60])
    return 'length: disk %d lines / now %d lines' % (len(la), len(lb))


def read(p):
    with open(p, 'rb') as f:
        b = f.read()
    try:
        return b.decode('utf-8')
    except UnicodeDecodeError:
        return None


class Ctx(object):
    def __init__(self, kit, opts):
        self.kit = kit
        self.root = kit.root
        self.stamps_file = opts.get('--stamps') or stamplib.stamps_path(kit.root)
        self.stamps = stamplib.load(self.stamps_file)
        self.work = tempfile.mkdtemp(prefix='freshness-')
        self.verbose = opts.get('-v')


def files_under(d):
    out = []
    for base, _, names in os.walk(d):
        out += [os.path.relpath(os.path.join(base, n), d) for n in names]
    return sorted(out)


# ---------------------------------------------------------------- kinds
def kind_rebuild(ctx, fam):
    name, kit = fam['name'], ctx.kit
    live = kit.path(fam['outputs'])
    dest = os.path.join(ctx.work, name)
    os.makedirs(dest, exist_ok=True)
    r = subprocess.run(kit.expand(fam['command'], dest=dest), cwd=kit.root, env=kit.env(), capture_output=True, text=True)
    if r.returncode:
        return [(name, '(rebuild)', 'ERROR', ((r.stdout + r.stderr).strip().splitlines() or ['?'])[-1][:160])]
    rows, made = [], files_under(dest)
    for rel in made:
        p = os.path.join(live, rel)
        shown = os.path.relpath(p, kit.root)
        if not os.path.exists(p):
            rows.append((name, shown, 'MISSING', 'not built')); continue
        now, disk = os.path.join(dest, rel), p
        if sha(now) == sha(disk):
            rows.append((name, shown, 'FRESH', 'equal to a rebuild from the sources')); continue
        st = ctx.stamps.get(stamplib.rel(p, kit.root))
        if st and st.get('sha256') != sha(p):
            rows.append((name, shown, 'EDITED', 'changed by hand since it was built (%s): fold the edit into the source, then rebuild' % st.get('at', '?')))
            continue
        a, b = read(disk), read(now)
        rows.append((name, shown, 'STALE', 'differs from a rebuild: ' + (first_diff(a, b) if a is not None and b is not None else 'bytes differ')))
    for rel in files_under(live) if os.path.isdir(live) else []:
        if rel not in made:
            rows.append((name, os.path.relpath(os.path.join(live, rel), kit.root), 'ORPHAN',
                         'nothing builds it: retire it, or run the build with --clean'))
    return rows


def kind_stamps(ctx, fam):
    name, pat = fam['name'], fam.get('match', '*')
    rows, seen = [], set()
    for k, st in sorted(ctx.stamps.items()):
        if k.startswith(('check:', 'remote:')) or not fnmatch.fnmatchcase(k, pat):
            continue
        seen.add(k)
        state, detail = stamplib.check(k, st, ctx.root)
        rows.append((name, k, state, detail))
    for p in sorted(glob.glob(ctx.kit.path(fam['files']))) if fam.get('files') else []:     # none yet built is no error
        k = stamplib.rel(p, ctx.root)
        if k not in seen:
            rows.append((name, k, 'UNSTAMPED', 'on disk with no stamp: nothing records what it was built from'))
    return rows


def kind_remote(ctx, fam):
    name = fam['name']
    files = fam.get('files') or ctx.kit.get('mirror.files', [])
    rows = []
    for f in files:
        p = ctx.kit.path(f)
        k = stamplib.rel(p, ctx.root)
        st = ctx.stamps.get('remote:' + k)
        if not os.path.exists(p):
            rows.append((name, k, 'MISSING', 'not built, so nothing can be sent')); continue
        if not st:
            rows.append((name, k, 'BEHIND', 'never sent: the release step that sends it (mirror.py) is still to come')); continue
        ok = sha(p) == st.get('sha256')
        rows.append((name, k, 'FRESH' if ok else 'BEHIND', ('%s holds the file as built now' % st.get('dest', 'the remote')) if ok else
                     '%s was last given an older build (%s): send it with the release' % (st.get('dest', 'the remote'), st.get('at', '?'))))
    return rows


def kind_check(ctx, fam):
    name, rows = fam['name'], []
    for k, st in sorted(ctx.stamps.items()):
        if not k.startswith('check:'):
            continue
        state, detail = stamplib.check_sources(st, ctx.root)
        rows.append((name, k, state, ('was clean %s; changed since: %s (run qa.py --stamp)' % (st.get('at', '?'), detail))
                     if state == 'STALE' else 'clean on these sources (%s)' % st.get('at', '?')))
    if not rows:
        rows.append((name, 'check:*', 'UNSTAMPED', 'no record of a clean check: qa.py --stamp records one'))
    return rows


def kind_ledger(ctx, fam):
    name = fam['name']
    led = ctx.kit.path(fam.get('dir') or ctx.kit.get('ledger.dir', 'ledger'))
    js = os.path.join(led, 'ledger.json')
    if not os.path.exists(js):
        return [(name, os.path.relpath(js, ctx.root), 'MISSING', 'no ledger')]
    r = subprocess.run([sys.executable, os.path.join(HERE, 'ledger', 'verify.py')], cwd=ctx.root,
                       env=ctx.kit.env(), capture_output=True, text=True)
    out = r.stdout.splitlines()
    pend = [l for l in out if l.startswith('status ')]
    ran = r.returncode in (0, 1) and any(re.match(r'\d+ entries: ', l) for l in out)   # 1 is verify's finding, or a crash, which prints no count
    rows = [(name, 'ledger.json statuses', 'STALE' if pend else 'FRESH' if ran else 'ERROR',
             ('%d status change(s) pending: read them, then run verify.py --write' % len(pend)) if pend else ((r.stdout + r.stderr).strip().splitlines() or ['?'])[-1][:120])]
    if MD_STALE in out:
        rows.append((name, 'ledger.md', 'STALE', MD_STALE))
    elif ran:
        rows.append((name, 'ledger.md', 'FRESH', 'reads as ledger.json writes it'))
    return rows


KINDS = {'rebuild': kind_rebuild, 'stamps': kind_stamps, 'remote': kind_remote, 'check': kind_check, 'ledger': kind_ledger}
# the family keys each kind reads without a default (configcheck.py's K4 reads both from here)
NEEDS = {'rebuild': ('command', 'outputs')}


def run(kit, opts):
    try:
        ctx = Ctx(kit, opts)
    except ValueError as ex:
        return [('stamps', os.path.basename(opts.get('--stamps') or stamplib.stamps_path(kit.root)), 'ERROR',
                 'damaged, so nothing can be judged: restore it, or delete it and release again (%s)' % ex)]
    fams = kit.get('freshness.families', [])
    names = [f['name'] for f in fams]
    only = opts.get('--only')
    # a family --only names that doesn't exist is an ERROR, not a silent pass: a release step still asking for a
    # retired family fails instead of checking nothing
    rows = [(f, '(--only)', 'ERROR', 'no such family; families: ' + ', '.join(names))
            for f in (only.split(',') if only else []) if f not in names]
    try:
        for fam in fams:
            if only and fam['name'] not in only.split(','):
                continue
            t = time.time()
            try:
                with contextlib.redirect_stdout(io.StringIO()):
                    got = KINDS[fam['kind']](ctx, fam)
            except Exception as ex:
                got = [(fam['name'], '(check)', 'ERROR', repr(ex)[:200])]
            rows += got
            if ctx.verbose:
                print('  %-8s %.1fs' % (fam['name'], time.time() - t), file=sys.stderr)
    finally:
        shutil.rmtree(ctx.work, ignore_errors=True)
    return rows


def parse(argv):
    opts, i = {}, 1
    while i < len(argv):
        a = argv[i]
        if a in ('--only', '--stamps'):
            opts[a] = argv[i + 1]; i += 2
        else:
            opts[a] = True; i += 1
    return opts


def main(argv):
    if '-h' in argv or '--help' in argv:
        print(__doc__); return 0
    kit = kitconf.load(argv)
    opts = parse(argv)
    rows = run(kit, opts)
    if opts.get('--json'):
        print(json.dumps([dict(family=a, artifact=b, state=c, detail=d) for a, b, c, d in rows], indent=1))
    else:
        show = rows if opts.get('-v') else [r for r in rows if r[2] != 'FRESH']
        for fam, art, state, detail in show:
            print('  %-8s %-9s %-40s %s' % (fam, state, art[:40], detail))
        n = {}
        for r in rows:
            n[r[2]] = n.get(r[2], 0) + 1
        print('freshness: %d artifacts: %s' % (len(rows), ', '.join('%s %d' % kv for kv in sorted(n.items()))))
    return 1 if any(r[2] in BAD for r in rows) else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
