#!/bin/sh
# SessionStart hook: refresh yesterday's cost ledger once a day, remind about the weekly tune-up,
# and say when install.py needs re-running after an update. Never blocks or fails the session.
L=$(cd "$(dirname "$0")/.." && pwd)
cfg() { python3 -I "$L/tools/lean_config.py" get "$1" 2>/dev/null; }
# Act only for sessions inside the config's enabled_roots (empty = everywhere). The hook's JSON input is on stdin.
python3 -I "$L/tools/lean_config.py" inscope 2>/dev/null || exit 0
# The main chat does not preload lean-agents, so give it the routing in a few lines.
echo "Lean system: route agent work by type. scout (Haiku): lookups. builder (Sonnet): code and tests. checker (Sonnet): verify listed fixes. reviewer (Opus): first reviews, and money/security/data/migrations. designer (Opus): designs. thinker (Opus): stuck after 2 tries. Built-in Explore, Plan and fork are allowed; the agent types in the config's blocked_agents are not. Details: the lean-agents skill."
D=$(cfg data_dir); [ -n "$D" ] || exit 0
y=$(python3 -I "$L/tools/lean_config.py" yesterday 2>/dev/null); [ -n "$y" ] || exit 0
led="$D/ledger/$y.md"
if [ ! -f "$led" ]; then
  perl -e 'alarm 25; exec @ARGV' python3 -I "$L/tools/cost-ledger.py" "$y" >/dev/null 2>&1
fi
# CI usage runs in the background (about 30 s at most), so it never counts against the hook timeout.
if [ -f "$led" ] && [ -n "$(cfg ci_repos)" ] && ! grep -q '^## GitHub Actions' "$led"; then
  (perl -e 'alarm 45; exec @ARGV' python3 -I "$L/tools/cost-ledger.py" "$y" --ci >/dev/null 2>&1 </dev/null &) >/dev/null 2>&1
fi
[ -f "$led" ] && echo "Lean system: yesterday's cost ledger is at $led ($(sed -n 3p "$led" | tr -d '*'))."
last=$(ls -t "$D"/tuneups/*.md 2>/dev/null | head -1)
days=$(ls "$D"/ledger/????-??-??.md 2>/dev/null | wc -l)
if [ "$days" -ge 7 ] && { [ -z "$last" ] || [ -n "$(find "$last" -mtime +7 2>/dev/null)" ]; }; then
  echo "Lean system: a weekly cost tune-up is due (cost-tuneup skill); offer it to the user once."
fi
stamp="$D/state/installed"
if [ -f "$stamp" ] && [ -n "$(find "$L/agents" "$L/skills" "$L/install.py" -newer "$stamp" -type f 2>/dev/null | head -1)" ]; then
  echo "Lean system: the repo changed since the last install; run: python3 $L/install.py"
fi
exit 0
