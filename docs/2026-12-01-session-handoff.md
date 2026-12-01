# Session Handoff: 2026-12-01

Created: 2026-12-01
Last updated: 2026-12-01T11:18:07-06:00
From: audit session. To: the next agent, starting implementation.

## Where things stand

- The owner asked for an audit of the tool against its original purpose
  (save agent tokens on lookups; show interconnections, gaps, overlaps), then
  approved a direction: tune-up plus an agent-facing lookup engine.
- The audit is written up in `docs/2026-12-01-purpose-audit.md`.
- The approved plan is `docs/2026-12-01-agent-lookup-engine-plan.md`. It is
  now the active plan. `docs/relationship-map-plan.md` is paused.
- No code was changed. This session added three docs and updated the plan
  pointers in `START_HERE.md`, `AGENTS.md` and `AGENT_QUICKSTART.md`.
- These docs are committed on the local branch `agent-lookup-engine`, created
  from `main`. Nothing is pushed; the owner has not asked for a push.

## Do next

1. Read `AGENTS.md`, then the plan, then the audit's Verdict and Verified
   facts sections. That is enough context to start.
2. Start Chunk 0 (governance alignment review), then Chunk 1 (Graphify
   version trial).
3. Ask the owner before anything in the plan marked "owner approval needed".

## Decisions already made by the owner

See "Owner decisions" in the plan. In short: build it; agents first; internal
infrastructure, open source; Windows first, then Linux and Mac; SharePoint
content is in scope later.

## Graphify version rule (decided)

The owner chose "newest that passes". In Chunk 1, test the newest release at
or above 0.9.115 in a scratch environment and pin it if it passes; otherwise
fall back one release. On 2026-12-01 the newest was 0.9.124 and the suggested
fallback 0.9.122.

## Cautions

- Usage limits ran out twice in the audit session when several agent fleets
  ran at once. Work in a single agent by default.
- The repository is public. Keep machine paths, user names and private
  project names out of commits.
- Do not run pytest against real state until test isolation is confirmed; set
  `STATE_DIR` to a scratch folder.
- The agent instruction files still contain Linux-only absolute paths that do
  not exist on Windows or Mac. Fixed in Chunk 3 (2026-12-01); historical
  docs still quote old paths, so do not treat a missing path as a blocker.
- Both installed Graphify copies (0.8.44 and 0.9.6) are below the fix for a
  high-severity advisory that matters when indexing repositories you did not
  write. Avoid indexing untrusted clones until the pin is done.
  Update (Chunk 1, 2026-12-01): the backend environment now has 0.9.124.
  Update (Chunk 2, 2026-12-01): the system-wide copy used by git hooks is
  also 0.9.124 on Windows. The Linux machine is not yet upgraded.
- This repo has Graphify `post-commit` and `post-checkout` git hooks. Every
  commit and branch switch rebuilds `graphify-out/` in the background (a
  clustered rebuild, with whichever Graphify is first on the path), so the
  local graph changes without anyone asking. Account for this in Chunk 1 and
  Chunk 2, and do not benchmark while a rebuild is running.
- Research claims in the audit are unverified unless marked verified. Check a
  claim against a primary source before building on it.

## Local evidence (not committed)

`workspace/state/audit-2026-12-01/` holds the full auditor outputs with file
and line evidence, the six research reports with sources, and the scripts
that produced the usage baseline. It is machine-local and ignored by git.
