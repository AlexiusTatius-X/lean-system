#!/usr/bin/env python3
"""PreToolUse hook on the Agent tool.

Blocks only the agent types listed in the config's `blocked_agents` (default: general-purpose, which
runs on the main chat's expensive model with no limits), so built-in and plugin agents (Explore, Plan, fork,
web-fetch, plugin agents, ...) keep working. Lean types keep their fixed models and the nesting rules.
Acts only inside the config's enabled_roots. Fails open: on any error it allows the call."""
import glob, json, os, sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), 'tools'))

CORE_WORKERS = {'thinker', 'designer', 'reviewer', 'checker', 'builder', 'mechanic'}


def deny(reason):
    print(json.dumps({'hookSpecificOutput': {'hookEventName': 'PreToolUse', 'permissionDecision': 'deny',
                                             'permissionDecisionReason': reason}}))
    sys.exit(0)


try:
    import lean_config
    cfg = lean_config.load()
    data = json.load(sys.stdin)
    if data.get('tool_name') != 'Agent' or not lean_config.in_scope(cfg, data.get('cwd')):
        sys.exit(0)
    extra = set()
    d = cfg['extra_agents_dir']
    if d:
        extra = {os.path.basename(p)[:-3] for p in glob.glob(os.path.join(d, '*.md')) if os.path.basename(p) != 'routing.md'}
    WORKERS = CORE_WORKERS | extra
    LEAN = WORKERS | {'track-lead', 'scout'}
    ti = data.get('tool_input') or {}
    want = ti.get('subagent_type') or 'general-purpose'
    caller = data.get('agent_type')  # set only when the call comes from inside an agent
    guide = ("Use a lean type instead: scout (Haiku) for lookups, builder (Sonnet) for code, checker (Sonnet) to verify "
             "fixes, reviewer (Opus) for reviews, designer (Opus) for designs, thinker (Opus) for hard problems. "
             "Explore, Plan and fork are also allowed.")
    if want in set(cfg.get('blocked_agents') or ()) and not ti.get('model'):
        deny(f"'{want}' agents are off in this workspace (they run on the main chat's model with no limits). {guide} "
             f"If none fits, start '{want}' again with an explicit model (sonnet or haiku; opus only for judgment work).")
    if want in LEAN and ti.get('model'):
        deny(f"Don't override the model: '{want}' has its model and effort fixed in its definition. If the task needs a stronger model, pick a stronger type (e.g. thinker or reviewer).")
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
