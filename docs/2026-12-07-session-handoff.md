# Session Handoff: 2026-12-07

Created: 2026-12-07
Last updated: 2026-12-07
Current direction: the personal cockpit and the owner's own evidence come
first (plan section "Personal cockpit takes priority"). Sharing and
publication are on hold. Plain search and reading stay the agent default.

## What changed since the 2026-12-03 note

- 4 December: PRs #6 (document search into 3D evidence maps) and #7 (the
  fictional Harbor map and first-project walkthrough) merged into `main`.
- 4 December, later: document changes between scans, the **Scan for
  changes** button, the guided opening screen, the code-folder picker and
  the personal workspace home. These five commits sat on an unpushed local
  branch (`codex/document-scan-changes`) and were fast-forwarded into `main`
  on 7 December. Details and validation are in the plan sections "Document
  changes between scans" and "Personal cockpit takes priority".

## Owner decisions on 2026-12-07

- **Work directly on `main`.** One person works on this repository, so task
  branches add steps without protecting anything. Every machine pulls
  (`git pull --ff-only`) before starting and pushes to `main` when a piece of
  work is done, so nothing is left unpushed on one computer. This replaces
  the 2026-12-03 rule that other machines use task branches and only Windows
  merges.
- **Light check at agent session start: approved and built.** A refresh
  when a session starts is enough; nothing runs in the background. Every
  Claude Code session on Windows now runs `copies check --hook
  --refresh-after 24` (user settings). The copy scan now skips the Codex
  work area, which had buried the 8 real copy groups under 160 from test
  leftovers. See the plan section "Session-start light check".
- **Document text: size it before deciding.** The sizing is in the plan
  section "Reading business document text: sizing".
- **Linux:** off for the day; its items wait.

## Owner decisions still open

- Rewriting pushed history to remove the name "DirectLink" from three old
  commits. Recommendation recorded with the owner: leave history alone (the
  name reveals nothing sensitive; a rewrite would force every clone to
  reset).
- A gap-check exception for the website repository: it keeps its graph in
  git on purpose, so the `graph_not_committed` check always flags it. Adding
  it to `findings-manifest.json` would stop that recurring finding.
- Recording a findings baseline (`index baseline`).
- Linux: upgrading its system Graphify from 0.8.37, its other workspace
  graph, and the 3 old records keyed by 0.8 node IDs.
- Any SharePoint or Microsoft connector sync.

## Next

1. Mac: pull `main` and run the same daily workflow as Windows (workspace
   home, a document map, **Scan for changes**, Working Copies). Requests go
   through DirectLink's shared record.
2. Linux: deferred by the owner (interactive document check, the items
   above).
