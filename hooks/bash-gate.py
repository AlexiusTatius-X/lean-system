#!/usr/bin/env python3
"""PreToolUse hook on Bash and Read: no polling, heavy runs only through run-locked.sh, no whole logs into memory,
read-only agent types stay read-only, and outward guards from the config: squash-only merges into branches.squash_only,
no --admin into branches.protected, and (deploy_guard) no deploy workflow dispatch before CI's image job succeeded on
the commit. Fails open: on any error (a gh lookup that fails included) it allows the call. A lookup that succeeds and
finds nothing is a refusal."""
import json, os, re, shlex, subprocess, sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), 'tools'))
try:
    import lean_config
    CFG = lean_config.load()
except Exception:
    sys.exit(0)  # fail open on a broken config
TOOLS = os.path.join(CFG['lean_home'], 'tools')
RUN = os.path.join(TOOLS, 'run-locked.sh')
HEAVY = list(CFG['heavy_patterns'])
POLL = [r'\bsleep\s+(\d+)', r'\buntil\b[^\n]*;\s*do\b', r'\bwhile\b[^\n]*\bsleep\b', r'--watch\b']
READ_ONLY = {'scout'}
PRUNE = r'\bdocker\s+(?:(?:system|builder|image|volume|container|network)\s+prune|buildx\s+prune)\b'
NO_GIT_WRITES = {'scout', 'reviewer', 'checker', 'thinker'}


def deny(reason):
    print(json.dumps({'hookSpecificOutput': {'hookEventName': 'PreToolUse', 'permissionDecision': 'deny',
                                             'permissionDecisionReason': reason}}))
    sys.exit(0)

GUARD = CFG.get('deploy_guard') or {}
SQUASH_ONLY = tuple(CFG['branches'].get('squash_only') or ())
PROTECTED = tuple(CFG['branches'].get('protected') or ())


def gh(args, cwd=None):
    """Run gh (path overridable with LEAN_GH for tests); returns stdout, or None on any failure."""
    try:
        r = subprocess.run([os.environ.get('LEAN_GH', 'gh')] + args, capture_output=True, text=True, timeout=6, cwd=cwd or None)
        return r.stdout if r.returncode == 0 else None
    except Exception:
        return None


def split_segments(cmd):
    return [x for x in re.split(r'&&|\|\||;|\n|\|', cmd) if x.strip()]


def repo_flag(toks):
    for i, t in enumerate(toks):
        if t in ('-R', '--repo') and i + 1 < len(toks):
            return toks[i + 1]
        if t.startswith('--repo='):
            return t[7:]
    return None


def check_merge(toks, cwd):
    """toks: the words after `gh pr merge`."""
    flags = {t for t in toks if t.startswith('-')}
    squash = bool(flags & {'--squash', '-s'}) or any(re.fullmatch(r'-[a-zA-Z]*s[a-zA-Z]*', t) for t in toks)
    admin = '--admin' in flags
    if (squash or not SQUASH_ONLY) and not admin:
        return
    skip = {'-R', '--repo', '-t', '--subject', '-b', '--body', '-F', '--body-file', '-A', '--author-email', '--match-head-commit'}
    pr, i = None, 0
    while i < len(toks):
        if toks[i] in skip:
            i += 2
            continue
        if not toks[i].startswith('-'):
            pr = toks[i]
            break
        i += 1
    view = ['pr', 'view'] + ([pr] if pr else []) + ['--json', 'baseRefName,headRefName']
    repo = repo_flag(toks)
    if repo:
        view += ['-R', repo]
    out = gh(view, cwd)
    try:
        info = json.loads(out)
        base, head = info['baseRefName'], info['headRefName']
    except Exception:
        base = head = None
    if base in PROTECTED and admin:
        deny(f"Refused: gh pr merge --admin into {base}. Never bypass branch protection on {', '.join(PROTECTED)}; wait for the user's own GitHub approval, then merge without --admin.")
    if admin and base is None:
        deny(f"Refused: gh pr merge --admin and the PR's base branch could not be looked up, so it could be a protected branch ({', '.join(PROTECTED)}). Run without --admin.")
    if base in SQUASH_ONLY and not squash and head not in PROTECTED:
        deny(f"Refused: a feature PR into {base} is merged with --squash (branches.squash_only in the lean config). Use: gh pr merge {pr or '<n>'} --squash. "
             f"Only promotions from {base} into a protected branch, or syncs back from one, use --merge.")


def check_deploy(toks, cwd):
    """toks: the words after `gh workflow run`. Only deploy_guard's workflow in deploy_guard's repo."""
    if not GUARD.get('repo'):
        return
    wf = GUARD.get('workflow', 'deploy.yml')
    if not toks or os.path.basename(toks[0]).lower() not in (wf.lower(), wf.lower().rsplit('.', 1)[0]):
        return
    repo = repo_flag(toks)
    if not repo:
        out = gh(['repo', 'view', '--json', 'nameWithOwner', '-q', '.nameWithOwner'], cwd)
        repo = out.strip() if out else None
    if repo != GUARD['repo']:
        return
    ref, commit = GUARD.get('default_ref', 'main'), ''
    for i, t in enumerate(toks):
        if t in ('--ref', '-r') and i + 1 < len(toks):
            ref = toks[i + 1]
        elif t.startswith('--ref='):
            ref = t[6:]
        field = toks[i + 1] if t in ('-f', '-F', '--field', '--raw-field') and i + 1 < len(toks) else (t.split('=', 1)[1] if t.startswith('--field=') else None)
        if field and field.startswith('commit='):
            commit = field[7:]
    sha = gh(['api', f'repos/{repo}/commits/{commit or ref}', '--jq', '.sha'], cwd)
    sha = sha.strip() if sha else ''
    if not re.fullmatch(r'[0-9a-f]{40}', sha):
        return
    runs = gh(['api', f'repos/{repo}/actions/runs?head_sha={sha}&event=push&per_page=50'], cwd)
    if runs is None:
        return
    try:
        ids = [r['id'] for r in json.loads(runs)['workflow_runs'] if r.get('path') == '.github/workflows/' + GUARD.get('ci_workflow', 'ci.yml')]
    except Exception:
        return
    for rid in ids:
        jobs = gh(['api', f'repos/{repo}/actions/runs/{rid}/jobs?per_page=100'], cwd)
        if jobs is None:
            return
        try:
            if any(j.get('name', '').startswith(GUARD.get('job_prefix', 'Images')) and j.get('conclusion') == 'success' for j in json.loads(jobs)['jobs']):
                return
        except Exception:
            return
    deny(f"Refused: no successful CI '{GUARD.get('job_prefix', 'Images')}' job found for {sha[:8]} (the commit to deploy from {ref}). "
         f"Wait for that push run's job, then dispatch. Check: gh run list -R {repo} -w {GUARD.get('ci_workflow', 'ci.yml')} --commit {sha[:8]}")


def record_run(agent_id, cmd):
    """Remember which subagent started which run-locked label, for hooks/handback-guard.py."""
    try:
        m = re.search(r'run-locked\.sh\s+(\S+)', cmd)
        if not m:
            return
        d = os.path.join(CFG['data_dir'], 'state', 'runs')
        os.makedirs(d, exist_ok=True)
        safe = ''.join(c for c in str(agent_id) if c.isalnum() or c in '-_')
        with open(os.path.join(d, safe + '.labels'), 'a') as fh:
            fh.write(m.group(1).strip('\'"') + '\n')
    except Exception:
        pass


def lines(path):
    try:
        with open(os.path.expanduser(path), 'rb') as fh:
            return sum(1 for _ in fh)
    except Exception:
        return 0


try:
    data = json.load(sys.stdin)
    tool, ti, who = data.get('tool_name'), data.get('tool_input') or {}, data.get('agent_type')
    if not lean_config.in_scope(CFG, data.get('cwd')):
        sys.exit(0)
    if tool == 'Read':
        p = ti.get('file_path', '')
        if p.endswith('.log') and not ti.get('limit') and lines(p) > 200:
            deny(f"{os.path.basename(p)} has {lines(p)} lines. Read its .summary, or grep the failing test: grep -n -A30 '<test name>' {p}")
        sys.exit(0)
    if tool != 'Bash':
        sys.exit(0)
    cmd = ti.get('command', '')
    if re.search(PRUNE, cmd):
        deny("Machine-wide prune deletes every project's Docker cache on this machine. Remove only your own "
             "containers/images by name or label, or report low disk to the main chat.")
    cwd = data.get('cwd')
    if data.get('agent_id') and 'run-locked.sh' in cmd:
        record_run(data['agent_id'], cmd)
    for seg in split_segments(cmd):
        try:
            w = shlex.split(seg)
        except ValueError:
            continue
        for j in range(len(w) - 2):
            if w[j] == 'gh' and w[j + 1] == 'pr' and w[j + 2] == 'merge':
                check_merge(w[j + 3:], cwd)
            elif w[j] == 'gh' and w[j + 1] == 'workflow' and w[j + 2] == 'run':
                check_deploy(w[j + 3:], cwd)
    bg = bool(ti.get('run_in_background'))
    if not bg:
        for pat in POLL:
            m = re.search(pat, cmd)
            if m and not (pat.startswith(r'\bsleep') and int(m.group(1)) <= 5):
                deny("Don't wait in the foreground: every check re-reads your whole memory. Start the wait in the background "
                     f"(run_in_background), e.g. {RUN} or {TOOLS}/wait-ci.sh <repo> <pr>, then end your turn; you'll be woken once.")
    if 'run-locked.sh' not in cmd and not os.environ.get('LEAN_LOCKED'):
        for pat in HEAVY:
            if re.search(pat, cmd):
                deny(f"Heavy runs go through the queue, one at a time, with the log kept in a file: "
                     f"{RUN} <label> <workdir> -- <command>, in the background. Then end your turn and read the .summary when woken.")
    m = re.search(r'\b(cat|less|more)\s+([^\s|;&]+\.log)\b', cmd)
    if m and lines(m.group(2)) > 200:
        deny(f"Don't print a whole log into memory ({lines(m.group(2))} lines). Read the .summary, or grep -n -A30 '<test name>' {m.group(2)}")
    if who in READ_ONLY and re.search(r'(\bsed\s+-i\b|\bperl\s+-i\b|\btee\b|\brm\s|\bmv\s|>\s*[^&/\s]|git (commit|push|merge|reset|checkout|rebase|add)\b)', cmd):
        deny("Scouts are read-only. Report the answer instead of changing anything.")
    if who in NO_GIT_WRITES and re.search(r'\bgit (commit|push|merge|reset|rebase|checkout\s+--)\b|\bsed\s+-i\b', cmd):
        deny(f"A {who} doesn't change the repo. Report the finding; a builder or mechanic makes the change.")
except SystemExit:
    raise
except Exception:
    pass
sys.exit(0)
