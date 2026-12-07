#!/usr/bin/env python3
"""SubagentStop hook: while a run-locked.sh job this subagent started is still running, refuse the stop once and
tell it to wait or hand back with the job's log path and pid (lean-agents rule 3). Never loops (stop_hook_active).
Attribution: hooks/bash-gate.py records each run-locked label per agent_id in <data_dir>/state/runs/<agent_id>.labels
when the subagent starts it; a job is "running" while a `run-locked.sh <label>` process exists. Fails open."""
import glob, json, os, re, subprocess, sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), 'tools'))


def running(label):
    """pids of live processes whose command line is `run-locked.sh <label>`."""
    try:
        out = subprocess.run(['pgrep', '-f', r'run-locked\.sh ' + re.escape(label) + r'( |$)'],
                             capture_output=True, text=True, timeout=3).stdout.split()
    except Exception:
        return []
    mine = {str(os.getpid()), str(os.getppid())}
    return [p for p in out if p not in mine]


try:
    d = json.load(sys.stdin)
    if d.get('stop_hook_active'):
        sys.exit(0)
    aid = ''.join(c for c in str(d.get('agent_id') or '') if c.isalnum() or c in '-_')
    import lean_config
    cfg = lean_config.load()
    EV = os.path.join(cfg['evidence_dir'], 'runs')
    f = os.path.join(cfg['data_dir'], 'state', 'runs', aid + '.labels')
    if not aid or not os.path.isfile(f):
        sys.exit(0)
    labels = list(dict.fromkeys(l.strip() for l in open(f) if l.strip()))
    live = []
    for lab in labels:
        pids = running(lab)
        if pids:
            logs = sorted(glob.glob(os.path.join(EV, '*', lab + '.log')))
            live.append((lab, pids[0], logs[-1] if logs else os.path.join(EV, '<date>', lab + '.log')))
    if not live:
        sys.exit(0)
    desc = '; '.join(f"{lab} (pid {pid}, log {log})" for lab, pid, log in live)
    print(json.dumps({'decision': 'block', 'reason':
        f"Your run-locked job is still running: {desc}. Don't hand back a final report yet. If you are only waiting for it, stop again "
        "(you will be woken when it exits; then read its .summary). If you must hand back now, do so again and give the job's log path "
        "and pid so the lead can read the .summary later."}))
except SystemExit:
    raise
except Exception:
    pass
sys.exit(0)
