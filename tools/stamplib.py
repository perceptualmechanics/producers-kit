#!/usr/bin/env python3
"""stamplib.py: one stamps file for every derived artifact of a project (its fingerprints).

Each generator, right after it writes an artifact, calls

    stamplib.record(artifact_path, sources=[master_path, ...], by='export.py')

and the stamps file gets one entry per artifact:

    "out/export/book.md": {
        "sha256": <the artifact as written>,
        "sources": {"book.md": <sha256 of the source as read>, ...},
        "by": "export.py", "at": "2026-12-03T09:12:00-05:00"}

"at" is when the entry first said what it says: a rebuild that produces the same artifact from the same sources
leaves the entry, and the file, alone.

Keys are paths relative to the project folder, so the same file means the same thing on every machine (the cloud,
your Mac, a git worktree under any name). freshness.py reads the file and reports any artifact whose own hash no
longer matches (EDITED: changed after it was built) or whose sources have changed since (STALE).

Two other kinds of key share the file:
  check:<name>   a check was clean on these sources (no artifact hash): qa.py --stamp records one per check that names
                 `stamp` sources in kit.toml
  remote:<path>  a copy of <path> was sent somewhere off this machine (mirror.py): the sha256 of what was sent. When the
                 local file has moved on, the remote copy is BEHIND, which is a step not yet taken, never a failure

The stamps file is kit.toml's project.stamps (default stamps.json in the project folder), or $KIT_STAMPS.
A failure to stamp never fails a build: it prints a warning, and freshness.py then reports the artifact as unstamped.
"""
import datetime
import hashlib
import json
import os

import kitconf


def root():
    return kitconf.find_root()


def stamps_path(r=None):
    if os.environ.get('KIT_STAMPS'):
        return os.environ['KIT_STAMPS']
    kit = kitconf.Kit(r or root())
    return kit.path(kit.get('project.stamps', 'stamps.json'))


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def rel(path, r=None):
    """One key per file, however it was reached (symlinks resolved): its path relative to the project. A source outside
    the project (the kit's own theme, beside the tools) keys as ../..., never by absolute path, so the stamps file means
    the same on every machine and names no one's home folder."""
    p = os.path.realpath(path)
    base = os.path.realpath(r or root())
    try:
        return os.path.relpath(p, base)
    except ValueError:              # another drive (Windows): no relative path exists
        return p


def inside(key):
    return not os.path.isabs(key) and key != '..' and not key.startswith('..' + os.sep)


def path_of(key, r=None):
    """rel()'s inverse."""
    return key if os.path.isabs(key) else os.path.join(r or root(), key)


def load(path=None):
    """The stamps, {} before anything is stamped. A file that is there and can't be read raises ValueError: read as
    empty it would pass every output as merely unstamped, and the next stamp would overwrite the rest."""
    path = path or stamps_path()
    if not os.path.exists(path):
        return {}
    with open(path, encoding='utf-8') as f:
        data = json.load(f)
    if not isinstance(data, dict):
        raise ValueError('not a table of stamps')
    return data


def _now():
    return datetime.datetime.now().astimezone().isoformat(timespec='seconds')


def _put(data, key, entry, path):
    """Stamp `key` with `entry`, timed now. An entry that vouches for exactly what the stamp already says keeps its
    first time and the file is not rewritten: "at" means since when it has held, and a rebuild that changed nothing
    leaves a committed stamps file as it was."""
    old = dict(data.get(key) or {})
    old.pop('at', None)
    if old == entry:
        return
    data[key] = dict(entry, at=_now())
    _write(data, path)


def _write(data, path):
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=1, sort_keys=True)
        f.write('\n')
    os.replace(tmp, path)


def record(artifact, sources=(), by='', path=None):
    """Stamp one artifact with the hashes of the sources it was built from. Never raises."""
    try:
        r = root()
        key = rel(artifact, r)
        if path is None and not inside(key):
            # an artifact outside the project (a rebuild into a temp folder) is not this project's output: no key,
            # or freshness would read it as MISSING once the temp folder is gone
            return
        path = path or stamps_path(r)
        _put(load(path), key, {
            'sha256': sha256(artifact),
            'sources': {rel(s, r): sha256(s) for s in sources if s and os.path.exists(s)},
            'by': by,
        }, path)
    except Exception as ex:  # a stamp is never worth a failed build
        print('stamp: could not record %s: %r' % (artifact, ex))


def forget(artifact, path=None):
    """Drop an artifact's stamp (a build removed the file). Never raises."""
    try:
        path = path or stamps_path()
        data = load(path)
        if data.pop(rel(artifact), None) is not None:
            _write(data, path)
    except Exception as ex:
        print('stamp: could not forget %s: %r' % (artifact, ex))


def record_check(name, sources=(), path=None):
    """Record that a check was clean on these sources: key "check:<name>". Never raises."""
    try:
        r = root()
        path = path or stamps_path(r)
        _put(load(path), 'check:' + name,
             {'sources': {rel(s, r): sha256(s) for s in sources if s and os.path.exists(s)}, 'by': name}, path)
    except Exception as ex:
        print('stamp: could not record check %s: %r' % (name, ex))


def record_remote(artifact, dest, by='', path=None):
    """Record that `artifact` as it is now was sent to `dest` (off this machine): key "remote:<artifact key>"."""
    try:
        r = root()
        path = path or stamps_path(r)
        _put(load(path), 'remote:' + rel(artifact, r), {'sha256': sha256(artifact), 'dest': dest, 'by': by}, path)
    except Exception as ex:
        print('stamp: could not record remote %s: %r' % (artifact, ex))


def check(key, entry, r=None):
    """(state, detail) for one artifact stamp: FRESH, EDITED (the artifact changed after it was stamped), STALE (a
    source changed since), MISSING (the artifact is gone)."""
    r = r or root()
    p = path_of(key, r)
    if not os.path.exists(p):
        return 'MISSING', 'the artifact is not on disk'
    if sha256(p) != entry.get('sha256'):
        return 'EDITED', 'changed since it was built (by %s, %s)' % (entry.get('by', '?'), entry.get('at', '?'))
    state, detail = check_sources(entry, r)
    if state == 'STALE':
        return state, 'built %s from an older %s' % (entry.get('at', '?'), detail)
    return 'FRESH', 'built %s by %s' % (entry.get('at', '?'), entry.get('by', '?'))


def check_sources(entry, r=None):
    """('FRESH' | 'STALE', the changed sources) for a stamp's sources."""
    r = r or root()
    changed = []
    for s, h in sorted(entry.get('sources', {}).items()):
        sp = path_of(s, r)
        if not os.path.exists(sp):
            changed.append(s + ' (gone)')
        elif sha256(sp) != h:
            changed.append(s)
    return ('STALE', ', '.join(changed)) if changed else ('FRESH', '')
