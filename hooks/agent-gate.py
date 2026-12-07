#!/usr/bin/env python3
"""PreToolUse hook on the Agent tool: only lean agent types, with fixed models, under the nesting rules.
Extra agent types are the .md files in the config's extra_agents_dir (they count as workers).
Fails open: on any error it allows the call."""
import glob, json, os, sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), 'tools'))

CORE_WORKERS = {'thinker', 'designer', 'reviewer', 'checker', 'builder', 'mechanic'}
BUILTIN_OK = {'web-fetch', 'claude-code-guide', 'statusline-setup'}


def deny(reason):
    print(json.dumps({'hookSpecificOutput': {'hookEventName': 'PreToolUse', 'permissionDecision': 'deny',
                                             'permissionDecisionReason': reason}}))
    sys.exit(0)


def extra_types():
    try:
        import lean_config
        d = lean_config.load()['extra_agents_dir']
        return {os.path.basename(p)[:-3] for p in glob.glob(os.path.join(d, '*.md'))
                if os.path.basename(p) != 'routing.md'} if d else set()
    except Exception:
        return set()


try:
    data = json.load(sys.stdin)
    if data.get('tool_name') != 'Agent':
        sys.exit(0)
    WORKERS = CORE_WORKERS | extra_types()
    LEAN = WORKERS | {'track-lead', 'scout'}
    ti = data.get('tool_input') or {}
    want = ti.get('subagent_type') or 'general-purpose'
    caller = data.get('agent_type')  # set only when the call comes from inside an agent
    guide = "See the lean-agents skill: " + ', '.join(sorted(LEAN)) + '.'
    if want not in LEAN | BUILTIN_OK:
        deny(f"'{want}' agents aren't allowed (they run on an expensive model with no limits). Pick the lean type for this task. {guide}")
    if want in LEAN and ti.get('model'):
        deny(f"Don't override the model: '{want}' has its model and effort fixed in its definition. If the task needs a stronger model, pick a stronger type (e.g. thinker or reviewer).")
    if want in BUILTIN_OK and (ti.get('model') or 'haiku') not in ('haiku', 'sonnet'):
        deny(f"Run '{want}' on haiku or sonnet, not {ti.get('model')}.")
    if caller == 'scout':
        deny("Scouts don't start other agents. Return what you found.")
    if caller in WORKERS and want != 'scout':
        deny(f"A {caller} may only start scouts. Report back to your track lead or the main chat so they can start a '{want}'.")
    if caller == 'track-lead' and want == 'track-lead':
        deny("Track leads don't start other track leads. Report to the main chat.")
except SystemExit:
    raise
except Exception:
    pass
sys.exit(0)
