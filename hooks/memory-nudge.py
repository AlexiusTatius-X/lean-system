#!/usr/bin/env python3
"""PostToolUse hook, main chat only: nudges the main chat to hand off before its memory gets expensive.
Reads only the `usage` numbers of the last assistant entry (tail of the transcript) and of the first one (start of it), never the message content.
Non-blocking (additionalContext, exit 0). Remembers per session what it said, so it does not nag. Fails silent.
It measures growth, not only size. Per session it keeps a baseline: the memory size at the first user message
(the usage of the first assistant entry), set again when the size falls sharply (a compaction).
  - growth since the baseline >= memory.growth_soft (default 250k): hand off, or continue with heavy work in subagents.
  - total >= memory.total_hard (default 500k): the same message, whatever the baseline.
  - total >= growth_soft, growth below it, and the baseline the larger part (the size came from the first message): no
    hand-off, an advisory once.
After the first message, it repeats every memory.main_step (default 50k) of further growth."""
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


def usage_total(e):
    if e.get('isSidechain') or e.get('type') != 'assistant':
        return None
    u = (e.get('message') or {}).get('usage')
    if isinstance(u, dict):
        return sum(int(u.get(k) or 0) for k in ('input_tokens', 'cache_read_input_tokens', 'cache_creation_input_tokens'))
    return None


def first_memory_tokens(path):
    """Memory size at the first user message: the usage of the first main-chat assistant entry."""
    with open(path, 'rb') as fh:
        for n, raw in enumerate(fh):
            if n > 2000:
                return None
            if b'"usage"' not in raw:
                continue
            try:
                v = usage_total(json.loads(raw))
            except Exception:
                continue
            if v is not None:
                return v
    return None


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
    SOFT, HARD, STEP = (int(cfg['memory'][k]) for k in ('growth_soft', 'total_hard', 'main_step'))
    STATE = os.path.join(cfg['data_dir'], 'state', 'memory-nudge')
    HANDOFF = cfg['memory'].get('handoff_file') or "the track's STATE.md"
    sf = os.path.join(STATE, ''.join(c for c in str(sid) if c.isalnum() or c in '-_') + '.json')
    try:
        st = json.load(open(sf))
        if not isinstance(st, dict) or not all(isinstance(st.get(k), int) for k in ('baseline', 'last')):
            st = {}
    except Exception:
        st = {}
    if not st:
        b = first_memory_tokens(tp)
        st = {'baseline': min(t, b) if b is not None else t, 'last': t, 'band': -1, 'advised': False}
    elif t < st['last'] * 0.8:
        # The size fell sharply (compaction): measure growth from here.
        st.update(baseline=t, band=-1, advised=True)  # the size no longer comes from a pasted first message
    st['last'] = t
    growth = t - st['baseline']
    band = max((growth - SOFT) // STEP if growth >= SOFT else -1, (t - HARD) // STEP if t >= HARD else -1)
    msg = None
    if band >= 0:
        if band > st.get('band', -1):
            st['band'] = band
            msg = (f"Memory is about {t // 1000}k tokens ({growth // 1000}k of growth in this session): hand off now "
                   f"(write the handoff in {HANDOFF}: open work, pending decisions, the next step, and ask the user to start a "
                   "fresh session) OR, if the user asks, continue here and do the heavy work in subagents. "
                   "The user saying \"continue here\" is a valid override.")
    elif t >= SOFT and st['baseline'] >= growth and not st.get('advised'):
        st['advised'] = True
        msg = (f"Memory is about {t // 1000}k tokens, mostly from the first message of this session (pasted material), "
               "so no hand-off is needed. Send heavy reading to subagents and do not paste large files again.")
    os.makedirs(STATE, exist_ok=True)
    tmp = sf + '.tmp'
    with open(tmp, 'w') as fh:
        json.dump(st, fh)
    os.replace(tmp, sf)
    if msg:
        print(json.dumps({'hookSpecificOutput': {'hookEventName': 'PostToolUse', 'additionalContext': msg}}))
except SystemExit:
    raise
except Exception:
    pass
sys.exit(0)
