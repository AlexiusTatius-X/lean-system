#!/usr/bin/env python3
"""Settings for the lean system: ~/.claude/lean-config.json (or the file named by $LEAN_CONFIG), laid over DEFAULTS.

Python:  sys.path.insert(0, <repo>/tools); import lean_config; cfg = lean_config.load()
Shell:   python3 -I <repo>/tools/lean_config.py get <key>[.<subkey>]   (a list prints one item per line)
"""
import datetime as dt, json, os, sys

LEAN_HOME = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))

DEFAULTS = {
    'data_dir': '~/.claude/lean-data',
    'evidence_dir': '',
    'timezone': '',
    'rules_skill': 'project-rules',
    'extra_agents_dir': '',
    'extra_skills_dir': '',
    'path_prepend': [],
    'docker': {'start': '', 'stop': '', 'needs_pattern': '(compose|testcontainers|playwright|docker|test:int|e2e)'},
    'heavy_patterns': [r'npm run test:(int|e2e|playwright)\b', r'\bplaywright test\b', r'\bdocker[ -]compose (.* )?up\b'],
    'ci_repos': [],
    'branches': {'squash_only': [], 'protected': ['main', 'master']},
    'deploy_guard': None,
    'memory': {'growth_soft': 250000, 'total_hard': 500000, 'main_step': 50000, 'handoff_file': "the track's STATE.md"},
}


def config_path():
    return os.path.expanduser(os.environ.get('LEAN_CONFIG') or '~/.claude/lean-config.json')


def load():
    cfg = json.loads(json.dumps(DEFAULTS))
    try:
        with open(config_path()) as fh:
            user = json.load(fh)
    except FileNotFoundError:
        user = {}
    for k, v in user.items():
        if k.startswith('_'):
            continue
        if isinstance(v, dict) and isinstance(cfg.get(k), dict):
            cfg[k].update({a: b for a, b in v.items() if not a.startswith('_')})
        else:
            cfg[k] = v
    mem = user.get('memory') if isinstance(user.get('memory'), dict) else {}
    # Older configs set main_soft / main_hard (a total-size reminder and hand-off point). Keep a custom value working.
    if 'growth_soft' not in mem:
        old = mem.get('main_hard', mem.get('main_soft'))
        if isinstance(old, int) and old > 0:
            cfg['memory']['growth_soft'] = old
    if 'total_hard' not in mem:
        cfg['memory']['total_hard'] = max(int(cfg['memory']['total_hard']), int(cfg['memory']['growth_soft']))
    cfg['data_dir'] = os.path.expanduser(cfg['data_dir'])
    cfg['evidence_dir'] = os.path.expanduser(cfg['evidence_dir'] or os.path.join(cfg['data_dir'], 'evidence'))
    cfg['extra_agents_dir'] = os.path.expanduser(cfg['extra_agents_dir']) if cfg['extra_agents_dir'] else ''
    cfg['path_prepend'] = [os.path.expanduser(p) for p in cfg['path_prepend']]
    cfg['lean_home'] = LEAN_HOME
    return cfg


def legacy_memory_keys():
    """The old memory keys (main_soft, main_hard) that the user's config still sets."""
    try:
        with open(config_path()) as fh:
            mem = (json.load(fh) or {}).get('memory')
    except Exception:
        return []
    return [k for k in ('main_soft', 'main_hard') if isinstance(mem, dict) and k in mem]


def tz(cfg):
    if cfg.get('timezone'):
        from zoneinfo import ZoneInfo
        return ZoneInfo(cfg['timezone'])
    return dt.datetime.now().astimezone().tzinfo


def get(cfg, key):
    v = cfg
    for part in key.split('.'):
        v = v.get(part) if isinstance(v, dict) else None
    return v


if __name__ == '__main__':
    if len(sys.argv) == 3 and sys.argv[1] == 'get':
        v = get(load(), sys.argv[2])
        if isinstance(v, list):
            print('\n'.join(str(x) for x in v))
        elif v is not None:
            print(v if not isinstance(v, (dict, bool)) else json.dumps(v))
    elif len(sys.argv) == 2 and sys.argv[1] == 'yesterday':
        c = load()
        print((dt.datetime.now(tz(c)).date() - dt.timedelta(days=1)).isoformat())
    else:
        print(__doc__.strip(), file=sys.stderr)
        sys.exit(64)
