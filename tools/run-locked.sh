#!/bin/zsh
# Runs a heavy local command one at a time, with no model watching.
# Usage: run-locked.sh <label> <workdir> [--timeout <minutes>] [--chain] -- <command…>
#   --timeout <min>  whole-run limit (fractional ok, e.g. 0.05); default 120. Queue wait is not counted.
#                    Env RUN_LOCKED_TIMEOUT_SECS overrides it in seconds (for tests).
#   --chain          the command is several steps separated by a literal `---` argument; they run in
#                    order and the run stops at the first failed step, e.g.
#                    run-locked.sh x dir --chain -- npm run a --- npm run b --- npm run c
# Every step runs in its own process group; on exit, timeout, INT/TERM/HUP the groups are killed
# (so background servers a script started do not survive) and the lock is always released.
# The .summary first line says "exit N in Ns", "TIMEOUT after <n> min" or "STOPPED AT step k (<cmd>)".
# Run it in the background and end the turn; its exit wakes the agent once.
# The full log stays in a file; agents read only <label>.summary.
set -u
usage="usage: run-locked.sh <label> <workdir> [--timeout <minutes>] [--chain] -- <command…>"
if [ $# -lt 4 ]; then echo "$usage" >&2; exit 64; fi
label=$1; workdir=$2; shift 2
tmin=120; chain=0
while [ $# -gt 0 ] && [ "$1" != "--" ]; do
  case "$1" in
    --timeout) [ $# -ge 2 ] || { echo "$usage" >&2; exit 64; }; tmin=$2; shift 2 ;;
    --chain) chain=1; shift ;;
    *) echo "$usage" >&2; exit 64 ;;
  esac
done
[ "${1:-}" = "--" ] && [ $# -ge 2 ] || { echo "$usage" >&2; exit 64; }
shift
L=${0:A:h:h}
cfg() { python3 -I "$L/tools/lean_config.py" get "$1" 2>/dev/null; }
EV=$(cfg evidence_dir)
[ -n "$EV" ] || { echo "run-locked.sh: no evidence_dir (check ~/.claude/lean-config.json)" >&2; exit 78; }
LOCK=$EV/locks/heavy-tests
RUNS=$EV/runs/$(date +%Y-%m-%d)
mkdir -p "$RUNS" "$EV/locks"
log=$RUNS/$label.log; sum=$RUNS/$label.summary
for p in ${(Oa)${(f)"$(cfg path_prepend)"}}; do [ -n "$p" ] && PATH="$p:$PATH"; done
export PATH
echo "queued $(date '+%H:%M:%S')" > "$sum"

# Queue for the lock. A lock is stale when the run that took it is gone (its pid is not running),
# or after 3 hours with no test process running.
while ! mkdir "$LOCK" 2>/dev/null; do
  owner_pid=$(sed -n 's/.* pid \([0-9][0-9]*\)$/\1/p' "$LOCK/owner" 2>/dev/null)
  if [ -n "$owner_pid" ] && ! kill -0 "$owner_pid" 2>/dev/null; then
    sleep 5
    [ "$(sed -n 's/.* pid \([0-9][0-9]*\)$/\1/p' "$LOCK/owner" 2>/dev/null)" = "$owner_pid" ] && rm -rf "$LOCK"
    continue
  fi
  if [ -f "$LOCK/owner" ] && [ -n "$(find "$LOCK/owner" -mmin +180 2>/dev/null)" ] \
     && ! pgrep -f 'jest|playwright' >/dev/null; then
    rm -rf "$LOCK"; continue
  fi
  sleep 30
done
echo "$label $workdir $(date) pid $$" > "$LOCK/owner"
pgids=()
killall_groups() {
  local g
  for g in "${pgids[@]}"; do kill -TERM -- -$g 2>/dev/null; done
  sleep 1
  for g in "${pgids[@]}"; do kill -KILL -- -$g 2>/dev/null; done
}
cleanup() { trap - EXIT INT TERM HUP; killall_groups; rm -rf "$LOCK"; }
on_signal() { echo "$label: STOPPED BY SIGNAL after $(( $(date +%s) - start ))s" > "$sum"; exit 143; }
trap cleanup EXIT
trap on_signal INT TERM HUP

# Start Docker (docker.start in the config, e.g. "colima start") only if this run needs it.
dstart=$(cfg docker.start); dneed=$(cfg docker.needs_pattern)
if [ -n "$dstart" ] && [ -n "$dneed" ] && [[ "$*" =~ "$dneed" ]] && ! docker info >/dev/null 2>&1; then
  zsh -c "$dstart" >/dev/null 2>&1 || echo "warning: docker start ($dstart) failed" >> "$sum"
fi

start=$(date +%s)
if [ -n "${RUN_LOCKED_TIMEOUT_SECS:-}" ]; then limit=$RUN_LOCKED_TIMEOUT_SECS
else limit=$(awk -v m="$tmin" 'BEGIN{printf "%d", m*60}'); fi
deadline=$(( start + limit ))

# Split into steps on a literal ---
steps=(); cur=()
if [ $chain -eq 1 ]; then
  for a in "$@"; do
    if [ "$a" = "---" ]; then steps+=("${(j: :)${(q)cur[@]}}"); cur=(); else cur+=("$a"); fi
  done
  steps+=("${(j: :)${(q)cur[@]}}")
else
  steps+=("${(j: :)${(q)@}}")
fi

: > "$log"
rc=0; stat=""; k=0
for st in "${steps[@]}"; do
  k=$((k+1))
  ( cd "$workdir" && LEAN_LOCKED=1 exec perl -e 'setpgrp(0,0); exec @ARGV' zsh -c "$st" ) >> "$log" 2>&1 &
  pid=$!
  pgids+=($pid)
  while kill -0 $pid 2>/dev/null; do
    if [ $(date +%s) -ge $deadline ]; then
      killall_groups
      stat="TIMEOUT after $(awk -v s=$limit 'BEGIN{printf "%g", s/60}') min"; rc=124; break
    fi
    sleep 0.5
  done
  if [ -z "$stat" ]; then
    wait $pid; rc=$?
    if [ $rc -ne 0 ]; then
      [ $chain -eq 1 ] && stat="STOPPED AT step $k of ${#steps[@]} (${st[1,60]}), exit $rc"
      break
    fi
  else
    break
  fi
done
killall_groups
secs=$(( $(date +%s) - start ))

{
  echo "$label: ${stat:+$stat; }exit $rc in ${secs}s; load $(uptime | sed -E 's/.*averages?: //')"
  grep -E '(Test Suites|Tests|Snapshots):' "$log" | tail -8
  grep -E '^[[:space:]]*[0-9]+ (passed|failed|flaky|skipped)' "$log" | tail -4
  grep -E '^(FAIL |  ● |[[:space:]]+✘)' "$log" | sed 's/^[[:space:]]*//' | sort -u | head -8
  echo "full log: $log"
} > "$sum.tmp" && mv "$sum.tmp" "$sum"

# Stop the Docker VM later if it goes idle (frees its memory; only when docker.stop is set).
nohup "$L/tools/docker-idle.sh" >/dev/null 2>&1 &
exit $rc
