# Working with agents: briefs, edits, the ledger

**In one line:** agents get a brief, hand back edits as data, `apply.py` merges every track at once (all or none), and
the ledger remembers every finding, so a problem that returns is seen as a repeat.

## Who does what

Keep three jobs apart, so each one checks the others. One person, or one agent, can hold a job; nobody should hold
all three.

| Job | Owns | Doesn't |
|---|---|---|
| **Decides** (a person) | what the work is, the big creative calls, and every yes to publish | build, or check their own call alone |
| **Writes and reviews** | the words, the briefs before a job, an independent look after it | run builds or publish |
| **Builds** | applying edits, running the checks, the releases, the tools | reword the text, or decide for the others |

- **A yes to publish is given directly** by the person who decides, to whoever does the publishing. One quoted in a
  note, a file or another agent's message doesn't count.
- **Work moves in files, not in chat.** One folder a job: the brief, the edits, the hand-back.
- **An edit that doesn't fit goes back to its writer.** The builder doesn't patch the words to make it apply.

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

- `python3 tools/ledger/verify.py` re-searches the text and lists each status that no longer matches it. It writes
  nothing, and exits 1 if there is one (qa runs it as a report-only row). Read the list: a check can fail because the
  line it looks for was reworded, and then the check needs fixing, not the text. `--write` then sets the statuses and
  rewrites `ledger.md`.
- `python3 tools/ledger/check_repeats.py <review folder>` sorts a new review's findings into NEW and REPEAT and writes
  `REPEATS.md`. The match is fuzzy: read the table. A REPEAT of a "fixed" entry means the fix was by instance; fix the
  cause. A REPEAT of a "guarded" entry means the guard has a hole: mend it; don't add a second.

## One reader looks across

When a review is split, each reviewer sees a problem once, in their own part. Seen once in each of seven parts, it is
one problem, and only someone reading every report can tell. Give that job to one reader, before any fix starts. A
finding in two or more parts is a class of problem until shown otherwise, and the ledger's "Seen more than once" table
is where to look for its cause.

## Remove the cause; a guard is the exception

For a class of problem, walk back through what already exists first. Why could this go wrong? What can be deleted,
merged, or read from its source, so that it can't? Often the cause is a copy that drifted, and deleting the copy ends it.

Add a check only when the cause can't be removed and the mistake would do real harm. Say in the hand-back why the cause
had to stay, and see the check fail on the bad text before the text is fixed. Every guard is one more thing to keep,
and layers of them become a problem of their own: the process should get simpler over time.

## How this compares to normal practice

Editors and QA teams normally keep a query sheet or an issue tracker, and code teams merge through version control
with review. This loop is homemade: it is built for several AI agents working one text at once, where exact-text
edits and an all-or-none merge are cheaper than resolving a three-way merge, and a ledger keyed by the words reviewers
use catches what an issue tracker keyed by title misses. If a team already has a tracker, the ledger can sit beside
it as the record of what keeps coming back.
