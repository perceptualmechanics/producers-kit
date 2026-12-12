#!/usr/bin/env python3
"""kitconf.py: the one reader of kit.toml. Every tool finds its project, paths, lists and commands here.

    python3 tools/kitconf.py get KEY [--project DIR]     print one value (dotted key: release.steps, mac.exchange)
    python3 tools/kitconf.py mac --json [--project DIR]  the Mac worker's settings with defaults filled in (install.sh)

Finding the project: `--project DIR` on any tool's command line, else $KIT_PROJECT, else the nearest folder at or
above the working directory that holds kit.toml. Tools pass KIT_PROJECT to every command they run, so a child
tool reads the same project.

Commands in kit.toml are strings with placeholders, expanded here and nowhere else:
  {py}     the Python running the tool          {tools}  this tools folder
  {root}   the project folder                   {master} the master file
  {out}    the project's output folder          plus any a tool adds (freshness adds {dest})
A command runs from the project folder.
"""
import fnmatch
import glob
import json
import os
import shlex
import sys

try:
    import tomllib
except ImportError:                      # Python before 3.11 (macOS's own python3 is 3.9): tomli reads the same files
    try:
        import tomli as tomllib
    except ImportError:
        sys.exit('kit: reading kit.toml needs Python 3.11+, or `pip install tomli` (requirements.txt)')

TOOLS = os.path.dirname(os.path.abspath(__file__))

# Neutral defaults for the Mac worker. Every one can be set in kit.toml [mac].
MAC_DEFAULTS = {
    'label': 'com.producerskit.worker',          # the launchd label
    'exchange': '~/ProducersKit/exchange',       # the folder the cloud side writes into and reads back from
    'repo': '~/ProducersKit/repo',               # the worker's own clone; commits arrive as bundles in the exchange
    'base': '~/ProducersKit/worker',             # worktrees, logs, the lock, the worker's copies of its scripts
    'cache': '~/ProducersKit/cache',             # kept across releases, linked into each worktree at cache_link
    'cache_link': '.cache',                      # where the cache appears inside the project folder of a worktree
    'venv': '~/ProducersKit/venv',               # the Python the worker runs (install.sh makes it)
    'origin': '',                                # optional git remote to fetch from when a commit is not in a bundle
    'jobs': 3,                                   # at most this many jobs at once (mac-jobs.txt in the exchange overrides)
    'poll': 60,                                  # seconds between passes while work is queued
    'idle': 300,                                 # seconds between passes when the queue is empty
}


def pop_project(argv):
    """Take `--project DIR` out of argv (in place) and return DIR, or None."""
    if argv is not None and '--project' in argv:
        i = argv.index('--project')
        d = argv[i + 1] if i + 1 < len(argv) else None
        del argv[i:i + 2]
        return d
    return None


def find_root(argv=None):
    d = pop_project(argv) or os.environ.get('KIT_PROJECT') or os.getcwd()
    d = os.path.abspath(os.path.expanduser(d))
    start = d
    while True:
        if os.path.exists(os.path.join(d, 'kit.toml')):
            return d
        if d == os.path.dirname(d):
            sys.exit('kit: no kit.toml at or above %s (give --project DIR)' % start)
        d = os.path.dirname(d)


class Kit(object):
    def __init__(self, root):
        self.root = root
        with open(os.path.join(root, 'kit.toml'), 'rb') as f:
            self.data = tomllib.load(f)

    # ---- values
    def get(self, key, default=None):
        x = self.data
        for k in key.split('.'):
            if not isinstance(x, dict) or k not in x:
                return default
            x = x[k]
        return x

    def path(self, p):
        p = os.path.expanduser(p)
        return p if os.path.isabs(p) else os.path.normpath(os.path.join(self.root, p))

    @property
    def name(self):
        return self.get('project.name', os.path.basename(self.root))

    @property
    def master(self):
        return self.path(self.get('project.master', 'master.md'))

    @property
    def out(self):
        return self.path(self.get('project.out', 'out'))

    def globbed(self, patterns):
        """The files kit.toml names as something to read, in order. A pattern that matches none is an error: a check
        given nothing to read would come back clean."""
        out = []
        for p in patterns or []:
            hits = sorted(glob.glob(self.path(p))) if any(c in p for c in '*?[') else [self.path(p)]
            if not hits:
                sys.exit('kit: %s in kit.toml matches no file' % p)
            out += [h for h in hits if h not in out]
        return out

    @property
    def texts(self):
        """The Markdown files the writing checks read (default: the master)."""
        return self.globbed(self.get('writing.texts', [self.get('project.master', 'master.md')]))

    @property
    def data_files(self):
        """JSON files whose string values the writing checks also read (writing.data)."""
        return self.globbed(self.get('writing.data', []))

    def list(self, name, default=None):
        """A per-project list: lists/<name>.json (writing.lists names the folder)."""
        p = os.path.join(self.path(self.get('writing.lists', 'lists')), name + '.json')
        if not os.path.exists(p):
            return default
        with open(p, encoding='utf-8') as f:
            return json.load(f)

    def allow(self, lint):
        """The allow lines for one check: lists/allow.json, {"<check>": [{"rule", "text", "why"}]}."""
        return (self.list('allow', {}) or {}).get(lint, [])

    # ---- commands
    def expand(self, cmd, **extra):
        """A command string from kit.toml as an argv list, placeholders filled (each value quoted, so paths may hold spaces)."""
        vals = {'py': sys.executable, 'tools': TOOLS, 'root': self.root, 'master': self.master, 'out': self.out}
        vals.update(extra)
        for k, v in vals.items():
            cmd = cmd.replace('{%s}' % k, shlex.quote(str(v)))
        return shlex.split(cmd)

    def env(self, **more):
        e = dict(os.environ, KIT_PROJECT=self.root, PYTHONDONTWRITEBYTECODE='1')
        e.update(more)
        return e

    def mac(self):
        # project and tools: where this project and the kit's tools sit inside the repository (the folder that holds
        # tools/), as this checkout lays them out. kit.toml [mac] may still name them.
        repo = os.path.dirname(TOOLS)
        m = dict(MAC_DEFAULTS, project=os.path.relpath(self.root, repo), tools=os.path.relpath(TOOLS, repo))
        m.update(self.get('mac', {}) or {})
        if m['project'].startswith('..'):
            sys.exit('kit: the project %s is outside the repository %s, which is all the worker gets' % (self.root, repo))
        for k in ('exchange', 'repo', 'base', 'cache', 'venv'):
            m[k] = os.path.expanduser(m[k])
        return m


def load(argv=None):
    """The project's Kit. Sets $KIT_PROJECT, so every helper (stamplib) and every child process reads the same project."""
    kit = Kit(find_root(argv))
    os.environ['KIT_PROJECT'] = kit.root
    return kit


def matches(key, pattern):
    return fnmatch.fnmatchcase(key, pattern)


def main(argv):
    if len(argv) < 2 or argv[1] in ('-h', '--help'):
        print(__doc__)
        return 0
    kit = load(argv)
    if argv[1] == 'get' and len(argv) > 2:
        v = kit.get(argv[2])
        print(json.dumps(v) if not isinstance(v, str) else v)
        return 0 if v is not None else 1
    if argv[1] == 'mac':
        print(json.dumps(kit.mac(), indent=1))
        return 0
    print(__doc__)
    return 2


if __name__ == '__main__':
    sys.exit(main(sys.argv))
