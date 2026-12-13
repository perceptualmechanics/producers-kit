# The writing checks

**In one line:** six lints, report-only by default, read the text against the project's own lists; `gate.py` runs them all.

None of them rewrites a word. Each prints `file:line: [RULE] message`, an excerpt and a hint, and exits 1 when it has
anything to say. The rules are yours: the kit ships the engines and short sample lists, and every rule lives in
`lists/`, where a person can read it.

| Lint | Asks | List |
|---|---|---|
| wordlint | Is a word or phrase we decided against back? | `wording.json` |
| termlint | Is each core term explained once, before it is used? Is a retired name back? Is every term in the glossary? | `terms.json` |
| factlint | Is a fact we corrected back? Is the corrected sentence still there? | `facts.json` |
| stalelint | Does every cross-reference "(see A, B)" still point at a real heading? Does every stated count match? | `counts.json` |
| textlint | Leftover notes, tics past their limit, banned words, a passage told too often, a sentence twice in a paragraph? | `textlint.json` |
| synclint | Does the prose state the same numbers as the data file? Does every pin name a real heading? | `sync.json` |

Each file is read alone by default (a reference book's chapters should stand alone). For a book read front to back,
set `writing.read_in_order = true`: termlint then treats the files as one book, so a term explained in chapter one is
known in chapter two.

`tools/termfind.py` is a helper, not a check: it proposes candidate terms from the text (capitalised coinages) and
names spelled more than one way, for a person to accept into `terms.json`.

## Rules are per project

A rule that is right for one book is wrong for another. A historical setting may flag a modern phrase as an
anachronism; the same rule in a present-day novel would flag correct text. So the kit ships no rule you have to
argue with: start with empty lists, and add a rule only when a mistake keeps coming back and its cause can't be
removed ([AGENTS.md](AGENTS.md)). Add its self-test plant in the same pass.

Decide for each check whether it blocks or only reports. Block when wrong text would break something for a reader;
report when it is a matter of style, which is fixed by reading, not by counts.

## Exceptions

A sentence that is right but trips a rule goes in `lists/allow.json` under the lint's name:
`{"rule": "W1", "text": "the exact text on the line", "why": "the reason"}`. Keep it short; every line has a reason.

## When a check fires on something right

Ask first whether the check is wrong (the README's principle 3). Widen an `except` or `not_line`, narrow the pattern, or add an allow
line, and keep the plant that proves the rule still catches what it was written for.

## How this compares to normal practice

Prose linting is an established practice: Vale, proselint, write-good and alex do it for documentation teams, with
style rules kept in files. These lints are homemade and narrower. They grew out of one project's reviews, and their
limits and thresholds (a tic's per-chapter limit, the per-10,000-words rate) are hand-set numbers, not a standard. If
your team already uses Vale, keep it; these add the checks Vale doesn't do (first-use glossing, cross-references
and counts against the headings, prose against a data file).
