#!/usr/bin/env python3
"""selftest.py: every check catches an error planted in a temp copy, and passes a clean one.

    python3 tools/selftest/selftest.py [--project DIR] [-v] [--only PLANT[,PLANT]] [--list] [-j N]

A check that has never been seen to fail proves nothing. Each plant in kit.toml ([[selftest.plants]]) copies the
project into a temp folder, runs the check on the clean copy (it must pass: CLEAN), then plants one known mistake and
runs it again (it must fail and say what it should: CAUGHT). Nothing live is written: every copy is removed after.

A plant has:
  name      a slug
  check     the check it proves: a gate lint (wordlint ...), a qa or pipeline check's name, or any label
  run       the command (default for a gate lint: {py} {tools}/<check>.py)
  before    commands run in the copy first (build the outputs a freshness plant then spoils)
  file      the file to plant in, relative to the project
  old, new  replace `old` (it must occur exactly once: if the text moved on, the plant says so) with `new`;
            or append = text to add at the end; or write = the whole new content; or delete = true
  expect    a pattern the check's output must hold after the plant, and must not hold before it
  report_only  true for a check that reports without failing (one that always exits 0): exit codes are not judged

A new check comes with its proof: every gate lint and every qa check must be named by at least one plant's `check`,
or be listed in [selftest] exempt with a reason ({name = "reason"}). One that isn't fails this run (NO PROOF).

Exit 0 when every plant is caught and every clean case passes; 1 otherwise. qa.py runs this as a row.
"""
import concurrent.futures
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.dirname(HERE)
sys.path.insert(0, TOOLS)
import kitconf  # noqa: E402

IGNORE = shutil.ignore_patterns('.git', '__pycache__', '*.pyc')


class Fail(Exception):
    pass


def copy_project(kit, tmp):
    """The project copied into tmp at the same place relative to the kit's tools, with tools linked in beside it, so a
    stamp whose source sits outside the project (../../tools/publish/theme.css) still names the same file."""
    kit_root = os.path.dirname(TOOLS)
    rel = os.path.relpath(kit.root, kit_root)
    if rel == '.' or rel.startswith('..'):
        rel = os.path.basename(kit.root) or 'project'
    dest = os.path.join(tmp, rel)
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    shutil.copytree(kit.root, dest, ignore=IGNORE, symlinks=True)
    if not os.path.exists(os.path.join(tmp, 'tools')):
        os.symlink(TOOLS, os.path.join(tmp, 'tools'))
    return kitconf.Kit(dest)


def sh(kit, cmd):
    env = kit.env()
    env.pop('KIT_STAMPS', None)          # every tool writes the copy's own stamps file, never the live one
    r = subprocess.run(kit.expand(cmd), cwd=kit.root, env=env, capture_output=True, text=True, timeout=900)
    return r.returncode, (r.stdout or '') + (r.stderr or '')


def plant(kit, p):
    f = kit.path(p['file'])
    if p.get('delete'):
        if not os.path.exists(f):
            raise Fail('plant: %s is not there to delete' % p['file'])
        os.remove(f); return
    if 'write' in p:
        os.makedirs(os.path.dirname(f), exist_ok=True)
        open(f, 'w', encoding='utf-8').write(p['write']); return
    text = open(f, encoding='utf-8').read()
    if 'append' in p:
        text += p['append']
    else:
        n = text.count(p['old'])
        if n != 1:
            raise Fail('plant: `old` occurs %d times in %s (the text moved on: re-key the plant)' % (n, p['file']))
        text = text.replace(p['old'], p['new'], 1)
    open(f, 'w', encoding='utf-8').write(text)


def default_run(kit, p):
    if p.get('run'):
        return p['run']
    for c in kit.get('qa.checks', []) + kit.get('pipeline.checks', []):
        if c['name'] == p['check']:
            return c['run']
    return '{py} {tools}/%s.py' % p['check']


def run_plant(kit, p):
    t = time.time()
    tmp = tempfile.mkdtemp(prefix='selftest-')
    try:
        k = copy_project(kit, tmp)
        for c in p.get('before', []):
            rc, out = sh(k, c)
            if rc:
                raise Fail('before `%s` exited %d: %s' % (c, rc, out.strip()[-200:]))
        cmd = default_run(k, p)
        expect = re.compile(p['expect'])
        rc0, out0 = sh(k, cmd)
        if not p.get('report_only') and rc0 != 0:
            raise Fail('not CLEAN: the check fails on the clean copy (exit %d): %s' % (rc0, out0.strip().splitlines()[-1][:150] if out0.strip() else ''))
        if expect.search(out0):
            raise Fail('not CLEAN: the clean copy already says /%s/' % p['expect'])
        plant(k, p)
        rc1, out1 = sh(k, cmd)
        if not expect.search(out1) or (not p.get('report_only') and rc1 == 0):
            raise Fail('MISSED: after the plant the check exited %d and %s /%s/' % (rc1, 'said' if expect.search(out1) else 'never said', p['expect']))
        hit = expect.search(out1)
        line = out1[out1.rfind('\n', 0, hit.start()) + 1:out1.find('\n', hit.end()) if out1.find('\n', hit.end()) != -1 else None]
        return (p['name'], 'ok', '%.0fs' % (time.time() - t), 'CLEAN, then CAUGHT: ' + line.strip()[:110])
    except Fail as ex:
        return (p['name'], 'FAIL', '%.0fs' % (time.time() - t), str(ex))
    except Exception as ex:
        return (p['name'], 'ERROR', '%.0fs' % (time.time() - t), repr(ex)[:200])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def no_proof(kit, plants):
    """The checks with no plant: every gate lint and every qa check, less those [selftest] exempt names."""
    proved = {p['check'] for p in plants}
    exempt = kit.get('selftest.exempt', {}) or {}
    want = list(kit.get('gate.lints', [])) + [c['name'] for c in kit.get('qa.checks', [])]
    return [c for c in dict.fromkeys(want) if c not in proved and c not in exempt]


def main(argv):
    if '-h' in argv or '--help' in argv:
        print(__doc__); return 0
    kit = kitconf.load(argv)
    plants = kit.get('selftest.plants', [])
    if '--list' in argv:
        for p in plants:
            print('%-24s %s' % (p['name'], p['check']))
        return 0
    only = set(argv[argv.index('--only') + 1].split(',')) if '--only' in argv else None
    todo = [p for p in plants if not only or p['name'] in only]
    jobs = int(argv[argv.index('-j') + 1]) if '-j' in argv else (os.cpu_count() or 1)
    with concurrent.futures.ThreadPoolExecutor(max(1, jobs)) as pool:     # threads only wait: each check is a process
        rows = list(pool.map(lambda p: run_plant(kit, p), todo))
    if not only:
        for c in no_proof(kit, plants):
            rows.append((c, 'FAIL', '', 'NO PROOF: no plant names this check; add one to kit.toml [[selftest.plants]] '
                                        '(or list it in [selftest] exempt with the reason)'))
    for r in rows:
        print('  %-24s %-5s %5s  %s' % (r[0], r[1], r[2], r[3] if '-v' in argv else r[3][:150]))
    bad = sum(r[1] != 'ok' for r in rows)
    print('selftest: %d cases, %d failed' % (len(rows), bad))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
