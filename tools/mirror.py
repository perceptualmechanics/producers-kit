#!/usr/bin/env python3
"""mirror.py: send the finished outputs off this machine, and record what was sent.

    python3 tools/mirror.py [--project DIR] [--check]

Copies each file in kit.toml [mirror] files into [mirror] dest (a synced folder: a shared drive, a cloud folder, a
web host's upload folder), under the same name (so no two may share one), and records a remote: stamp of each, so freshness.py's remote family
can say FRESH (the copy there is the file as built now) or BEHIND (the file moved on since it was sent).
--check only compares and prints; it copies nothing. Run it last: nothing leaves the machine before pipeline.py is clean.
"""
import os
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kitconf  # noqa: E402
import stamplib  # noqa: E402


def main(argv):
    if '-h' in argv or '--help' in argv:
        print(__doc__); return 0
    kit = kitconf.load(argv)
    dest = kit.path(kit.get('mirror.dest', 'mirror'))
    files = kit.get('mirror.files', [])
    late = 0
    names = [os.path.basename(f) for f in files]
    twice = sorted({n for n in names if names.count(n) > 1})
    if twice:                        # every file lands in one folder: the second would replace the first
        print('mirror: kit.toml [mirror] files has more than one %s; nothing was sent' % ', '.join(twice)); return 1
    for f in files:
        src = kit.path(f)
        if not os.path.exists(src):
            print('mirror: %s is not built' % f); return 1
        there = os.path.join(dest, os.path.basename(src))
        same = os.path.exists(there) and stamplib.sha256(there) == stamplib.sha256(src)
        if '--check' in argv:
            late += not same
            print('  %-8s %s' % ('current' if same else 'BEHIND', f))
            continue
        os.makedirs(dest, exist_ok=True)
        if not same:
            shutil.copyfile(src, there + '.part')
            os.replace(there + '.part', there)
        stamplib.record_remote(src, kit.get('mirror.dest', 'mirror'), by='mirror.py')
    print("mirror: %d files %s %s" % (len(files), "checked against" if "--check" in argv else "sent to", kit.get("mirror.dest", "mirror")))
    return 1 if late else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
