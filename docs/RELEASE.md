# Release, checks and freshness

**In one line:** `release.py` runs the steps in `kit.toml` in order and stops at the first failure; `qa.py` is the
whole check; `freshness.py` says whether every output is current; `selftest.py` proves every check can fail.

## The release

`[[release.steps]]` in `kit.toml` is the only list of steps. Each step has a `name`, a `what`, a `run` list of
commands and, optionally, a `hand` note (something a person does, printed and never done). The usual order:

1. **export**: build the text outputs, then `freshness.py --only export`.
2. **publish** (optional): the PDF and the site, then `freshness.py --only pdf,site`.
3. **check**: `qa.py --stamp`, once, on everything the steps above made.
4. **pipeline**: `pipeline.py`, everything between the master and the outside world. Nothing leaves the machine
   before this step is clean.
5. **mirror**: send the outputs off the machine (`mirror.py`), then `freshness.py --only mirror`.

`release.py --dry` prints the commands, `--from N` resumes, `--count` says how many steps there are.

### When a step fails

The release stops there. What to do depends on whether anything has left the machine yet.

| It stopped | Do |
|---|---|
| **before the mirror step, on the text or a tool** | Nothing is public. Fix the cause in the source, not in an output, and run the release again from step 1. |
| **before the mirror step, on something outside the project** (no network, a full disk, a missing library) | Put that right, then `release.py --from N`, with the number of the step that stopped. |
| **at the mirror step** | Run it again: it sends only what the far side lacks. `mirror.py --check` says what the far side still lacks. |
| **after something is public** | Go forward. Don't move a published tag or quietly replace a file: make the fix the next release. |

Build a release from a clean checkout of one commit, not from a folder with edits in progress, so that what went out can
be built again. The last step is a look at the far side: the release isn't done until what readers get is what was built.

## qa.py

Runs every `[[qa.checks]]` at once, each in its own process, and prints one table with each check's time. A failing
check prints its loud lines (FAIL, STALE, EDITED, ORPHAN, MISSING, MISSED, ERROR) wherever they sit, then its last 40
lines. `gating = false` makes a row report-only. `after = "gate"` makes a row wait for another. `stamp = [...]`
with `--stamp` records `check:<name>` on those sources, so freshness can tell when the text changed since the check
last passed.

## freshness.py: the states

| State | Meaning | Fails? |
|---|---|---|
| FRESH | built from the sources as they are now | no |
| STALE | a source changed since it was built: rebuild it | yes |
| EDITED | changed by hand after it was built: fold the edit into the master, rebuild | yes |
| MISSING | expected and not on disk | yes |
| ORPHAN | on disk where outputs live, and nothing builds it | yes |
| ERROR | the check itself could not run, or `stamps.json` is damaged | yes |
| BEHIND | a copy off this machine lags the local file: a release step not yet taken | no |
| UNSTAMPED | no fingerprint to judge by | no |

BEHIND is deliberately not a failure. A release is checked before anything leaves the machine, so the remote copy is
always one step behind until the mirror step runs.

The families are declared in `[[freshness.families]]`, each with a kind: `rebuild` (rebuild into a temp folder and
compare, the strongest check), `stamps` (fingerprints, for outputs too slow or too heavy to rebuild, like a PDF),
`remote` (what was sent off the machine), `check` (the sources a check last passed on) and `ledger`.

## selftest.py: checks that check themselves

A check that has never been seen to fail proves nothing. Each `[[selftest.plants]]` copies the project to a temp
folder, runs the check on the clean copy (it must pass), plants one known mistake, and runs it again (it must fail and
say what it should). The plant's `old` text must occur exactly once, so when the text moves on, the plant says so
instead of silently testing nothing.

Every gate lint and every qa check needs at least one plant, or an entry in `[selftest] exempt` with the reason. A
check with neither fails the self-test with NO PROOF. That is the rule "a new check comes with its proof", enforced.

## pipeline.py and configcheck.py

`pipeline.py` runs `[[pipeline.checks]]` in order: usually freshness and `configcheck.py`, which checks that every
script `kit.toml` names exists, every list parses, every freshness family is well formed and no step name repeats.
