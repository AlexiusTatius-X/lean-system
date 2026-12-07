---
name: {{RULES_SKILL}}
description: This machine's standing rules for the repos the lean agents work on: security, tests, commits, merges and docs. Preloaded by every lean agent; read it before touching the repos.
---

# Project rules

<!-- Starter file written by the lean-system installer. Fill it in with your own rules: every lean agent
     preloads it, so keep it short (under about 60 lines). The installer never overwrites it. -->

**The repos:** (path, default branch, what each one is)
- `~/code/my-app`, branch `main`.

## Security
- Never open, print or commit env files, credentials or keys (`.env*`, `~/.aws`, `~/.ssh`, cloud key files).
- Before every commit or push, run a secret scan as its own step and read its result: word-boundary regexes for key, token and secret shapes, cloud account ids and emails.

## Tests
- The exact commands for the quick checks (type check, lint, format) and the unit tests:
  - `npm run lint && npm run typecheck`
  - `npx jest <path>`
- Heavy suites (integration, end to end, Playwright) only through `run-locked.sh` (see `lean-agents`).

## Git, merges, migrations
- Commit author and message format: (e.g. Conventional Commits; any trailer you require).
- Merge method: (e.g. squash feature PRs; merge commits only for release promotions).
- Never bypass branch protection.
- Migrations: (the tool and the rule).

## Docs
- Which docs must change with the code, and where they live.
