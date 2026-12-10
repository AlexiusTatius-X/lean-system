#!/bin/sh
# Stops the Docker VM after 30 idle minutes: no containers, no locked run, nothing queued.
# Does nothing unless docker.stop is set in the config (e.g. "colima stop").
L=$(cd "$(dirname "$0")/.." && pwd)
STOP=$(python3 -I "$L/tools/lean_config.py" get docker.stop 2>/dev/null)
[ -n "$STOP" ] || exit 0
EV=$(python3 -I "$L/tools/lean_config.py" get evidence_dir 2>/dev/null)
[ -n "$EV" ] || exit 0
PID=${TMPDIR:-/tmp}/lean-docker-idle.pid
[ -f "$PID" ] && kill -0 "$(cat "$PID")" 2>/dev/null && exit 0
echo $$ > "$PID"; trap 'rm -f "$PID"' EXIT
LOCK=$EV/locks/heavy-tests
idle=0
while [ $idle -lt 30 ]; do
  sleep 60
  docker info >/dev/null 2>&1 || exit 0
  if [ -d "$LOCK" ] || pgrep -f 'run-locked.sh' >/dev/null || [ -n "$(docker ps -q 2>/dev/null)" ]; then
    idle=0
  else
    idle=$((idle + 1))
  fi
done
sh -c "$STOP" >/dev/null 2>&1
