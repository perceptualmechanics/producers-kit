# The Producer's Kit

A starter template that gives a writing project the machinery of a well-run one on day one: a single source of
truth, a release pipeline, fingerprints that say when an output is out of date, checks that prove they work, a way to
send heavy work to your own Mac (optional), a workflow for AI agents, a ledger of every finding, and writing checks that read
your text against your own rules.

## Quick start

Python 3.11 or newer (or `pip install -r requirements.txt` on an older one). From this folder:

```
python3 tools/qa.py --project examples/sample-book          # the whole check on the sample book: one table, all clean
python3 tools/release.py --project examples/sample-book     # build, check and publish it, step by step
python3 tools/freshness.py --project examples/sample-book -v   # every output and whether it is current
```

Then change a sentence in `examples/sample-book/book.md` and run the third command again: the outputs built from it
now read STALE, and `release.py` brings them back. For that the PDF and site need `pip install -r requirements-publish.txt`
and `python3 -m playwright install chromium`. Without them those two say SKIPPED: an unchanged book still releases, but
after a change the release stops at step 2, because it won't send out a PDF that is behind the text.

**Start your own project:** copy `template/` and `tools/` into a new repository, set `[project] name` in `kit.toml`,
write in `master.md`, and run `python3 tools/release.py`.

Your copy's `PROCESS.md` is your project's own manual. It says what is different about your project and leaves the method
to the docs here, so there is one copy of each. An improvement any project could use belongs here first.

That is all you need to begin. Everything below is reference, for when you want it.

---

## The principles

These are built into the defaults, not just written here.

1. **Checks are probes, not judges.** Each check answers one stated question, at the smallest size that answers it.
2. **A tool's assumptions live in the source,** where a person can read them: the rules are in `lists/`, the steps
   and checks in `kit.toml`, never only inside code.
3. **When a verdict moves, ask first whether the check is wrong,** before changing the work.
4. **Homemade standards are labelled as homemade,** in plain words. The kit's own thresholds say so where they sit.
5. **In a new field, ask how it is normally done** before building past it. Each doc ends with how its part compares
   to normal practice.
6. **Fine-tuning comes from real use and real people,** not from the model. The lists start short and grow from
   reviews.
7. **Heavy work runs on your own machine.** The simplest way is to run the builder (a person, or an agent such as
   Claude Code) on that machine directly. The Mac worker is an optional alternative, for when the work must be sent from
   the cloud.
8. **Two layers for everything.** A friendly, shallow introduction gets people in; deep dives are there when they are
   ready. This README, the templates and the sample book's outputs all have that shape.
9. **Remove the cause before adding a guard.** When a mistake keeps coming back, walk back through what already exists
   and delete, merge or read from the source first. A new check is the exception, and says why
   ([docs/AGENTS.md](docs/AGENTS.md)).

## What each part does

| Part | What it does | Files | More |
|---|---|---|---|
| Single source of truth | One master in Markdown; every output is built from it; nothing downstream is edited | `template/master.md`, `tools/export.py` | [docs/SOURCE-OF-TRUTH.md](docs/SOURCE-OF-TRUTH.md) |
| Release pipeline | The steps in `kit.toml`, run in order, stopping at the first failure; the whole check in one table | `tools/release.py`, `qa.py`, `pipeline.py`, `configcheck.py` | [docs/RELEASE.md](docs/RELEASE.md) |
| Fingerprints and freshness | Every output stamped with its sources' hashes; FRESH, STALE, EDITED, ORPHAN, BEHIND | `tools/stamplib.py`, `freshness.py`, `mirror.py` | [docs/RELEASE.md](docs/RELEASE.md) |
| Checks that check themselves | Each check is run on a clean copy and on a copy with one planted mistake; a check with no proof fails | `tools/selftest/selftest.py` | [docs/RELEASE.md](docs/RELEASE.md) |
| Mac worker (optional) | Releases and command batches on your Mac, sent as git bundles, returned with a sha256 manifest. It runs whatever lands in its exchange folder, so keep that folder private to you | `tools/mac/` | [docs/MAC-WORKER.md](docs/MAC-WORKER.md) |
| Agent workflow | Briefs and hand-backs in two layers; edits as exact data, merged all or none; who decides, writes and builds | `template/agents/`, `tools/apply.py` | [docs/AGENTS.md](docs/AGENTS.md) |
| Findings ledger | Every finding once; statuses from searches; a new review sorted into NEW and REPEAT | `tools/ledger/` | [docs/AGENTS.md](docs/AGENTS.md) |
| Writing checks | Six lints against your own lists, report-only by default; a term finder | `tools/*lint.py`, `gate.py`, `termfind.py` | [docs/WRITING-CHECKS.md](docs/WRITING-CHECKS.md) |
| Publishing (optional) | The reader edition to a themed, hyphenated PDF and a two-layer static site | `tools/publish/` | below |

## The sample book

`examples/sample-book/` is *The Small Plot*, a short gardening handbook written to exercise every part: one master,
a data file the prose must agree with, one entry in each list, a ledger with four findings, a sample agent pass, and
24 self-test plants, one or more for every check. Its outputs (`out/`) are committed so you can see them, and they
keep the two layers: `out/export/intro.md` and the site's front page are the short layer; the chapters, the full
reader edition and the PDF are the deep one.

## Commands

All take `--project DIR` (or run them from inside the project folder).

| Command | Does |
|---|---|
| `tools/release.py [--dry] [--from N]` | the release steps |
| `tools/qa.py [--stamp] [-v]` | the whole check |
| `tools/freshness.py [-v] [--only FAMILY]` | is every output current |
| `tools/selftest/selftest.py [-v] [--only PLANT]` | every check proves it can fail |
| `tools/gate.py [-v]` | the six writing checks in one table |
| `tools/export.py [--clean]` | build the text outputs |
| `tools/termfind.py` | propose terms; find names spelled two ways |
| `tools/apply.py EDITS_DIR [--dry]` | merge agents' edits, all or none |
| `tools/ledger/verify.py [--write]`, `check_repeats.py REVIEW` | the ledger |
| `tools/mac/mac.py release / run / fetch` | the Mac worker (optional) |
| `tools/publish/pdf.py`, `site.py` | the publishing kit |

## Requirements

The core kit is the Python 3 standard library (3.11+, or 3.8+ with `tomli`). The publishing kit adds
python-markdown, pyphen, pypdf and Playwright with Chromium (`requirements-publish.txt`). The Mac worker needs git and
macOS's launchd; its round trip test runs anywhere.

## Licence

MIT. See [LICENSE](LICENSE). The bundled EB Garamond face is under the SIL Open Font License
(`tools/publish/fonts/eb-garamond/LICENSE`).
