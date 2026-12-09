#!/usr/bin/env python3
"""Tests for agent-gate.py. Run: python3 -I hooks/test_agent_gate.py"""
import json, os, subprocess, sys, tempfile

HOOK = os.path.join(os.path.dirname(os.path.realpath(__file__)), 'agent-gate.py')
tmp = tempfile.mkdtemp()
root = os.path.join(tmp, 'work')
os.makedirs(os.path.join(root, 'repo'))
cfgp = os.path.join(tmp, 'cfg.json')
json.dump({'data_dir': os.path.join(tmp, 'data'), 'enabled_roots': [root]}, open(cfgp, 'w'))


def run(sub, model=None, caller=None, cwd=os.path.join(root, 'repo')):
    ti = {'subagent_type': sub} if sub else {}
    if model:
        ti['model'] = model
    d = {'tool_name': 'Agent', 'tool_input': ti, 'cwd': cwd}
    if caller:
        d['agent_type'] = caller
    out = subprocess.run([sys.executable, '-I', HOOK], input=json.dumps(d), capture_output=True, text=True,
                         env={**os.environ, 'LEAN_CONFIG': cfgp}).stdout
    return 'deny' if '"deny"' in out else 'allow'


cases = [
    (('general-purpose',), 'deny'),
    ((None,), 'deny'),                                  # no type means general-purpose
    (('general-purpose', 'sonnet'), 'allow'),           # explicit model is a deliberate choice
    (('Explore',), 'allow'), (('Plan',), 'allow'), (('fork',), 'allow'),
    (('brand-voice:quality-assurance',), 'allow'), (('web-fetch',), 'allow'),
    (('builder',), 'allow'), (('scout',), 'allow'), (('reviewer',), 'allow'),
    (('builder', 'opus'), 'deny'),                      # lean types keep their model
    (('builder', None, 'scout'), 'deny'),               # scouts start nothing
    (('reviewer', None, 'builder'), 'deny'),            # workers start only scouts
    (('scout', None, 'builder'), 'allow'),
    (('track-lead', None, 'track-lead'), 'deny'),
    (('general-purpose', None, None, os.path.join(tmp, 'elsewhere')), 'allow'),  # out of scope: hook does nothing
]
bad = 0
for args, want in cases:
    got = run(*args)
    if got != want:
        bad += 1
        print(f'FAIL {args}: want {want}, got {got}')
print(f'{len(cases) - bad}/{len(cases)} passed')
sys.exit(1 if bad else 0)
