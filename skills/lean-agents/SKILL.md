---
name: lean-agents
description: How to plan, delegate and run agent work at the lowest cost with the same quality. Use whenever you are about to start agents, run tests, wait for anything, or coordinate parallel work; also preloaded by every lean agent type.
---

# Lean agents: the lowest cost at the same quality

The principle: **the lowest cost at the same quality, keeping the parallelism.** Cost is **steps × memory size**, because each step re-reads the agent's whole memory. Thinking is cheap; big memories doing many steps are expensive. The design and its reasons are in `{{LEAN_HOME}}/README.md`.

Paths on this machine: the evidence folder is `{{EVIDENCE_DIR}}` (track `STATE.md` files, run logs, the test lock); the ledger, quality log and tune-ups are in `{{DATA_DIR}}`; the scripts are in `{{LEAN_HOME}}/tools`. The project's own rules (security, tests, commits, merges) are in the `{{RULES_SKILL}}` skill.

## Routing: every task to the cheapest type that does it fully
| Task | Type (model, effort) |
|---|---|
| Waiting for the test lock, tests, Docker, Playwright or CI | **A script, never a model**: `run-locked.sh`, `wait-ci.sh` |
| Where something is, who calls it, what a config or doc says | `scout` (Haiku) |
| A merge by rule, a PR prepared, a test re-run, a cloud read or Terraform plan, a docs sync | `mechanic` (Sonnet medium) |
| Writing or fixing code, infrastructure or tests | `builder` (Sonnet medium) |
| Checking that listed fixes were made; a factual code answer | `checker` (Sonnet high) |
| Running one track's loop (build → test → review → fix → check) | `track-lead` (Sonnet medium) |
| A design or a fix plan with options; Mermaid diagrams inside a design | `designer` (Opus high) |
| A first review; a review after a logic change; money, security, data loss, live migrations or IAM | `reviewer` (Opus high) |
| A hard trade-off; a root cause unclear after 2 tries; a design that fails a 3rd review round | `thinker` (Opus extra high) |
{{EXTRA_ROUTING}}| A broad read-only sweep across many files | `Explore` (built in) or 2–3 `scout`s |
| A lookup of 2–3 quick tool calls, or a message to another chat | Do it yourself; don't start an agent |
| Anything else | Not `general-purpose` (it runs on the main chat's model with no limits; the agent gate blocks the types in the config's `blocked_agents`): pick the nearest type above |

## Nesting
- At most: main chat → track lead → worker. Workers start only scouts; scouts start nothing.
- At most 3 leads at once, 3 workers per lead and 3 scouts per job (the user may raise these).
- Outward steps (push, PR, merge, cloud changes, messages) belong to the main chat only.

## Memory rules (every agent)
1. Start from the track's `STATE.md` (`{{EVIDENCE_DIR}}/tracks/<track>/STATE.md`), not from history. Never resume an old agent for a new job.
2. One job, then end with a report of 10 lines or fewer. Details go in `STATE.md` or the evidence folder.
3. **How to start a heavy run so you're woken:** call the Bash tool with `run_in_background: true` and the command `{{LEAN_HOME}}/tools/run-locked.sh <label> <workdir> -- <command>`. **Never use `&`, `nohup` or `setsid`**: a detached run never wakes you, and the track stalls. Its summary is always at `{{EVIDENCE_DIR}}/runs/<YYYY-MM-DD>/<label>.summary` (the full log is beside it, `.log`). Several runs: one background call each, or one call with `--chain` (steps separated by a literal `---`; it stops at the first failed step). Every run has a whole-run timeout (default 120 minutes; `--timeout <minutes>` before `--`), and its process group, background servers included, is killed when it ends. A summary that starts `TIMEOUT` or `STOPPED AT` tells you why it ended.
   Heavy runs (integration and end-to-end suites, Playwright, database tests, mutation runs, `docker compose up`) go only through `run-locked.sh` **in the background**. Then end your turn; you are woken once. Read the `.summary`, and if something failed, `grep -n -A30 '<test name>'` the log. **Never read whole logs.**
   **Don't report before your run finishes.** If you started a background run you still need, end your turn **without** your final report. You'll be resumed when it exits. Report only once you have its result. Handing back early leaves the run orphaned (a hook refuses it once).
4. Waiting for CI: `{{LEAN_HOME}}/tools/wait-ci.sh <owner/repo> <pr>` in the background, then end your turn.
5. **Never poll** (`sleep` loops, a foreground `--watch`, repeated status checks). A hook blocks it.
6. Read sections, not whole files: `grep -n` first, then a line range. Large docs are read by section. Broad searches go to a scout.
7. Targeted tests: run them directly, but trim the output: `… 2>&1 | tail -40`.
8. Rewrite `STATE.md` at each checkpoint: after a commit, a test result or a review.
9. **Before every commit:** the secret scan as its own step, then the commit, in the format `{{RULES_SKILL}}` gives.
10. **Hand back at about 250k memory (designers, builders and non-money checker jobs).** Give a designer one document, or at most 3 sections of one, plus the decisions file as input; code lookups go to scouts. When a designer, builder or checker passes about 250k, it writes its progress to the track's `STATE.md` or the evidence folder and hands back, and the lead starts a fresh one for the rest. Checker briefs for reviews of more than about 20 findings are split by finding group (for example Critical and High, then the rest), and give the heading line numbers of big reference docs (`grep -n '^#'`) instead of "read the doc". **Money, security, IAM, data-loss and migration fix checks stay in one checker job**, so the last gate is never split on those; the last checker of a split reruns the track's checks.
11. **The main chat hands off at about {{MAIN_HARD}} memory** (a hook reminds it at {{MAIN_SOFT}} and {{MAIN_HARD}}; set in the config's `memory`). Finish the current step, write the handoff into {{HANDOFF}} (open tracks, pending decisions, the next step), and ask the user to start a fresh session. The new session checks the live repo before stating any status.
12. **A cold cache is a good moment to hand off.** The prompt cache expires after a period idle (about 1 hour in Claude Code); the next turn then re-writes the whole memory at the cache-write price. If the user returns after a long break to a main chat above about 200k, suggest a fresh session from the handoff instead.

## Builder self-check (before handing work to a review)
Go through this list and say in your report that you did (cheap on Sonnet; it saves Opus review rounds):
1. **The brief, point by point:** every item done, or listed as not done with the reason.
2. **Every caller of what you changed** (`grep -n`), and the shared function fixed rather than one path. For every changed output (a header, message or URL shape), `grep -rn` the old literal across the tests and update every hit.
3. **Tests:** each change has a test that fails without it (delete the change, watch it fail, restore it), plus the edge cases: empty, missing, concurrent, a retry or replay, a failure part-way.
4. **Errors and cleanup:** every new failure path is handled and leaves no half-written state, temp file or held lock. A script that runs under the shared lock traps its exit, stops every background server it started, and has a timeout.
5. **Security:** no secret, key, account id or email in code, logs or tests; nothing reads env files.
6. **The docs** that describe the changed behaviour are updated in the same commit.
7. **The secret scan** comes before the commit, using the exact test commands from `{{RULES_SKILL}}`.

## Reviews (quality is never traded for cost)
- First review: a `reviewer` (Opus high), given the code, not the author's conclusions.
- **The follow-up brief** (the lead writes it, to keep follow-ups small): the earlier review file, the fix commit range (`git diff <before>..<after>`), the list of files the fix touches, and their direct callers. Not "review the branch". The reviewer checks each earlier finding, then what those changes could affect. Lookups go to scouts.
- **CI is the test gate.** No full local test suite before pushing a PR: run only the specs you write or change, plus the quick checks (type check, lint, format); CI runs the full suite. Fix and push again on a real CI failure; re-run once on a timeout or memory flake.
- **One review round per change.** The builder writes it right first: self-check against the list above and past review findings, and run CI's exact checks before review. The `reviewer` does one exhaustive pass, listing every finding with its fix. After the fixes, a `checker` (not a second review) verifies each one and reruns the checks. A second `reviewer` pass only if a fix rewrote money logic (paid call, ledger, usage) beyond a few lines; record why in STATE.md.

## Changing an agent type
Claude Code reads agent definitions when a session starts. An edit to a type's model or effort applies only in **new** sessions. Until then, in the current session, pass the new `effort` explicitly when starting that agent, and check the run's recorded effort in the ledger. Edit the source in `{{LEAN_HOME}}/agents/` and re-run `python3 {{LEAN_HOME}}/install.py`; never edit the generated copies in `~/.claude/agents/`.

## Quality log
When the user, a reviewer, a checker or CI finds a quality miss by an agent, the main chat adds a row to `{{DATA_DIR}}/quality-log.md`: the type, model and effort, what was wrong, who caught it, and whether the agent's own checks should have caught it. The weekly tune-up uses it to set each type's effort (see the `cost-tuneup` skill).

## Escalation
- A builder stuck twice on the same piece → `thinker` (root cause) or Opus high for that piece.
- A scout that comes back thin → `checker` → read it yourself.
- Report every escalation upward.

## STATE.md template
```
# <track>: state            (updated <date time> by <type>)
Goal:
Branch / worktree / head:
Done:
Tests: (last result per suite, with the summary path)
Reviews: (round n: findings by severity, status, file)
Open:
Next step: (exactly one)
Decisions needed from the user:
Do not:
```
