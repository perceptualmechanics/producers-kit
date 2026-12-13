# How this project is kept

<!-- Fill each {{...}}; delete what you don't need. Keep every command someone must run on this page, so nobody needs two
pages to do one job. Leave the reasons to the kit's docs. -->

This project follows [the Producer's Kit](https://github.com/perceptualmechanics/producers-kit). Its docs hold the
method; this page holds what is ours. Where they differ, this page wins here.

| For | The method |
|---|---|
| the master and what is built from it | [SOURCE-OF-TRUTH](https://github.com/perceptualmechanics/producers-kit/blob/main/docs/SOURCE-OF-TRUTH.md) |
| who does what, agents' edits, the ledger | [AGENTS](https://github.com/perceptualmechanics/producers-kit/blob/main/docs/AGENTS.md) |
| the writing checks | [WRITING-CHECKS](https://github.com/perceptualmechanics/producers-kit/blob/main/docs/WRITING-CHECKS.md) |
| releasing, and when a step fails | [RELEASE](https://github.com/perceptualmechanics/producers-kit/blob/main/docs/RELEASE.md) |

## Who does what

- **Decides:** {{NAME}}. Nothing is published without their yes.
- **Writes and reviews:** {{WHO}}.
- **Builds:** {{WHO}}.

## After an edit

`python3 tools/qa.py`

## A release

`python3 tools/release.py`, then {{WHAT A PERSON DOES BY HAND}}.

## What is ours alone

{{ANYTHING THE KIT DOESN'T COVER: its commands, and why it exists}}
