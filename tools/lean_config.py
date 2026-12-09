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
    'memory': {'main_soft': 280000, 'main_hard': 300000, 'main_step': 50000, 'handoff_file': "the track's STATE.md"},
    'enabled_roots': [],
    'blocked_agents': ['general-purpose'],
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
    cfg['data_dir'] = os.path.expanduser(cfg['data_dir'])
    cfg['evidence_dir'] = os.path.expanduser(cfg['evidence_dir'] or os.path.join(cfg['data_dir'], 'evidence'))
    cfg['extra_agents_dir'] = os.path.expanduser(cfg['extra_agents_dir']) if cfg['extra_agents_dir'] else ''
    cfg['path_prepend'] = [os.path.expanduser(p) for p in cfg['path_prepend']]
    cfg['enabled_roots'] = [os.path.realpath(os.path.expanduser(p)) for p in cfg['enabled_roots']]
    cfg['lean_home'] = LEAN_HOME
    return cfg


def in_scope(cfg, cwd):
    """True if the hooks should act for a session in cwd: enabled_roots is empty, or cwd is inside one of them."""
    roots = cfg.get('enabled_roots') or []
    if not roots:
        return True
    if not cwd:
        return False
    c = os.path.realpath(os.path.expanduser(cwd))
    return any(c == r or c.startswith(r.rstrip(os.sep) + os.sep) for r in roots)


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
    elif len(sys.argv) == 2 and sys.argv[1] == 'inscope':
        # Reads a hook's JSON input on stdin; exit 0 if its cwd is in scope, 1 if not.
        try:
            cwd = json.load(sys.stdin).get('cwd')
        except Exception:
            cwd = os.getcwd()
        sys.exit(0 if in_scope(load(), cwd or os.getcwd()) else 1)
    elif len(sys.argv) == 2 and sys.argv[1] == 'yesterday':
        c = load()
        print((dt.datetime.now(tz(c)).date() - dt.timedelta(days=1)).isoformat())
    else:
        print(__doc__.strip(), file=sys.stderr)
        sys.exit(64)
