#!/usr/bin/env python3
"""gate.py: every writing check in one command, one table.

    python3 tools/gate.py [--project DIR] [-v] [--only NAME[,NAME]] [--skip NAME[,NAME]]

Runs each lint kit.toml lists in [gate] lints (default: all six) on the project's texts and prints a table.
Exit 0 when every lint is clean, 1 when any has a flag, 2 when a lint is missing or crashed.

The lints (each reads its own list in the lists folder, and lists/allow.json for deliberate exceptions):
  wordlint   words and phrases the project decided against                       (wording.json)
  termlint   terms glossed once and before use; retired names; the glossary       (terms.json)
  factlint   a corrected fact has not come back                                  (facts.json)
  stalelint  cross-references resolve; stated counts match                       (counts.json)
  textlint   leftover comments, tics, banned words, re-told passages              (textlint.json)
  synclint   the text agrees with the data files; pins resolve                   (sync.json)
They are report-only: none rewrites the text. To see one lint's flags in full, run it by itself, or gate.py -v.
"""
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import kitconf  # noqa: E402

ALL = ["wordlint", "termlint", "factlint", "stalelint", "textlint", "synclint"]


def main(argv):
    if "-h" in argv or "--help" in argv:
        print(__doc__); return 0
    kit = kitconf.load(argv)
    gates = kit.get("gate.lints", ALL)
    if "--only" in argv:
        gates = [g for g in gates if g in argv[argv.index("--only") + 1].split(",")]
    if "--skip" in argv:
        gates = [g for g in gates if g not in argv[argv.index("--skip") + 1].split(",")]
    rows, worst = [], 0
    for name in gates:
        tool = os.path.join(HERE, name + ".py")
        if not os.path.exists(tool):
            rows.append((name, None, "missing")); worst = 2; continue
        r = subprocess.run([sys.executable, tool], cwd=kit.root, env=kit.env(), capture_output=True, text=True)
        out = (r.stdout or "") + (r.stderr or "")
        m = re.search(r"%s: (\d+) flag\(s\)" % name, out)
        n = int(m.group(1)) if m else (0 if r.returncode == 0 else None)
        if r.returncode not in (0, 1) or n is None:
            rows.append((name, None, "crashed (exit %d)" % r.returncode)); worst = 2
            print(out)
        else:
            rows.append((name, n, "clean" if r.returncode == 0 else "FAIL")); worst = max(worst, r.returncode)
        if "-v" in argv and r.returncode:
            print("=" * 20, name)
            print(out.rstrip())
    print("gate: %s (%d texts, %d data files)" % (kit.name, len(kit.texts), len(kit.data_files)))
    print("")
    print("  %-10s %-7s %6s" % ("lint", "result", "flags"))
    print("  %-10s %-7s %6s" % ("-" * 10, "-" * 7, "-" * 6))
    for name, n, result in rows:
        print("  %-10s %-7s %6s" % (name, result if len(result) < 8 else "ERROR", "-" if n is None else n))
    print("")
    if worst == 0:
        print("gate: clean (%d lints)" % len(rows))
    else:
        bad = [name for name, n, result in rows if result != "clean"]
        print("gate: FAILED: %d flag(s) in %s. Run a lint by itself to see its flags, or gate.py -v."
              % (sum(n or 0 for _, n, _ in rows), ", ".join(bad)))
    return worst


if __name__ == "__main__":
    sys.exit(main(sys.argv))
