#!/usr/bin/env python3
"""Tests for memory-nudge.py with crafted transcripts and a temporary lean config. Run: python3 -I hooks/test_memory_nudge.py"""
import json, os, subprocess, sys, tempfile

HOOK = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'memory-nudge.py')
TMP = tempfile.mkdtemp()
CFG = os.path.join(TMP, 'cfg.json')
json.dump({'data_dir': os.path.join(TMP, 'data')}, open(CFG, 'w'))
STATE = os.path.join(TMP, 'data', 'state', 'memory-nudge')
fails = []


def entry(total, sidechain=False):
    return json.dumps({'type': 'assistant', 'isSidechain': sidechain,
                       'message': {'usage': {'input_tokens': 10, 'cache_read_input_tokens': total - 10, 'cache_creation_input_tokens': 0}}})


def transcript(name, sizes):
    p = os.path.join(TMP, name + '.jsonl')
    with open(p, 'w') as fh:
        fh.write(json.dumps({'type': 'user', 'message': 'hello'}) + '\n')
        for s in sizes:
            fh.write(entry(s) + '\n')
    return p


def run(sid, path, cfg=CFG):
    r = subprocess.run([sys.executable, '-I', HOOK], input=json.dumps({'session_id': sid, 'transcript_path': path}),
                       capture_output=True, text=True, env={**os.environ, 'LEAN_CONFIG': cfg}, timeout=20)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)['hookSpecificOutput']['additionalContext'] if r.stdout.strip() else ''


def check(name, ok):
    print(('ok   ' if ok else 'FAIL ') + name)
    if not ok:
        fails.append(name)


# 1. small session: silent
check('small session is silent', run('s1', transcript('s1', [20_000, 60_000])) == '')
# 2. large first message: advisory once, no hand-off, even as it grows by less than 250k
p = transcript('s2', [400_000, 410_000])
m = run('s2', p)
check('large first message gives an advisory, not a hand-off', 'hand off now' not in m and 'subagents' in m and 'pasted' in m)
check('the advisory is given once', run('s2', p) == '')
# 3. growth over 250k from a small start: hand off
p = transcript('s3', [30_000, 100_000, 290_000])
m = run('s3', p)
check('growth of 260k triggers the hand-off message', 'hand off now' in m and 'continue here' in m and 'subagents' in m)
check('no repeat inside the same band', run('s3', p) == '')
with open(p, 'a') as fh:
    fh.write(entry(345_000) + '\n')
check('repeats after another step of growth', 'hand off now' in run('s3', p))
# 4. big first message, then growth over 250k: hand off
check('large start plus 250k of work triggers', 'hand off now' in run('s4', transcript('s4', [200_000, 460_000])))
# 5. total over 500k: always triggers, even with a baseline of 450k
check('total of 520k triggers whatever the baseline', 'hand off now' in run('s5', transcript('s5', [450_000, 520_000])))
# 6. missing / corrupt state, bad transcript: never breaks, quiet
p = transcript('s6', [30_000, 300_000])
os.makedirs(STATE, exist_ok=True)
open(os.path.join(STATE, 's6.json'), 'w').write('{not json')
check('corrupt state file is recovered from', 'hand off now' in run('s6', p))
open(os.path.join(STATE, 's6b.json'), 'w').write('[1, 2]')
check('state file of the wrong shape is recovered from', run('s6b', transcript('s6b', [30_000, 40_000])) == ''
      and json.load(open(os.path.join(STATE, 's6b.json')))['baseline'] == 30_000)
# old-format state file ({soft, hard_band}) is replaced, not trusted
json.dump({'soft': True, 'hard_band': 0}, open(os.path.join(STATE, 's6c.json'), 'w'))
check('old-format state file is recovered from', 'hand off now' in run('s6c', transcript('s6c', [30_000, 300_000]))
      and 'baseline' in json.load(open(os.path.join(STATE, 's6c.json'))))
check('missing transcript is quiet', run('s7', os.path.join(TMP, 'nope.jsonl')) == '')
bad = os.path.join(TMP, 'bad.jsonl'); open(bad, 'w').write('garbage\n\x00\xff\n')
check('garbage transcript is quiet', run('s8', bad) == '')
os.chmod(STATE, 0o500)
try:
    run('s9', transcript('s9', [30_000, 300_000]))  # run() asserts exit 0
    check('unwritable state directory does not break the hook', True)
finally:
    os.chmod(STATE, 0o700)
# normal session: baseline 30k, size 260k (growth 230k) is not "pasted material"
check('normal session below the growth trigger gets no advisory', run('s11', transcript('s11', [30_000, 150_000, 260_000])) == '')
# sidechain entries do not set the baseline or the size
p = os.path.join(TMP, 's12.jsonl')
with open(p, 'w') as fh:
    fh.write(entry(450_000, sidechain=True) + '\n' + entry(40_000) + '\n' + entry(80_000, sidechain=True) + '\n' + entry(60_000) + '\n')
check('sidechain entries are ignored', run('s12', p) == '' and json.load(open(os.path.join(STATE, 's12.json')))['baseline'] == 40_000)
# 7. compaction: the size falls, the baseline is reset
p = transcript('s10', [30_000, 280_000])
run('s10', p)
with open(p, 'a') as fh:
    fh.write(entry(60_000) + '\n')
check('after a compaction the growth is measured from the new size', run('s10', p) == '' and json.load(open(os.path.join(STATE, 's10.json')))['baseline'] == 60_000)
# 8. sub-agent calls and sidechain entries are ignored
r = subprocess.run([sys.executable, '-I', HOOK], input=json.dumps({'session_id': 'a', 'agent_id': 'x', 'transcript_path': transcript('a', [600_000])}),
                   capture_output=True, text=True, env={**os.environ, 'LEAN_CONFIG': CFG})
check('sub-agent calls are ignored', r.returncode == 0 and not r.stdout.strip())
# after a compaction to a large size, no "pasted material" advisory
p = transcript('s13', [30_000, 280_000])
run('s13', p)
with open(p, 'a') as fh:
    fh.write(entry(260_000) + '\n' + entry(255_000) + '\n')
check('no pasted-material advisory after a compaction', run('s13', p) == '')

# old config keys: a custom main_hard still takes effect; the new keys win when both are set
def cfg_file(name, memory):
    f = os.path.join(TMP, name + '.json')
    json.dump({'data_dir': os.path.join(TMP, 'data'), 'memory': memory}, open(f, 'w'))
    return f


old = cfg_file('old', {'main_soft': 120_000, 'main_hard': 150_000})
check('old main_hard=150k nudges at 200k (30k start)', 'hand off now' in run('o1', transcript('o1', [30_000, 200_000]), old))
check('default config does not nudge there', run('o2', transcript('o2', [30_000, 200_000])) == '')
new = cfg_file('new', {'growth_soft': 400_000, 'total_hard': 900_000, 'main_hard': 150_000})
check('new keys win over old keys', run('o3', transcript('o3', [30_000, 200_000]), new) == '')


def py(code, cfg):
    r = subprocess.run([sys.executable, '-I', '-c', code], capture_output=True, text=True, env={**os.environ, 'LEAN_CONFIG': cfg},
                       cwd=os.path.dirname(HOOK))
    return r.stdout.strip()


LC = "import sys; sys.path.insert(0, '../tools'); import lean_config as c; "
check('old key maps to growth_soft, total_hard kept at least as large',
      py(LC + "m = c.load()['memory']; print(m['growth_soft'], m['total_hard'])", old) == '150000 500000')
check('main_hard above the default total raises total_hard',
      py(LC + "m = c.load()['memory']; print(m['growth_soft'], m['total_hard'])", cfg_file('big', {'main_hard': 700_000})) == '700000 700000')
check('legacy keys are reported', py(LC + "print(c.legacy_memory_keys())", old) == "['main_soft', 'main_hard']"
      and py(LC + "print(c.legacy_memory_keys())", new) == "['main_hard']" and py(LC + "print(c.legacy_memory_keys())", CFG) == '[]')
check('install.py render keeps MAIN_SOFT / MAIN_HARD as aliases',
      py("import sys; sys.path.insert(0, '..'); import install, lean_config as c; "
         "print(install.render('{{MAIN_SOFT}} {{MAIN_HARD}} {{GROWTH_SOFT}} {{TOTAL_HARD}}', c.load(), 'x'))", CFG).splitlines()[-1] == '250k 500k 250k 500k')
sys.exit(1 if fails else 0)
