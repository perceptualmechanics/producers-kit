# Repeats check

Findings from `reviews/review-2`, checked against `../../ledger/ledger.json`.

**3 findings: 1 REPEAT, 2 NEW.** The match is fuzzy (keywords and key phrases); read each row before acting on it.

| Repeats of an entry that is | Findings | What to do |
|---|---|---|
| guarded | 1 | A lint should catch this. Run the lints; if they pass, the rule has a hole. Widen it. |

## Repeats, most-seen first

### watering-line-repeated (seen 1 times before; guarded)

"Water at the base of the plants" is told in every crop section. Earlier reads: review-1.

Why it kept coming back: Each crop section was written alone, from the same notes.

- `SUMMARY.md` The watering advice is the same line in three crop sections; once is enough.

## New

Add each of these to `ledger.json` as a new entry (or to an existing entry, if the match missed it).

- `SUMMARY.md` The Paths and Access section never says how wide a bed should be, only the path.
- `SUMMARY.md` Zucchini spacing is given as a distance between plants but not between rows.
