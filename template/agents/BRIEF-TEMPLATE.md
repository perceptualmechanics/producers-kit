# Brief: {{TRACK}} ({{DATE}})

<!-- Copy this file into the pass's folder as BRIEF.md and fill every {{...}}. The first block is the short layer: an
agent that reads only it can start. Everything under "The detail" is the deep layer. Delete any part you don't need. -->

**Your task, in one line:** {{ONE LINE: what to do, to what}}

**Done means:** {{THE TEST: for example, `python3 tools/gate.py` is clean and every finding below is fixed or reported}}

**Hand back:** `{{PASS}}/{{TRACK}}/HANDBACK.md` (the template is `agents/HANDBACK-TEMPLATE.md`), and your edits as
`{{PASS}}/edits/{{TRACK}}.json`. Never edit the master yourself: `tools/apply.py` merges every track's edits at once.

---

## The detail

### What you may touch

- Read: {{FILES}}.
- Write: only your hand-back and your edits file. The master, the lists and the tools are read-only to you.

### How to hand back an edit

One JSON object per change, in `edits/{{TRACK}}.json`:

```json
[{"file": "master.md", "old": "the exact text now in the file", "new": "its replacement", "finding": "ledger id or why"}]
```

Each `old` must be copied exactly from the file and occur in it once. Keep it short but unique: a sentence, not a
paragraph. If another track may touch the same sentence, say so in the hand-back. `apply.py` applies every track's
edits all or none and logs any conflict, so a stale `old` costs a re-key, never a broken text.

### The findings to work

{{LIST, each with its ledger id if it has one}}

### What is decided and not to be reopened

{{WONTFIX ENTRIES FROM THE LEDGER, and standing decisions}}

### The checks

- `python3 tools/gate.py` (the writing checks) on a copy with your edits applied: `python3 tools/apply.py edits --dry`.
- A check that flags something you believe is right: say so in the hand-back. Don't add an allow line yourself.
  When a check's verdict moves, the first question is whether the check is wrong (README, principle 3).

### If you find something outside the task

Write it under "Seen, not touched" in the hand-back. Don't fix it.
