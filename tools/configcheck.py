#!/usr/bin/env python3
"""configcheck.py: kit.toml is whole. Every command it names can run, every list it reads parses.

    python3 tools/configcheck.py [--project DIR]

It flags:
  K1  a command (a release step, a qa or pipeline check, a freshness rebuild, a self-test plant) that names a script
      (.py or .sh) not on disk: the step would fail at release time, or worse, a check would never run
  K2  a gate lint with no tools/<lint>.py
  K3  a list in the lists folder that is not valid JSON
  K4  a freshness family with an unknown kind, or without the fields its kind needs
  K5  a release step, qa check or pipeline check with no name, or a name used twice
Exit 0 when clean, 1 otherwise. pipeline.py runs this as its `config` row.
"""
import glob
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kitconf  # noqa: E402

NEEDS = {'rebuild': ('command', 'outputs'), 'stamps': (), 'remote': (), 'check': (), 'ledger': ()}


def commands(kit):
    for i, s in enumerate(kit.get('release.steps', [])):
        for c in s.get('run', []):
            yield 'release step %d (%s)' % (i + 1, s.get('name', '?')), c
    for sec in ('qa.checks', 'pipeline.checks'):
        for c in kit.get(sec, []):
            yield '%s %s' % (sec, c.get('name', '?')), c.get('run', '')
    for f in kit.get('freshness.families', []):
        if f.get('command'):
            yield 'freshness family %s' % f.get('name', '?'), f['command']
    for p in kit.get('selftest.plants', []):
        for c in ([p['run']] if p.get('run') else []) + p.get('before', []):
            yield 'plant %s' % p.get('name', '?'), c


def main(argv):
    if '-h' in argv or '--help' in argv:
        print(__doc__); return 0
    kit = kitconf.load(argv)
    flags = []
    for where, c in commands(kit):
        try:
            args = kit.expand(c, dest='/tmp/x')
        except ValueError as ex:
            flags.append(('K1', '%s: `%s` does not parse: %s' % (where, c, ex))); continue
        for a in args:
            if a.endswith(('.py', '.sh')) and not os.path.exists(a if os.path.isabs(a) else os.path.join(kit.root, a)):
                flags.append(('K1', '%s: `%s` names %s, which is not on disk' % (where, c, a)))
    for lint in kit.get('gate.lints', []):
        if not os.path.exists(os.path.join(kitconf.TOOLS, lint + '.py')):
            flags.append(('K2', 'gate lint %s: no tools/%s.py' % (lint, lint)))
    for p in sorted(glob.glob(os.path.join(kit.path(kit.get('writing.lists', 'lists')), '*.json'))):
        try:
            with open(p, encoding='utf-8') as f:
                json.load(f)
        except ValueError as ex:
            flags.append(('K3', '%s: not valid JSON: %s' % (os.path.relpath(p, kit.root), ex)))
    for f in kit.get('freshness.families', []):
        k = f.get('kind')
        if k not in NEEDS:
            flags.append(('K4', 'freshness family %s: unknown kind %r (kinds: %s)' % (f.get('name', '?'), k, ', '.join(NEEDS))))
        else:
            for need in NEEDS[k]:
                if not f.get(need):
                    flags.append(('K4', 'freshness family %s: kind %s needs `%s`' % (f.get('name', '?'), k, need)))
    for sec in ('release.steps', 'qa.checks', 'pipeline.checks'):
        names = [x.get('name') for x in kit.get(sec, [])]
        for n in set(names):
            if not n or names.count(n) > 1:
                flags.append(('K5', '%s: %s' % (sec, 'a step with no name' if not n else '%r is used %d times' % (n, names.count(n)))))
    for code, msg in flags:
        print('kit.toml: [%s] %s' % (code, msg))
    if flags:
        print('configcheck: %d flag(s)' % len(flags))
        return 1
    print('configcheck: clean')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
