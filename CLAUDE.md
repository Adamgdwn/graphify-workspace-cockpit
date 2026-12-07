# Claude project instructions

For ordinary scoped work, start with `git status --short`, this file, and the specific files or errors relevant to the task. Read `./START_HERE.md` and `./AI_BOOTSTRAP.md` for material or risk-triggering implementation work, unclear scope, handoffs, or changes that affect the active plan. Use `./docs/context-map.md` when deciding which docs, standards, or source areas to load. Use `./docs/standards/README.md` as the standards map for coding and release work. Use `./docs/standards/engineering-governance-by-use-case.md` for control guidance only; do not override the selected `risk_tier` or `governance_level`. Review `./docs/policy/durable-development-engineering-policy.md` before meaningful implementation work. Review `./docs/standards/ship-ready-engineering-standard.md` before declaring meaningful work complete. Use `./docs/standards/context-hygiene-standard.md` for long sessions, scoped repository reads, compaction, and handoffs. Use lean startup: keep always-on checks short, and trigger heavy governance, Graphify, plugin, MCP, and release checks by task risk or scope. Use bounded completion labels: `Draft complete`, `Task complete`, `Integration complete`, `Release ready`, or `Blocked`; Project completion is a human decision. Stop when the current chunk's definition of done is met, when its stop condition is reached, or when repeated attempts stop producing new evidence. Build the smallest useful thing in the safest durable way, and do not treat "works locally" as complete.

Additional rules:
- Do not move or rename core files unless explicitly asked.
- For any cockpit screen or style change, follow `docs/2026-12-07-cockpit-design-guide.md` (the same rule as in `AGENTS.md`).
- Prefer small diffs over large rewrites.
- When changing behavior, update docs in the same task.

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

Use lean startup: keep always-on checks short, and trigger heavy governance, Graphify, plugin, MCP, and release checks by task risk or scope.

The repository remembers. Agents rent context. Keep work packets, scout summaries, validation, and handoffs durable enough that the next agent does not need the chat thread.

Keep read-only scout outputs summary-only.

## Graphify Policy

Graphify is an optional orientation tool, never a startup step. Each repository has its own graph in `graphify-out/` (git-ignored), built with the version pinned in `backend/requirements.txt`. There is no workspace or global graph; for cross-repo questions, query each repository's graph in turn.

- Default to plain search and reading (Grep, Glob, Read) for codebase questions, including cross-repo and structural ones. `graphify query`, `graphify path` and `graphify explain` are optional for broad architecture questions: the Chunk 8 measurement found they cost more tokens than plain search, with no accuracy gain.
- After code changes run `graphify update . --no-cluster` (installed git hooks also rebuild after each commit); add `--force` after deleting code or changing the Graphify version.
- New repository: `graphify update .`, then optionally `graphify hook install` (review the `.gitattributes` line it adds).
- Full semantic graphs (`/graphify <repo>` in Claude Code) spend model tokens: run one deliberately after a major change, never to answer a question, at session start, or after a context clear.
- Do not index, print, summarize, or commit secrets or environment files.
