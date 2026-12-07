# Working with agents: briefs, edits, the ledger

**In one line:** agents get a brief, hand back edits as data, `apply.py` merges every track at once (all or none), and
the ledger remembers every finding, so a problem that returns is seen as a repeat.

## The loop

1. **Brief.** Copy `template/agents/BRIEF-TEMPLATE.md`. Its first block says the task, what done means and where to
   hand back, so an agent that reads only that can start. The detail sits below it.
2. **Edits, not files.** Each agent writes `edits/<track>.json`: a list of `{"file", "old", "new", "finding"}`. It
   never edits the master.
3. **Merge.** `python3 tools/apply.py <pass>/edits` applies the tracks in number order (T1, T2, … T10). Each `old` must occur exactly
   once at the moment it is applied. If any edit misses or is ambiguous, nothing is written: every conflict is
   listed in `CONFLICTS.md`, with the tracks whose earlier edits touched that text. Re-key, then apply again.
   `--dry` checks without writing.
4. **Check.** `python3 tools/qa.py`.
5. **Hand-back.** `template/agents/HANDBACK-TEMPLATE.md`: the result in three lines, then the evidence. Its "New
   findings" list feeds the ledger.

## The findings ledger

`ledger/ledger.json` holds one entry per distinct finding: where it was seen, a summary, `match` patterns for the words
reviewers use for it, and `checks` (patterns searched in the text) that set its status.

| Status | Meaning |
|---|---|
| open | still in the text |
| fixed | the checks pass, and no guard names it |
| guarded | the checks pass, and a lint rule catches the whole class (`guard`) |
| wontfix | decided: tell the next reviewers in their brief, so they stop reporting it |

- `python3 tools/ledger/verify.py` re-searches the text, sets each status, and rewrites `ledger.md`. `--dry` writes
  nothing and says whether `ledger.md` still reads as `ledger.json` writes it (qa runs it as a report-only row).
- `python3 tools/ledger/check_repeats.py <review folder>` sorts a new review's findings into NEW and REPEAT and writes
  `REPEATS.md`. The match is fuzzy: read the table. A REPEAT of a "fixed" entry means the fix was by instance; fix the
  cause, or add a guard. A REPEAT of a "guarded" entry means the guard has a hole.

Findings seen in more than one section of a review are a class of problem, not instances: the ledger's "Seen more than
once" table is where to look for causes.

## How this compares to normal practice

Editors and QA teams normally keep a query sheet or an issue tracker, and code teams merge through version control
with review. This loop is homemade: it is built for several AI agents working one text at once, where exact-text
edits and an all-or-none merge are cheaper than resolving a three-way merge, and a ledger keyed by the words reviewers
use catches what an issue tracker keyed by title misses. If a team already has a tracker, the ledger can sit beside
it as the record of what keeps coming back.
