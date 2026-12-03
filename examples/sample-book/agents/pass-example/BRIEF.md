# Brief: T1 (sample pass)

**Your task, in one line:** work review 2's findings on The Small Plot's Planning the Plot chapter.

**Done means:** each finding is fixed by an edit or answered in the hand-back, and `python3 tools/gate.py` is clean on a copy with your edits applied.

**Hand back:** `agents/pass-example/HANDBACK.md`, and your edits as `agents/pass-example/edits/T1.json`. Never edit `book.md` yourself.

---

## The detail

### What you may touch

- Read: `book.md`, `reviews/review-2/SUMMARY.md`, `ledger/ledger.md`.
- Write: only the hand-back and the edits file.

### The findings to work

- review-2: the bed's width is not stated (Planning the Plot).

### What is decided and not to be reopened

- sun-hours-per-crop (wontfix): one sun figure for all six crops.

### The checks

- `python3 tools/apply.py agents/pass-example/edits --dry`, then the gate on a copy.
