# Agent Instructions

## Role

Graphify gives agents read-only relationship context across repositories. Its recommendations are candidates, not approvals; it may not approve or execute actions. The CNS API (`cns_api/`, `cns_store/`) may write Graphify-owned relationship memory only through its approved, API-key-guarded lanes; read `docs/specs/2026-06-29 - Graphify Function Boundary And Speed Doctrine.md` before CNS API, store or speed work. Role history, including the 2026-07-08 architectural convergence: `docs/2026-12-01-cns-role.md` (the active plan wins on conflict).

## Normal Startup

For ordinary scoped work: run `git status --short`, read this file, use `docs/context-map.md` when routing is unclear, inspect only the files, errors, or docs the task needs, and run targeted validation after the change.

After clearing, compaction, or handoff, restart from `AGENT_QUICKSTART.md`. Do not turn `START_HERE.md`, pathway docs, governance standards, Graphify, plugins, MCP servers, or provider tools into an automatic startup chain for every small edit.

## Governance Triggers

Before making material or risk-triggering code or configuration changes in this repository:

1. read `START_HERE.md` and the active plan it names (for CNS API, store or speed work, `docs/2026-06-29 - Graphify Quantum Speed Execution Plan.md`)
2. review `docs/standards/README.md`, `docs/standards/engineering-governance-by-use-case.md` (control guidance only), `docs/policy/durable-development-engineering-policy.md`, and `docs/standards/ship-ready-engineering-standard.md`
3. run `bash scripts/governance-preflight.sh` (Git Bash on Windows) and review `project-control.yaml`, noting open exceptions relevant to the work
4. capture a timestamp with offset (`date -Iseconds` in bash, `Get-Date -Format o` in PowerShell)
5. proceed only after the project passes preflight or any gaps are explicitly accepted

Risk-triggering work includes production, deployment, authentication, authorization, payments, secrets, sensitive data, database migrations, customer communications, external side effects, infrastructure or provider settings, destructive actions, autonomous tool use, risk classification, governance policy changes, or release readiness.

## Working Rules

- Follow the repository standards. Prefer small diffs; do not move or rename core files unless asked; update docs in the same task as behavior changes.
- For any cockpit screen or style change, follow `docs/2026-12-07-cockpit-design-guide.md`: use the tokens in `frontend/src/tokens.css`, check the screen in a browser, and update the guide's screen table.
- Confirm the work matches the project's `use_case.primary` classification. Build the smallest useful thing in the safest durable way; Definition of Shipped is a separate evidence gate.
- Use `docs/standards/context-hygiene-standard.md` for long sessions, scoped reads, compaction, and handoffs. Keep always-on checks short; trigger heavy governance, Graphify, plugin, MCP, and release checks by task risk or scope.
- Do not silently skip required documentation or controls; record justified deviations as exceptions. Reassess governance when risk, autonomy, data sensitivity, or money movement changes.
- Work in chunks with one objective, clear files, validation, and handoff notes. Give each a target label: `Draft complete`, `Task complete`, `Integration complete`, `Release ready`, or `Blocked`, and report one only when evidence supports it. Project completion is a human decision.
- Stop when the chunk's definition of done or stop condition is met, or when repeated attempts stop producing new evidence.
- Timestamp material work, decisions, validation, and handoffs. Update the active plan when its status or next chunk changes, keeping its existing heading format.

## Fundamentals-First AI Coding

Build fundamentals-first software. AI speed does not make bad code cheap.

Before meaningful coding, reach shared understanding. Use consistent domain language. Prefer deep modules with simple interfaces over shallow pass-through layers.

Let feedback loops set the pace: types, tests, linting, runtime checks, and user-visible validation.

Design interfaces deliberately, then implement in small vertical slices.

Avoid flimsy pass-through layers, generic helpers, premature abstractions, swallowed errors, untyped blobs, duplicated business rules, hidden production assumptions, and fake validation claims.

When you see weak design, flag it and propose the smallest safe improvement instead of rewriting the project.

Every change should make the next correct change easier.

## Context Hygiene

Operate with strict context hygiene. Keep active context minimal, relevant, current, and recoverable.

Work in clear phases. Summarize at phase boundaries. Compact or reset before quality degrades. Re-state critical constraints after compaction.

Narrow file scope before reading. Prefer targeted diffs and specific files over whole-repo exploration.

Treat tokens as a budget, but do not skip required governance, security, architecture, or task-critical reading.

The repository remembers. Agents rent context. Keep work packets, scout summaries, validation, and handoffs durable enough that the next agent does not need the chat thread.

Keep read-only scout outputs summary-only.

## Graphify Policy

Graphify is an optional orientation tool, never a startup step. Each repository has its own graph in `graphify-out/` (git-ignored), built with the version pinned in `backend/requirements.txt`. There is no workspace or global graph; for cross-repo questions, query each repository's graph in turn.

- Default to plain search and reading (Grep, Glob, Read) for codebase questions, including cross-repo and structural ones. `graphify query`, `graphify path` and `graphify explain` are optional for broad architecture questions: the Chunk 8 measurement found they cost more tokens than plain search, with no accuracy gain.
- After code changes run `graphify update . --no-cluster` (installed git hooks also rebuild after each commit); add `--force` after deleting code or changing the Graphify version.
- New repository: `graphify update .`, then optionally `graphify hook install` (review the `.gitattributes` line it adds).
- Full semantic graphs (`/graphify <repo>` in Claude Code) spend model tokens: run one deliberately after a major change, never to answer a question, at session start, or after a context clear.
- Do not index, print, summarize, or commit secrets or environment files.
