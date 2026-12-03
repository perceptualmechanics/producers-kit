# The Small Plot: findings ledger

One entry per distinct finding, merged across 1 reviews (review-1 to review-1). The data is `ledger.json`; this page is written by `verify.py` and is overwritten on every run.

**Text checked:** `book.md` (master), `data/crops.json` (table).

## Counts

| Status | Entries |
|---|---|
| open | 0 |
| fixed | 1 |
| guarded | 2 |
| wontfix | 1 |
| **all** | **4** |

Seen once: 4. Twice: 0. Three times or more: 0.

## Seen more than once

A finding seen in two or more reviews was fixed by instance, or not fixed. Its cause needs a fix, or a guard. Most-seen first.

| Finding | Seen | Status | Why it kept coming back |
|---|---|---|---|

## Still open

| Finding | Seen | Reviews | Where it stands |
|---|---|---|---|

## All entries

| id | Category | Seen | Status | Fixed by | Guard |
|---|---|---|---|---|---|
| no-glossary | terms | 1 | fixed | pass-1 |  |
| watering-line-repeated | repetition | 1 | guarded | pass-1 | textlint water-at-base (limit 3) |
| tomato-frost | facts | 1 | guarded | pass-1 | factlint K1 (tomato-frost) |
| sun-hours-per-crop | structure | 1 | wontfix |  |  |

## What was searched

Patterns are regular expressions, matched line by line, case-sensitive.

- **no-glossary** (fixed, status follows the search)
  - `^# Glossary` in master: present, 1 line(s), pass
- **tomato-frost** (guarded, status follows the search)
  - `[Tt]omato(?:es)? (?:survive|tolerate)` in master: absent, 0 line(s), pass
- **watering-line-repeated** (guarded, status follows the search)
  - `[Ww]ater at the base of the plants` in master: max:3, 3 line(s), pass
