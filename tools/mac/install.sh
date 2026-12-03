#!/bin/bash
# install.sh: set up the Producer's Kit worker on this Mac. Run it on the Mac, from the project's repository:
#
#     bash tools/mac/install.sh [--project DIR] [--publish] [--dry]
#
# It reads kit.toml [mac] (neutral defaults: label com.producerskit.worker, exchange ~/ProducersKit/exchange) and:
#   1. makes a venv (kit.toml mac.venv) and installs requirements.txt into it (and requirements-publish.txt plus
#      Playwright's Chromium with --publish, for the PDF and site steps)
#   2. makes the exchange, base and cache folders
#   3. makes the worker's own repository (mac.repo) if it isn't there: an empty repo that commits reach as bundles in
#      the exchange folder; with mac.origin set, a clone of that remote instead
#   4. copies the worker's scripts into the base folder and writes worker.json there (the settings, resolved)
#   5. writes ~/Library/LaunchAgents/<label>.plist and loads it, so the worker starts now and at every login
# --dry prints each step and changes nothing. Run it again after changing [mac]: it replaces the agent.
# To stop the worker: launchctl bootout gui/$(id -u)/<label>   (or launchctl unload the plist)
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
TOOLS="$(dirname "$HERE")"
KIT="$(dirname "$TOOLS")"
PROJECT="."; PUBLISH=0; DRY=0
while [ $# -gt 0 ]; do
  case "$1" in
    --project) PROJECT="$2"; shift 2;;
    --publish) PUBLISH=1; shift;;
    --dry) DRY=1; shift;;
    *) echo "install.sh: unknown option $1"; exit 2;;
  esac
done
do_() { echo "+ $*"; [ $DRY = 1 ] || "$@"; }

# 1. the venv. Bootstrapped at $KIT_VENV or the default, since reading kit.toml may itself need tomli (Python < 3.11).
BOOT="${KIT_VENV:-$HOME/ProducersKit/venv}"
if [ $DRY = 1 ] && [ ! -x "$BOOT/bin/python3" ]; then PYB=python3; else
  [ -x "$BOOT/bin/python3" ] || do_ python3 -m venv "$BOOT"
  do_ "$BOOT/bin/python3" -m pip install -q -r "$KIT/requirements.txt"
  PYB="$BOOT/bin/python3"
fi
CONF="$("$PYB" "$TOOLS/kitconf.py" mac --project "$PROJECT")"
val() { printf '%s' "$CONF" | "$PYB" -c "import json,sys; print(json.load(sys.stdin)[sys.argv[1]])" "$1"; }
LABEL=$(val label); EX=$(val exchange); REPO=$(val repo); BASE=$(val base); CACHE=$(val cache); VENV=$(val venv); ORIGIN=$(val origin)
if [ "$VENV" != "$BOOT" ]; then
  echo "install.sh: kit.toml mac.venv is $VENV but the bootstrap venv is $BOOT: run again with KIT_VENV=$VENV"; exit 2
fi
if [ $PUBLISH = 1 ]; then
  do_ "$VENV/bin/python3" -m pip install -q -r "$KIT/requirements-publish.txt"
  do_ "$VENV/bin/python3" -m playwright install chromium
fi

# 2. folders
do_ mkdir -p "$EX" "$BASE" "$CACHE"
# The worker runs whatever is queued in the exchange folder, so only you may write there.
do_ chmod 700 "$EX" "$BASE"

# 3. the worker's repository
if [ ! -d "$REPO/.git" ]; then
  if [ -n "$ORIGIN" ]; then do_ git clone -q "$ORIGIN" "$REPO"; else do_ git init -q "$REPO"; fi
fi

# 4. scripts and settings
for x in macloop.sh macqueue.py macrun.py macrelease.py; do do_ cp "$HERE/$x" "$BASE/$x"; done
REL_TOOLS="$("$PYB" -c "import os,sys; print(os.path.relpath(sys.argv[1], sys.argv[2]))" "$TOOLS" "$KIT")"
WJ="$(printf '%s' "$CONF" | "$PYB" -c "import json,sys; c=json.load(sys.stdin); c['tools']=c.get('tools') or sys.argv[1]; print(json.dumps(c, indent=1))" "$REL_TOOLS")"
echo "+ write $BASE/worker.json"
[ $DRY = 1 ] && printf '%s\n' "$WJ" || printf '%s\n' "$WJ" > "$BASE/worker.json"

# 5. the launchd agent
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
BODY="$(sed -e "s|@LABEL@|$LABEL|g" -e "s|@BASE@|$BASE|g" -e "s|@VENV@|$VENV|g" "$HERE/worker.plist.template")"
echo "+ write $PLIST"
if [ $DRY = 1 ]; then printf '%s\n' "$BODY"; exit 0; fi
mkdir -p "$(dirname "$PLIST")"
printf '%s\n' "$BODY" > "$PLIST"
launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
launchctl bootstrap "gui/$(id -u)" "$PLIST" 2>/dev/null || launchctl load "$PLIST"
echo "install.sh: worker $LABEL running; exchange folder $EX; log $BASE/agent.log"
echo "install.sh: SECURITY: anything that can write to $EX can run code on this Mac, at every login."
echo "            Keep it private to you: never a shared or public folder. See docs/MAC-WORKER.md."
