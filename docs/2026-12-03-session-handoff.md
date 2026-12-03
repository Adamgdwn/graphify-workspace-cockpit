# Session Handoff: 2026-12-03

Created: 2026-12-03
Last updated: 2026-12-03T16:34:00-06:00
Current direction: Resume from the [agent lookup engine plan](2026-12-01-agent-lookup-engine-plan.md).
Plain search and reading are the default. New cockpit features are paused.

## Windows integration update

The owner requested relative stale-file and folder flags in Working Copies.
Chunk 16 reads the retained inventories. The evidence map remains a design
discussion. Plain search is still the default.

Chunk 14 is integration complete. The owner approved one retained refresh on
each machine and a fast-forward of the fresh Linux clone. Both machines ran
the verified scanner at `51be090`, stored their results locally and served
them through their installed cockpit API. The active Mac and fresh Linux
checkouts subsequently fast-forwarded to the shared Windows revision.
Chunk 15 adds release-packaging explanations to the Working Copies report
using those retained inventories. Its validation is in the active plan.

The Documents panel (13b) is integrated as a fresh commit from main. Windows
copied the three reviewed frontend files and checked the changes and parent
history. The original Mac branch remains separate. The handoff and earlier
wording edits were already published in `d9f480d`. Windows validated the panel
in Edge with a disposable listing, ran the frontend typecheck and build, and
recorded 431 passing backend tests with 2 skipped.

The owner approved both 13c scopes. Windows ran the Linux checks remotely
with disposable state because its agent was offline. The document scan listed
4,543 documents. The copy scan found 60 projects and two in-step copy groups.
Both commands verified 5,721 metadata entries with zero changes.

Chunk 13 is integration complete. On the single owner-authorized Mac
retry, the document check passed and the copy scan followed. Both verified
5,730 metadata entries with zero changes. The document listing contained
4,544 documents. The copy scan found 18 projects and three groups of copies.
Two groups had diverged and one was in step. The initial Mac document check
had stopped after one entry changed. That change did not recur and its cause
remains unresolved.

## Earlier Windows session

- Active plan: `docs/2026-12-01-agent-lookup-engine-plan.md`. Chunks 10, 11
  and 12 are integration complete; Chunk 13 is in progress.
- `main` on GitHub is at `7cf0ddd` (CI green on `7a47dc3`, the last code
  change). Pushed today, in order:
  - `0111fd4`: Chunk 12, business documents by name (`documents scan`,
    `search --kind business`), Linux and Mac installs, and
    `tests/conftest.py` (test git ignores personal global config).
  - `44b2f46`: Chunk 13 planned.
  - `7a47dc3`: 13a, safe scans on Mac and Linux (FUSE and network mounts,
    macOS file-provider folders, dataless placeholders).
  - `bcce41e`: merge of the Mac agent's setup handoff
    (`docs/2026-12-03-mac-setup-handoff.md`).
  - `7cf0ddd`: the governance check accepts date-prefixed doc names, at the
    owner's choice. The preflight passes with 0 errors and 0 warnings.
- Uncommitted in this checkout when the session ended:
  - this note and its pointer in `START_HERE.md`;
  - wording that removes a private project name from `START_HERE.md` and the
    plan (Chunk 13 sections). The name is still in the history of `44b2f46`,
    `7a47dc3` and `bcce41e`; rewriting pushed history is the owner's call.
  - Commit and push them when the owner asks.
- Tests: 431 pass on Windows. The same code passed on the Mac (431) and on
  Linux (425, an older copy without Chunk 12's tests), each in a temporary
  copy.

## The three machines

- Windows (this one): the owner's daily computer, and the integration point.
  Only Windows merges into `main` and edits the plan, `START_HERE.md` and
  `docs/CHANGELOG.md`.
- Mac: its own clone and environment (Python 3.15.2). Its agent (Codex) checks
  the coordination record every 15 minutes and works on `codex/<task>`
  branches.
- Linux: a fresh clone with its own environment (Python 3.12), made 2026-12-03
  beside an older clone that must not be touched (uncommitted July edits; 3
  saved records keyed by 0.8 node IDs await the owner's re-review). No agent
  runs there until the owner starts a Claude Code `/loop` session; its
  branches would be `linux/<task>`.
- Each machine owns its environment, `graphify-out/`, `workspace/state/`,
  indexes and scan roots. Nothing derived moves through git.

## How the machines coordinate

- Requests and replies go through the owner's private cross-machine
  coordination record (an issue in a private repository). Its location, and
  how this machine reaches the others read-only over the private network, are
  in the Windows agent's local memory, not in this public repository.
- Working rules, posted there on 2026-12-03 and summarised in the plan's
  Chunk 13 section:
  - requests are headed "Request for the Mac agent" or "Request for the Linux
    agent"; replies "Mac reply:" or "Linux reply:", and root proposals "Mac
    proposal: 13c roots" or "Linux proposal: 13c roots";
  - one editor per file; task branches only; never push to `main`;
  - public repository rules: no machine paths, user names, private project
    or business names, no state; totals only from real scans;
  - ask the owner before installs, agent configuration, choosing scan
    folders, or spending.
- Check another machine's work read-only: look at its pushed branch, or run
  its tests in a temporary copy (`git archive` plus the changed files), never
  inside its working tree.

## In flight at the earlier handoff

1. **13b (Mac agent): business documents panel in the cockpit.** Frontend
   only, on `codex/documents-panel`, plus an update to its handoff note. The
   first push, `eb68afa`, has a correct read-only Documents tab, but its
   handoff note names the private coordination system and links into it, so
   it must not be merged. The Mac agent was asked to remove those references
   in a new commit and reply. Before merging, confirm that
   `git diff main...origin/codex/documents-panel` contains no private names
   or links. The later Windows integration update above supersedes this
   branch-merge procedure.
2. **13c: real scans on the Mac and Linux.** Each agent posts a roots
   proposal (names only, no scan), the owner approves it in the record, and
   then the agent runs `documents scan --verify` and `copies scan --verify`
   in disposable state and replies with totals. The Mac does this after 13b;
   Linux once started. Flag each proposal to the owner. Record only totals in
   the plan.

## Earlier session's proposed next steps

1. Read `AGENTS.md`, `START_HERE.md` and the plan's Chunk 12 and 13
   sections. Load the agent memory note on cross-machine requests.
2. Check the coordination record for new "Mac reply" or "proposal" comments
   and for new `codex/*` or `linux/*` branches (`git ls-remote origin`).
3. Handle what arrived as above; report to the owner anything that blocks or
   fails, and each proposal awaiting approval.
4. Between arrivals, open Windows-side work that needs no owner decision.
   Candidates: the existing lint finding (an unused variable in
   `tests/test_working_copies.py`); a cockpit check of 13b on Windows once
   merged.

## Owner decisions at the earlier handoff

- 13c roots for the Mac and for Linux (asked through the coordination record).
- Whether to rewrite pushed history to remove the private project name.
- Recording a findings baseline (`index baseline`).
- The manifest skip for the website repository's `graph_not_committed` check.
- An automatic light check at agent session start, and the refresh and
  light-check cadence.
- Linux: upgrading its system Graphify from 0.8.37 (git hooks), its other
  workspace graph inside the Graphify tool folder, and the 3 old records.
- Reading business document text, a cockpit documents view beyond 13b, and
  any SharePoint or Microsoft connector sync.
- The skill source on the Mac has no commits or remote (not this repository;
  noted for the owner).

## Lessons from this session

- A first Graphify build with `update --no-cluster` writes the raw extraction
  without `built_at_commit` or the version, so freshness shows "unknown".
  Build a new repository with plain `graphify update .` first.
- Verify claims about another machine's files before reporting them. Two
  findings this session were wrong: a listing cut short by `head`, and a
  `CLAUDE.md` that imported its rules with `@`.
- Look up comment links; never guess an identifier.
- File names with spaces break `tar $(...)`. List the files with
  `--files-from`.
- Tests with a `--basetemp` path containing a word a test asserts on (for
  example "docs") fail falsely. Use neutral scratch names.
