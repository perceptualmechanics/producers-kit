# Hand-back: {{TRACK}} ({{DATE}})

<!-- The first block is the short layer: the coordinator reads it and knows what to do next. The rest is evidence. -->

**Result:** {{done / partly done / blocked}}, in one sentence.
**Edits:** `edits/{{TRACK}}.json`, {{N}} edits. `apply.py --dry` on the current master: {{applied N, conflicts 0}}.
**Needs a decision:** {{none, or the one question, with your recommendation}}

---

## The detail

### Findings worked

| Finding (ledger id) | What changed | Edit # |
|---|---|---|
| {{id}} | {{one line}} | {{n}} |

### Checks run

Paste the table from `python3 tools/gate.py` (and `qa.py` if asked), on the master with your edits applied in a copy.

### Flags I believe are wrong

{{The check, the line, and why. The coordinator decides whether the check or the text changes.}}

### New findings (for the ledger)

Write each as one list item: where it is, a short anchor (a few words), what's wrong. `check_repeats.py` reads this
section and sorts each into NEW or REPEAT.

- {{finding}}

### Seen, not touched

- {{anything outside the task}}
