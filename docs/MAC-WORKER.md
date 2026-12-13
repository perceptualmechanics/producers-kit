# The Mac worker (optional)

Most projects don't need this. If the builder can work on the Mac directly, do that (the README's principle 7). Use the
worker when the work has to be sent there from the cloud or another machine.

**In one line:** your own Mac runs the heavy work (releases, long batches) while the cloud, or any other machine,
orchestrates: it sends a commit and a request, the Mac runs it and sends back a log, a manifest and the changed files.

> **Security, read this first.** The worker runs whatever commands are queued in its exchange folder, and it
> updates its own scripts from the newest bundle it receives. So **anything that can write to the exchange folder
> can run code on your Mac, at every login.** Keep that folder private to you: not a shared Dropbox or Drive folder,
> not a folder other accounts or apps can write to. `install.sh` makes it readable and writable by you alone
> (`chmod 700`); keep it that way. Only send it commits you trust, from machines you control.

## Set it up (once, on the Mac)

```
bash tools/mac/install.sh            # add --publish for the PDF and site steps; --dry to see what it would do
```

It makes a venv, the exchange folder (`~/ProducersKit/exchange` by default), the worker's own repository, and a
launchd agent (`com.producerskit.worker`) that runs `macloop.sh` now and at every login. Every path and the label are
in `kit.toml` `[mac]`.

## Use it (from the orchestrating machine)

```
python3 tools/mac/mac.py release r1 --commit <full sha>        # run release.py on that commit
python3 tools/mac/mac.py run job1 --ref HEAD -- python3 tools/qa.py   # one command at one commit
```

Each writes a few files and a `commit.tsv` listing where they go in the exchange folder (the queue file last, though
work whose commit hasn't arrived waits for it). Get them there however suits you, as long as only you can write there:
a private synced folder, a file bridge, a USB stick. Then collect the result:

```
python3 tools/mac/mac.py fetch r1 --tgz <exchange>/macrun-release-r1.tgz
```

`fetch` checks every returned file against the manifest's sha256 before you use it.

## How it works

- Commits travel as git bundles, built against the commits the Mac is known to have (a commit counts as known only
  once a batch that carried it has come back).
- The loop fetches every bundle, takes its own scripts from the newest `mac/worker` ref (so it updates itself), runs
  queued releases (`macrelease.py`), then a slice of the command queue (`macqueue.py`, `macrun.py`).
- A release runs in a fresh worktree, one step at a time, so each step has its own time in the manifest; it stops at
  the first failure and is packed either way, with every file it made or changed, the ones git ignores included.
- Work runs at low priority (`nice 10`) and at most `jobs` at once (or the number in `mac-jobs.txt` in the exchange
  folder), so your own work comes first.
- `progress.tsv` and `release-progress.tsv` in the exchange folder say what is running; read them with `cat`.

`python3 tools/mac/test_worker.py` runs the whole round trip in a temp folder (on Linux too; only launchd is skipped).
