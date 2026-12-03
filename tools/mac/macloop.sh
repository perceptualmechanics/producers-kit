#!/bin/bash
# macloop.sh: the Mac worker's loop. launchd runs it (install.sh sets that up); it never stops itself.
# Each pass:
#   1. fetch every bundle-*.bundle in the exchange folder into the worker's repo, to a fixed point (an older bundle can
#      need another's commits); a bundle already fetched is skipped
#   2. take macqueue.py, macrun.py, macrelease.py and this file from the newest mac/worker ref, restarting itself when
#      this file changed, so the worker updates itself from what the cloud side sends
#   3. run the queued releases (macrelease.py), then a slice of the command queue (macqueue.py)
#   4. when both are idle, wait `idle` seconds; otherwise go round again after `poll` seconds
# An empty queue costs a few file reads every few minutes. --once runs one pass and exits (for a test, or by hand).
HERE="$(cd "$(dirname "$0")" && pwd)"
CONF="$HERE/worker.json"
get() { python3 -c "import json,sys; print(json.load(open(sys.argv[1]))[sys.argv[2]])" "$CONF" "$1"; }
EX=$(get exchange); REPO=$(get repo); TOOLS=$(get tools); IDLE=$(get idle); POLL=$(get poll); VENV=$(get venv)
PY=python3; [ -x "$VENV/bin/python3" ] && PY="$VENV/bin/python3"
J=$(sysctl -n hw.perflevel0.physicalcpu 2>/dev/null || sysctl -n hw.ncpu 2>/dev/null || nproc 2>/dev/null || echo 4)
while true; do
  cd "$REPO" || exit 1
  more=1
  while [ $more = 1 ]; do
    more=0
    for f in "$EX"/bundle-*.bundle; do
      [ -e "$f" ] || continue
      n=$(basename "$f" .bundle)
      [ -n "$(git for-each-ref --count=1 "refs/remotes/$n/")" ] || { git fetch -q "$f" "refs/heads/*:refs/remotes/$n/*" 2>/dev/null && more=1; }
    done
  done
  W=$(git for-each-ref --sort=-committerdate --count=1 --format='%(objectname)' 'refs/remotes/*/mac/worker')
  if [ -n "$W" ]; then
    for x in macqueue.py macrun.py macrelease.py; do
      git show "$W:$TOOLS/mac/$x" > "$HERE/$x.new" 2>/dev/null && mv "$HERE/$x.new" "$HERE/$x"; rm -f "$HERE/$x.new"
    done
    if git show "$W:$TOOLS/mac/macloop.sh" > "$HERE/macloop.sh.new" 2>/dev/null && ! cmp -s "$HERE/macloop.sh.new" "$HERE/macloop.sh"; then
      mv "$HERE/macloop.sh.new" "$HERE/macloop.sh"; echo "$(date '+%H:%M') worker ${W:0:12}: macloop.sh changed; restarting"
      exec bash "$HERE/macloop.sh" "$@"
    fi
    rm -f "$HERE/macloop.sh.new"
  fi
  rel=$("$PY" "$HERE/macrelease.py" --conf "$CONF")
  out=$("$PY" "$HERE/macqueue.py" --conf "$CONF" --budget 900 -j "$J")
  echo "$(date '+%H:%M') $rel; $out"
  [ "${1:-}" = "--once" ] && exit 0
  if echo "$out" | grep -q 'queue: empty' && echo "$rel" | grep -q 'none queued'; then sleep "$IDLE"
  elif echo "$out" | grep -q 'STUCK'; then sleep "$IDLE"   # a stuck batch waits for a corrected queue instead of spinning
  else sleep "$POLL"
  fi
done
