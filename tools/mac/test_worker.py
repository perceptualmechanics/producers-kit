#!/usr/bin/env python3
"""test_worker.py: the Mac worker, end to end, in a temp folder (it runs on Linux too; launchd is the only part it skips).

    python3 tools/mac/test_worker.py [-v]

It builds a throwaway repository holding these tools and a two-step project, sets up a worker (its own repo, exchange,
base and cache folders, worker.json) exactly as install.sh would, and then, through the real scripts:
  1. mac.py release on a commit whose steps pass: macloop.sh --once fetches the bundle and runs it; mac.py fetch
     unpacks the result and checks every file against the manifest's sha256. It must come back clean, with the files the
     release made listed in the manifest, the one git ignores included.
  2. the same on a commit whose second step fails: it must come back FAILED, stopped at step 2.
  3. mac.py run: one command at one commit, through the queue (macqueue.py, macrun.py); its output must come back.
  4. a queue line mac.py would never write (a name that isn't one file name, a jobs file outside the exchange folder):
     the queue must refuse it and make no worktree.
  5. the record of what was sent: two repositories whose git folders sit side by side must each keep their own.
  6. a release whose queue file arrives before its bundle: it must wait, and come back clean once the bundle is there.
  7. two passes of the queue at once (the agent and a hand run): the job must run once.
  8. mac.py must refuse a batch named release-... (the release worker would take it), and a fetch whose jobs file is
     gone (it can't say the batch is complete).
Exit 0 when every one comes back as sent; 1 otherwise. Nothing outside the temp folder is touched.
"""
import glob, json, os, shutil, subprocess, sys, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.dirname(HERE)
ENV = dict(os.environ, GIT_AUTHOR_NAME='kit test', GIT_AUTHOR_EMAIL='test@example.invalid', GIT_COMMITTER_NAME='kit test',
           GIT_COMMITTER_EMAIL='test@example.invalid', PYTHONDONTWRITEBYTECODE='1')
ENV.pop('KIT_PROJECT', None)
ENV.pop('KIT_STAMPS', None)
V = '-v' in sys.argv


def sh(cmd, cwd, check=True):
    r = subprocess.run(cmd, cwd=cwd, env=ENV, capture_output=True, text=True)
    if V:
        print('$ ' + ' '.join(cmd) + '\n' + (r.stdout + r.stderr).strip())
    if check and r.returncode:
        raise SystemExit('test_worker: `%s` exited %d: %s' % (' '.join(cmd), r.returncode, (r.stdout + r.stderr).strip()[-400:]))
    return (r.stdout + r.stderr).strip()


KIT = '''[project]
name = "Worker Test"
master = "master.md"

[[release.steps]]
name = "make"
run = ["{py} -c \\"[open(f, 'w').write('made on the worker') for f in ('made.txt', 'ignored.txt')]\\""]

[[release.steps]]
name = "finish"
run = ["{py} -c \\"import sys; sys.exit(%d)\\""]
'''


def deliver(stage, ex):
    for line in open(os.path.join(stage, 'commit.tsv')):
        src, _ = line.rstrip('\n').split('\t')
        shutil.copyfile(src, os.path.join(ex, os.path.basename(src)))


def main():
    tmp = tempfile.mkdtemp(prefix='kit-worker-')
    try:
        repo = os.path.join(tmp, 'project-repo')
        os.makedirs(os.path.join(repo, 'proj'))
        shutil.copytree(TOOLS, os.path.join(repo, 'tools'), ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
        open(os.path.join(repo, 'proj', 'master.md'), 'w').write('# Test\n')
        open(os.path.join(repo, '.gitignore'), 'w').write('ignored.txt\n')
        open(os.path.join(repo, 'proj', 'kit.toml'), 'w').write(KIT % 0)
        sh(['git', 'init', '-q', '-b', 'main'], repo)
        sh(['git', 'add', '-A'], repo)
        sh(['git', 'commit', '-q', '-m', 'passing release'], repo)
        good = sh(['git', 'rev-parse', 'HEAD'], repo)
        open(os.path.join(repo, 'proj', 'kit.toml'), 'w').write(KIT % 1)
        sh(['git', 'commit', '-q', '-am', 'failing release'], repo)
        bad = sh(['git', 'rev-parse', 'HEAD'], repo)
        # the worker, as install.sh sets it up: the settings from kitconf.py mac, with this machine's folders in the temp one
        w = os.path.join(tmp, 'mac')
        c = json.loads(sh([sys.executable, os.path.join(repo, 'tools', 'kitconf.py'), 'mac', '--project', os.path.join(repo, 'proj')], tmp))
        if (c['project'], c['tools']) != ('proj', 'tools'):
            raise SystemExit('test_worker: kitconf.py mac placed the project at %r and the tools at %r, not proj and tools' % (c['project'], c['tools']))
        c.update({'label': 'com.producerskit.worker.test', 'exchange': os.path.join(w, 'exchange'), 'repo': os.path.join(w, 'repo'),
                  'base': os.path.join(w, 'worker'), 'cache': os.path.join(w, 'cache'), 'venv': os.path.join(w, 'no-venv'),
                  'jobs': 2, 'poll': 1, 'idle': 1})
        for d in ('exchange', 'base', 'cache'):
            os.makedirs(c[d])
        sh(['git', 'init', '-q', c['repo']], tmp)
        for x in ('macloop.sh', 'macqueue.py', 'macrun.py', 'macrelease.py'):
            shutil.copyfile(os.path.join(HERE, x), os.path.join(c['base'], x))
        json.dump(c, open(os.path.join(c['base'], 'worker.json'), 'w'), indent=1)
        mac = [sys.executable, os.path.join(repo, 'tools', 'mac', 'mac.py')]
        loop = ['bash', os.path.join(c['base'], 'macloop.sh'), '--once']
        results = []
        for name, sha, want in (('good', good, 'clean'), ('bad', bad, 'FAILED')):
            stage = os.path.join(tmp, 'stage-' + name)
            sh(mac + ['release', name, '--commit', sha, '--stage', stage], repo)
            deliver(stage, c['exchange'])
            sh(loop, tmp)
            tgz = os.path.join(c['exchange'], 'macrun-release-%s.tgz' % name)
            if not os.path.exists(tgz):
                results.append('release %s: nothing came back' % name); continue
            out = sh(mac + ['fetch', name, '--tgz', tgz, '--into', os.path.join(tmp, 'back')], repo)
            m = json.load(open(os.path.join(tmp, 'back', 'release-' + name, 'MANIFEST.json')))
            ok = m['result'] == want and (want == 'FAILED' and m['steps'][-1] == {'step': 2, 'exit': 1, 'seconds': m['steps'][-1]['seconds']}
                                          or want == 'clean' and {'proj/made.txt', 'proj/ignored.txt'} <= set(m['files']))
            results.append('release %s: %s, %s' % (name, m['result'], 'as sent' if ok else 'NOT as expected: ' + out))
        stage = os.path.join(tmp, 'stage-run')
        sh(mac + ['run', 'hello', '--ref', good, '--stage', stage, '--', 'python3', '-c', 'print("ran at the commit")'], repo)
        deliver(stage, c['exchange'])
        sh(loop, tmp)
        tgz = os.path.join(c['exchange'], 'macrun-hello.tgz')
        if os.path.exists(tgz):
            sh(mac + ['fetch', 'hello', '--tgz', tgz, '--into', os.path.join(tmp, 'back')], repo)
            outs = glob.glob(os.path.join(tmp, 'back', 'out-hello', '*.out'))
            txt = open(outs[0]).read() if outs else ''
            os.remove(os.path.join(stage, 'jobs-hello.tsv'))
            out = sh(mac + ['fetch', 'hello', '--tgz', tgz, '--into', os.path.join(tmp, 'back')], repo, check=False)
            results.append('fetch with no jobs file: %s' % ('refused, as sent' if 'jobs file' in out else 'NOT refused: ' + out))
            results.append('run hello: %s' % ('as sent' if 'ran at the commit' in txt and '--rc 0--' in txt else 'NOT as expected: ' + txt[-200:]))
        else:
            results.append('run hello: nothing came back')
        stage, ran = os.path.join(tmp, 'stage-once'), os.path.join(tmp, 'ran.txt')
        sh(mac + ['run', 'once', '--ref', good, '--stage', stage, '--', 'bash', '-c', 'echo x >> %s; sleep 2' % ran], repo)
        deliver(stage, c['exchange'])
        queue = [sys.executable, os.path.join(c['base'], 'macqueue.py')]
        first = subprocess.Popen(queue, stdout=subprocess.DEVNULL)
        while not os.path.exists(ran) and first.poll() is None:
            time.sleep(.05)
        sh(queue, tmp, check=False)
        first.wait()
        n = len(open(ran).readlines()) if os.path.exists(ran) else 0
        results.append('two passes at once: %s' % ('one run, as sent' if n == 1 else 'the job ran %d times' % n))
        open(os.path.join(repo, 'proj', 'kit.toml'), 'w').write(KIT % 0)
        sh(['git', 'commit', '-q', '-am', 'a later release'], repo)
        stage = os.path.join(tmp, 'stage-early')
        sh(mac + ['release', 'early', '--commit', sh(['git', 'rev-parse', 'HEAD'], repo), '--stage', stage], repo)
        deliver(stage, c['exchange'])
        os.remove(os.path.join(c['exchange'], 'bundle-release-early.bundle'))
        first = sh(loop, tmp)
        deliver(stage, c['exchange'])
        then = sh(loop, tmp)
        results.append('release before its bundle: %s' % ('waited, then clean, as sent' if 'early: waiting' in first and 'early: clean' in then
                                                          else 'NOT as expected: ' + first[-200:] + ' / ' + then[-200:]))
        out = sh(mac + ['run', 'release-x', '--ref', good, '--stage', os.path.join(tmp, 'stage-x'), '--', 'true'], repo, check=False)
        results.append('batch named release-x: %s' % ('refused, as sent' if 'pick another name' in out else 'NOT refused: ' + out))
        # a queue line mac.py would never write: a name with a slash, and a jobs file outside the exchange folder
        open(os.path.join(c['exchange'], 'queue-escape.tsv'), 'w').write('a/b\t%s\t../jobs.txt\n' % good)
        out = sh(loop, tmp)
        made = os.path.exists(os.path.join(c['base'], 'wt-a'))
        results.append('unsafe queue line: %s' % ('refused, as sent' if 'REFUSED' in out and not made else 'NOT refused: ' + out[-200:]))
        kept = []
        os.makedirs(os.path.join(tmp, 'gits'))
        for x in ('one', 'two'):
            os.makedirs(os.path.join(tmp, x))
            sh(['git', 'init', '-q', '--separate-git-dir', os.path.join(tmp, 'gits', x), os.path.join(tmp, x)], tmp)
            kept.append(sh(mac + ['known'], os.path.join(tmp, x)).split(':')[0])
        results.append('two repositories: %s' % ('a record each, as sent' if kept[0] != kept[1] else 'ONE record: ' + kept[0]))
        for r in results:
            print('  ' + r)
        bad_n = sum('as sent' not in r for r in results)
        print('test_worker: %d round trips, %s' % (len(results), 'all as sent' if not bad_n else '%d FAILED' % bad_n))
        return 1 if bad_n else 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == '__main__':
    sys.exit(main())
