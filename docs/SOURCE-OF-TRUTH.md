# The single source of truth

**In one line:** every fact lives in one file, the master; everything else is built from it and never edited by hand.

## The convention

- **One master.** `kit.toml` names it (`project.master`). It is plain Markdown: `#` headings are chapters, `##` and
  below are sections. Write every rule, fact and sentence there, once.
- **A manuscript in chapter files is still one master.** If you keep one file a chapter, list them in order in
  `export.sources` (and `writing.texts`); the exporter reads them as one book, and `writing.read_in_order = true` lets
  termlint do the same.
- **One more source, if you need it: data.** When a program needs facts as data (a table, a chart, a game tool), keep
  them in a JSON file under `data/` and list it in `writing.data`. `synclint` checks that the prose and the data say
  the same thing. Two sources is the limit: a third copy is where drift starts.
- **Outputs are built, never edited.** `tools/export.py` turns the master into `out/export/` (the reader edition, the
  short layer, one file a chapter, an outline). The publishing kit turns those into a PDF and a site. Each output
  opens with a line saying it is built and from what.
- **Every output carries a fingerprint.** The builder records each output's sha256 and its sources' sha256 in
  `stamps.json`. `tools/freshness.py` then knows whether an output is current (FRESH), behind its source (STALE) or
  changed by hand (EDITED).
- **Comments are for editors.** An HTML comment in the master never reaches a reader (one shown
  in a code block or a code span is text, and does). A comment of the form
  `<!-- @name ... -->` is a directive a tool reads (`@intro` marks the short layer); any other comment is a note to
  self, and `textlint` reports it so notes don't pile up.
- **Sections for editors.** A heading listed in `writing.not_printed` ("Notes for Editors") holds working notes: the
  exporter leaves it out of every output, and the prose checks skip it.
- **Two layers.** Mark one chapter `<!-- @intro -->`: one screen that gets a reader started. The rest of the book is the
  deep layer, one chapter at a time. The exporter and the site keep that shape.

## Text that can't be built

Some text downstream has to be written by hand: a one-line summary of a chapter, a short card for a long rule. It goes
stale in silence when its source changes. Tie it to its source:

1. When a person checks the summary against the source, record the source's text beside it, or that text's sha256.
2. A check compares the record with the source as it is now, and fails when they differ.
3. A person reads the summary again, fixes it if it needs it, and records the new text.

Recording without reading defeats it. The kit has no tool for this: what counts as "the source" of a summary differs too
much between projects. Build the summary from the source instead wherever you can.

## What goes where

| You want to | Change | Then |
|---|---|---|
| Fix a sentence or a fact | the master | `release.py` rebuilds everything that depends on it |
| Change a number a program reads | the data file, and the sentence that states it | `synclint` checks they agree |
| Add an output | a function in `export.py`'s `OUTPUTS`, or a release step | declare it in `[[freshness.families]]` |
| Decide against a word, record a fact, add a term | a list in `lists/` | add a self-test plant for it |

If you catch yourself editing a file under `out/`, stop: fold the edit into the master and rebuild. `freshness.py`
will report the hand edit as EDITED until you do.
