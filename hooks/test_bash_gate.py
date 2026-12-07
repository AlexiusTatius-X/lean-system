#!/usr/bin/env python3
"""Tests for bash-gate.py's outward guards, with a stub gh and a temporary lean config. Run: python3 -I hooks/test_bash_gate.py"""
import json, os, stat, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
GATE = os.path.join(HERE, 'bash-gate.py')
SHA = 'a' * 40
STUB = r'''#!/usr/bin/env python3
import json, os, sys
a = sys.argv[1:]
cfg = json.load(open(os.environ['STUB_CFG']))
if cfg.get('fail'):
    sys.exit(1)
if a[:2] == ['pr', 'view']:
    print(json.dumps(cfg['pr']))
elif a[:2] == ['repo', 'view']:
    print(cfg.get('repo', 'acme/app'))
elif a[0] == 'api' and '/commits/' in a[1]:
    print(cfg.get('sha', 'a' * 40))
elif a[0] == 'api' and '/actions/runs?' in a[1]:
    print(json.dumps({'workflow_runs': cfg.get('runs', [])}))
elif a[0] == 'api' and '/jobs' in a[1]:
    print(json.dumps({'jobs': cfg.get('jobs', [])}))
else:
    sys.exit(2)
'''


LEAN_CFG = {'branches': {'squash_only': ['develop', 'env-dev'], 'protected': ['master', 'main']},
            'deploy_guard': {'repo': 'acme/app', 'workflow': 'deploy.yml', 'ci_workflow': 'ci.yml',
                             'job_prefix': 'Images', 'default_ref': 'master'}}


def run(cmd, cfg, agent=None):
    d = tempfile.mkdtemp()
    lc = os.path.join(d, 'lean-config.json')
    json.dump({**LEAN_CFG, 'data_dir': d}, open(lc, 'w'))
    stub = os.path.join(d, 'gh')
    open(stub, 'w').write(STUB)
    os.chmod(stub, 0o755)
    cf = os.path.join(d, 'cfg.json')
    json.dump(cfg, open(cf, 'w'))
    inp = {'tool_name': 'Bash', 'tool_input': {'command': cmd}, 'cwd': d}
    if agent:
        inp['agent_type'] = agent
    r = subprocess.run([sys.executable, '-I', GATE], input=json.dumps(inp), capture_output=True, text=True,
                       env={**os.environ, 'LEAN_GH': stub, 'STUB_CFG': cf, 'LEAN_CONFIG': lc})
    return 'deny' if '"deny"' in r.stdout else 'allow', r.stdout


CI = {'runs': [{'id': 7, 'path': '.github/workflows/ci.yml'}]}
IMG_OK = {'jobs': [{'name': 'Images (build, check, push to ECR)', 'conclusion': 'success'}]}
IMG_BAD = {'jobs': [{'name': 'Images (build, check, push to ECR)', 'conclusion': None}]}
cases = [
    ('merge into develop, no flag', 'gh pr merge 5', {'pr': {'baseRefName': 'develop', 'headRefName': 'feat/x'}}, 'deny'),
    ('merge into develop, --merge', 'gh pr merge 5 --merge', {'pr': {'baseRefName': 'develop', 'headRefName': 'feat/x'}}, 'deny'),
    ('merge into env-dev, --merge, chained', 'cd x && gh pr merge 5 --merge --delete-branch', {'pr': {'baseRefName': 'env-dev', 'headRefName': 'feat/x'}}, 'deny'),
    ('squash into develop', 'gh pr merge 5 --squash', {'pr': {'baseRefName': 'develop', 'headRefName': 'feat/x'}}, 'allow'),
    ('short -s', 'gh pr merge 5 -s -d', {'pr': {'baseRefName': 'develop', 'headRefName': 'feat/x'}}, 'allow'),
    ('develop->master keeps --merge', 'gh pr merge 9 --merge', {'pr': {'baseRefName': 'master', 'headRefName': 'develop'}}, 'allow'),
    ('env-dev->main keeps --merge', 'gh pr merge 9 --merge', {'pr': {'baseRefName': 'main', 'headRefName': 'env-dev'}}, 'allow'),
    ('--admin into master', 'gh pr merge 9 --merge --admin', {'pr': {'baseRefName': 'master', 'headRefName': 'develop'}}, 'deny'),
    ('--admin --squash into main', 'gh pr merge 9 --squash --admin', {'pr': {'baseRefName': 'main', 'headRefName': 'x'}}, 'deny'),
    ('--admin, lookup fails', 'gh pr merge 9 --squash --admin', {'fail': True}, 'deny'),
    ('--merge, lookup fails: fail open', 'gh pr merge 9 --merge', {'fail': True}, 'allow'),
    ('master->develop sync PR with --merge', 'gh pr merge 9 --merge', {'pr': {'baseRefName': 'develop', 'headRefName': 'master'}}, 'allow'),
    ('deploy, images ok', 'gh workflow run deploy.yml --ref master -f environment=production', {**CI, **IMG_OK}, 'allow'),
    ('deploy, images not done', 'gh workflow run deploy.yml --ref master -f environment=production', {**CI, **IMG_BAD}, 'deny'),
    ('deploy, no CI run at all', 'gh workflow run deploy.yml -f environment=production -f commit=' + SHA, {'runs': []}, 'deny'),
    ('deploy, lookup fails: fail open', 'gh workflow run deploy.yml -f environment=production', {'fail': True}, 'allow'),
    ('deploy, other repo', 'gh workflow run deploy.yml -R someorg/other', {'repo': 'x/y', **CI, **IMG_BAD}, 'allow'),
    ('other workflow', 'gh workflow run ci.yml', {**CI, **IMG_BAD}, 'allow'),
    ('unrelated command', 'ls -la', {}, 'allow'),
    ('subagent merge', 'gh pr merge 5 --merge', {'pr': {'baseRefName': 'develop', 'headRefName': 'f'}}, 'deny', 'mechanic'),
]
bad = 0
for c in cases:
    name, cmd, cfg, want = c[:4]
    got, out = run(cmd, cfg, c[4] if len(c) > 4 else None)
    ok = got == want
    bad += not ok
    print(('PASS ' if ok else 'FAIL ') + name + (f'  -> {got}' if ok else f'  expected {want}, got {got}'))
    if got == 'deny' and ok:
        print('     ' + json.loads(out)['hookSpecificOutput']['permissionDecisionReason'][:110])
sys.exit(1 if bad else 0)
