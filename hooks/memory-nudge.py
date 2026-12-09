#!/usr/bin/env python3
"""PostToolUse hook, main chat only: nudges the main chat to hand off before its memory gets expensive.
Reads only the `usage` numbers of the last assistant entry (tail of the transcript), never the message content.
Non-blocking (additionalContext, exit 0). Remembers per session what it said, so it does not nag. Fails silent.
Thresholds: memory.main_soft / main_hard / main_step in the config (default 280k / 300k / every 50k after)."""
import json, os, sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), 'tools'))


def memory_tokens(path):
    size = os.path.getsize(path)
    window = 256 * 1024
    while True:
        with open(path, 'rb') as fh:
            fh.seek(max(0, size - window))
            chunk = fh.read()
        for raw in reversed(chunk.splitlines()):
            if b'"usage"' not in raw:
                continue
            try:
                e = json.loads(raw)
            except Exception:
                continue
            if e.get('isSidechain') or e.get('type') != 'assistant':
                continue
            u = (e.get('message') or {}).get('usage')
            if isinstance(u, dict):
                return sum(int(u.get(k) or 0) for k in ('input_tokens', 'cache_read_input_tokens', 'cache_creation_input_tokens'))
        if window >= size or window >= 4 * 1024 * 1024:
            return None
        window *= 4


try:
    d = json.load(sys.stdin)
    if d.get('agent_id') or d.get('agent_type'):
        sys.exit(0)
    sid, tp = d.get('session_id'), d.get('transcript_path')
    if not sid or not tp or not os.path.isfile(tp):
        sys.exit(0)
    t = memory_tokens(tp)
    if t is None:
        sys.exit(0)
    import lean_config
    cfg = lean_config.load()
    if not lean_config.in_scope(cfg, d.get('cwd')):
        sys.exit(0)
    SOFT, HARD, STEP = (int(cfg['memory'][k]) for k in ('main_soft', 'main_hard', 'main_step'))
    STATE = os.path.join(cfg['data_dir'], 'state', 'memory-nudge')
    HANDOFF = cfg['memory'].get('handoff_file') or "the track's STATE.md"
    sf = os.path.join(STATE, ''.join(c for c in str(sid) if c.isalnum() or c in '-_') + '.json')
    try:
        st = json.load(open(sf))
    except Exception:
        st = {}
    msg = None
    if t < SOFT - 30_000:
        if st:
            st = {}
    elif t >= HARD:
        band = (t - HARD) // STEP
        if st.get('hard_band', -1) < band or 'hard_band' not in st:
            st['hard_band'] = band
            msg = (f"Memory is about {t // 1000}k tokens: hand off now. Write the handoff ({HANDOFF}: open work, "
                   "pending decisions, the next step) and ask the user to start a fresh session.")
    elif not st.get('soft'):
        st['soft'] = True
        msg = f"Memory is about {t // 1000}k tokens: write the handoff ({HANDOFF}) at the next step boundary."
    if msg is not None or st != {} or os.path.exists(sf):
        os.makedirs(STATE, exist_ok=True)
        tmp = sf + '.tmp'
        json.dump(st, open(tmp, 'w'))
        os.replace(tmp, sf)
    if msg:
        print(json.dumps({'hookSpecificOutput': {'hookEventName': 'PostToolUse', 'additionalContext': msg}}))
except SystemExit:
    raise
except Exception:
    pass
sys.exit(0)
