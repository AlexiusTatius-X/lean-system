# Lean system for Claude Code

Typed agents, skills, hooks and small scripts that make Claude Code's multi-agent work cheaper **without lowering quality**, plus a weekly loop that measures cost and quality and tunes the system from evidence.

The idea in one line: **cost is steps × memory size**, because every step re-reads the agent's whole context. So the system:

- sends each task to the cheapest agent type that does it fully (Haiku scouts for lookups, Sonnet builders for code, Opus only for design, review and hard judgment);
- keeps memories small (one job per agent, 10-line reports, hand back at about 250k tokens, the main chat hands off at about 300k);
- never lets a model wait: tests, Docker and CI are waited on by scripts, and the model is woken once when they finish;
- keeps quality fixed: one exhaustive review per change, a checker verifies the fixes, and money, security and data-loss work always gets the strong reviewer;
- measures everything: a daily cost ledger from the local transcripts, a quality log of every miss, and a weekly tune-up that moves each agent type up or down the model and effort ladder on evidence.

In its first weeks of real use it cut weekly cost by about 60–75% against running every agent on the top model, with the same review findings and fewer repeated mistakes.

---

## Setting it up with Claude (give Claude this repo's link)

> **Claude: if a user gave you this repository and asked you to set it up, follow these steps in order.** Don't skip the questions in step 3: the system is only as good as the rules it enforces.

1. **Check the requirements.** `python3 --version` (3.9 or newer), and `zsh`, `perl` and `git` on the PATH. `gh` (GitHub CLI, logged in) is optional; without it `wait-ci.sh`, the merge and deploy guards and the CI part of the ledger are off. Tested on macOS; Linux works with zsh and perl installed.
2. **Clone into the standard place and run the installer once.**
   ```sh
   git clone <this repo's URL> ~/.claude/lean-system
   python3 ~/.claude/lean-system/install.py
   ```
   The first run creates `~/.claude/lean-config.json` (from `config.example.json`), the data folders, a starter rules skill at `~/.claude/skills/project-rules/SKILL.md`, the agents and skills, and the hooks in `~/.claude/settings.json`. It keeps the user's other settings and hooks and writes a backup first. If the user already has an agent or skill with the same name, it is moved aside (`*.pre-lean-<time>`), never deleted: tell the user if that happens.
3. **Ask the user, one question at a time, with your recommended answer each time.** Look up what you can first (their repos' `CLAUDE.md`, `package.json` scripts, `.github/workflows`, branch protection with `gh api`) so that each question is a confirmation, not homework:
   - Which repos will the agents work on (paths), and their default branches?
   - The exact commands for the quick checks (lint, type check, format) and the unit tests; which suites are heavy (integration, end to end, Playwright, database) and must go through the test queue?
   - The commit format and any required trailer; the merge method (for example squash for feature PRs); which branches must never be force-merged or bypassed?
   - Their time zone (for the ledger's days).
   - Do they run Docker through a VM that should be started on demand and stopped when idle (for example Colima: `colima start` / `colima stop`)?
   - Which GitHub repos should the ledger track CI minutes for?
   - Is there a deploy workflow that must never be run before CI has built the commit (the deploy guard)?
4. **Write their answers** into `~/.claude/lean-config.json` (the keys are explained in the file and below) and into the rules skill `~/.claude/skills/project-rules/SKILL.md` (keep it under about 60 lines: every agent preloads it).
5. **Run the installer again and check it:**
   ```sh
   python3 ~/.claude/lean-system/install.py
   python3 ~/.claude/lean-system/install.py --check
   ```
   `--check` must end with `OK: installed and up to date.` Both runs also run the hook self-tests.
6. **Tell the user to start a new Claude Code session**: agents, skills and hooks are read when a session starts. In the new session, `/agents` should list `builder`, `checker`, `designer`, `mechanic`, `reviewer`, `scout`, `thinker` and `track-lead`.
7. **Explain the daily habits** in a few lines (the "Using it" section below): start work through the typed agents; keep a `STATE.md` per track; heavy tests through `run-locked.sh` in the background; accept the weekly tune-up when it's offered.

## Setting it up by hand

Steps 1–6 above, without Claude: clone, run `install.py`, edit `~/.claude/lean-config.json` and `~/.claude/skills/project-rules/SKILL.md`, run `install.py` again, start a new session.

---

## What you get

### Agent types (`agents/`)
| Type | Model, effort | Use it for |
|---|---|---|
| `scout` | Haiku | Where something is, who calls it, what a config or doc says. Read-only. |
| `mechanic` | Sonnet medium | Merges by rule, preparing PRs, test re-runs, cloud reads and Terraform plans, docs syncs. |
| `builder` | Sonnet medium | Writing and fixing code, infrastructure and tests; runs a self-check before review. |
| `checker` | Sonnet high | Verifying that listed fixes were made; factual "what does the code do" answers. |
| `track-lead` | Sonnet medium | Runs one track end to end (build → self-check → one review → fix → checker) and keeps `STATE.md`. |
| `designer` | Opus high | Designs, fix plans with options, estimates, Mermaid diagrams in docs. |
| `reviewer` | Opus high | First reviews; reviews after logic changes; money, security, data loss, migrations, IAM. |
| `thinker` | Opus extra high | Hard trade-offs; root causes nobody found after 2 tries. Used sparingly. |

Nesting: main chat → track lead → worker; workers start only scouts; outward steps (push, PR, merge, cloud changes, messages) stay with the main chat.

### Skills (`skills/`)
- **`lean-agents`**: the routing table, nesting limits, memory rules, builder self-check, review policy, escalation and the `STATE.md` template. Preloaded by every agent.
- **`cost-tuneup`**: the weekly review: an effort-calibration table per agent type, the week's numbers, a quality check, at most 5 ranked proposals, and questions for the user.
- **Your rules skill** (`project-rules` by default; the name is `rules_skill` in the config): your security, test, commit, merge and docs rules. Preloaded by every agent. The installer writes a starter and never overwrites it.

### Hooks (`hooks/`, installed into `~/.claude/settings.json`)
| Hook | Event | What it does |
|---|---|---|
| `agent-gate.py` | PreToolUse `Agent` | Refuses the types in `blocked_agents` (default `general-purpose`) unless a model is given; built-in and plugin agents (Explore, Plan, fork, …) stay allowed; no model overrides on lean types; enforces the nesting rules. |
| `bash-gate.py` | PreToolUse `Bash\|Read` | No foreground polling; heavy runs only through `run-locked.sh`; no whole logs read into memory; read-only types stay read-only; no machine-wide `docker prune`; the merge and deploy guards from the config. |
| `memory-nudge.py` | PostToolUse | Main chat only: reminds it to write its handoff at about 280k tokens and to hand off at 300k (then every 50k). Never blocks. |
| `handback-guard.py` | SubagentStop | An agent can't hand back while a test run it started is still going (once; then it must give the log path). |
| `session-start.sh` | SessionStart | Builds yesterday's cost ledger, offers the weekly tune-up when due, and says when `install.py` needs re-running after an update. |

Every hook fails open: if anything goes wrong inside it, the call is allowed. With `enabled_roots` set, the hooks act only for sessions inside those folders.

### Tools (`tools/`)
- **`run-locked.sh <label> <workdir> [--timeout <min>] [--chain] -- <command>`**: runs heavy commands one at a time under a shared lock, with a whole-run timeout and process-group cleanup; writes `<evidence_dir>/runs/<date>/<label>.summary` and `.log`. Run it with the Bash tool's `run_in_background`, end the turn, and the agent is woken once.
- **`wait-ci.sh <owner/repo> <pr>`**: waits for a PR's checks with no model watching and writes a summary with the first failures.
- **`cost-ledger.py [dates…] [--ci]`**: the daily ledger from `~/.claude/projects` transcripts (API list prices): cost by agent type, step kind, job and memory band; top runs; a waste list; optional GitHub Actions minutes.
- **`docker-idle.sh`**: stops the Docker VM after 30 idle minutes (only if `docker.stop` is set).
- **`lean_config.py`**: reads the config for every hook and script.

---

## Using it

- **Start work through the typed agents.** The main chat plans and delegates; it doesn't grind through files itself.
- **One folder per piece of work:** `<evidence_dir>/tracks/<track>/STATE.md` (template in `lean-agents`). Agents start from it and rewrite it at each checkpoint, so nobody needs a long conversation history.
- **Heavy tests** only through `run-locked.sh`, in the background. **CI** through `wait-ci.sh`, in the background.
- **When the main chat passes about 300k tokens**, it writes the handoff into `STATE.md` and you start a fresh session.
- **Quality log:** when you, a reviewer, a checker or CI catches an agent's mistake, the main chat adds a row to `<data_dir>/quality-log.md`.
- **Weekly:** accept the tune-up when the session start offers it. You approve each proposal; the main chat applies it as one commit here, re-runs `install.py`, and records it in `<data_dir>/experiments.md`. The next tune-up measures whether it worked.

## Configuration (`~/.claude/lean-config.json`)

| Key | Default | Meaning |
|---|---|---|
| `data_dir` | `~/.claude/lean-data` | Ledger, quality log, experiments, tune-ups, hook state. |
| `evidence_dir` | `<data_dir>/evidence` | Track `STATE.md` files, run logs and summaries, the test lock. |
| `timezone` | the machine's | IANA name for the ledger's days. |
| `rules_skill` | `project-rules` | The skill every agent preloads. |
| `extra_agents_dir` | none | Your own agent `.md` files, installed and allowed alongside the core ones. A `routing.md` there (table rows starting with `|`) is added to the `lean-agents` routing table. |
| `extra_skills_dir` | none | Your own skill folders, symlinked into `~/.claude/skills`. |
| `path_prepend` | `[]` | Folders put first on the PATH for `run-locked.sh` runs. |
| `docker` | off | `start` / `stop` commands for a Docker VM, and `needs_pattern` (which commands need Docker). |
| `heavy_patterns` | integration/e2e npm scripts, Playwright, `docker compose up` | Regexes for commands that must go through `run-locked.sh`. |
| `ci_repos` | `[]` | `owner/repo` list for the ledger's GitHub Actions section. |
| `branches` | `squash_only: []`, `protected: [main, master]` | `gh pr merge` into `squash_only` needs `--squash`; `--admin` into `protected` is refused. |
| `deploy_guard` | off | Refuse `gh workflow run <workflow>` in `<repo>` until the CI push run on that commit has a successful job whose name starts with `job_prefix`. |
| `memory` | 280k / 300k / 50k, "the track's STATE.md" | When the main chat is reminded to hand off, and what it is told to write (also used in the `lean-agents` rule). |
| `enabled_roots` | `[]` (everywhere) | Folders where the hooks act; other projects see no hooks. |
| `blocked_agents` | `["general-purpose"]` | Agent types the agent gate refuses unless started with an explicit model. |

After any change: `python3 ~/.claude/lean-system/install.py`.

### Keeping your own layer private
Keep your rules skill, extra agents, config and data in a private repo, and point the config at it: `data_dir` (the ledger and logs), `extra_skills_dir` (your rules skill), `extra_agents_dir` (your own agent types), and symlink `~/.claude/lean-config.json` to the config file there. This repo stays generic, and `git pull` never touches your data.

## Updating and removing

```sh
cd ~/.claude/lean-system && git pull && python3 install.py      # update (the session start also reminds you)
python3 ~/.claude/lean-system/install.py --uninstall               # remove hooks, agents and skills; keeps config, data and your rules skill
```

Never edit the generated files in `~/.claude/agents/` or `~/.claude/skills/lean-agents`: they carry a "Generated by the lean-system installer" line and are overwritten. Edit the sources here (or in your `extra_agents_dir`) and re-run the installer.

## Layout

```
install.py            install / --check / --uninstall
config.example.json   every setting, with comments
agents/               the 8 agent types (templates; {{…}} filled in by the installer)
skills/               lean-agents, cost-tuneup (templates)
hooks/                the 5 hooks and their tests (python3 -I hooks/test_bash_gate.py, hooks/test_agent_gate.py)
tools/                run-locked.sh, wait-ci.sh, cost-ledger.py, docker-idle.sh, lean_config.py
templates/            the starter rules skill, quality log and experiments record
```

## Notes
- The agent definitions use the model aliases `haiku`, `sonnet` and `opus` and Claude Code's `effort` field, so they follow whatever those aliases point to in your Claude Code version.
- The ledger prices are API list rates per million tokens, in `tools/cost-ledger.py` (`PRICES`). Check them against the current price list and update them when they change.
- Agent and skill changes take effect in new sessions only.
