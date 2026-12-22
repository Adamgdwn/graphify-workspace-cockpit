# Session Handoff: 2026-12-22

Created: 2026-12-22
Last updated: 2026-12-22
For: the next coder or agent, on any of the owner's machines (Windows, Mac or
Linux). This note is enough to resume without the chat thread.
Replaces: `docs/2026-12-11-session-handoff.md` as the latest shutdown note.

## Status in one table

| Item | Status | Next step | Who |
|---|---|---|---|
| R1, one honest refresh | Built, pushed (`32a139b`), run on the owner's real folders | The owner looks at the map | Owner |
| Cleaner scope and a second refresh | Recommended, **not approved** | Ask, then do step 1 below | Owner, then coder |
| Lookup index points at old folder paths | Found, not repaired | Ask, then do step 2 below | Owner, then coder |
| CI red on Linux | Cause known, not fixed | Step 3 below | Coder |
| R2 to R5 | **Not approved** | Do not start without the owner's go | Owner |

## Start here, on any machine

1. `git pull --ff-only` on `main`, then `git status -sb`. Work on `main`.
2. Read `AGENTS.md`, this note, then "R1, one honest refresh" in
   `docs/2026-12-01-agent-lookup-engine-plan.md`. The reasons behind R1 to R5 are
   in `docs/2026-12-11-map-alignment-audit.md`.
3. Install what is missing: `backend/requirements.txt` into `backend/.venv`, and
   `npm ci` in `frontend/`. The Mac was missing `pypdf` until today.
4. Run the backend tests and `npm run build` in `frontend/` before changing code.

Each machine has its own state in `workspace/state/` and `graphify-out/`. Neither
is in git.

| Machine | Code | State |
|---|---|---|
| Windows | At `32a139b` when last checked; pull for this note | The owner's real scope, map and index. Real-data checks happen here. |
| Mac | Current | No saved scope. R1 was built and tested here with made-up folders. |
| Linux | Not checked this session | Not checked this session |

## What R1 does

- One rebuild updates the map, the lookup index and the copy check over the same
  chosen folders. Code: `_run_scoped_rebuild` in `backend/main.py`, then
  `backend/services/map_refresh.py`.
- `/graph/rebuild/status` reports the step, folder and number of the total.
- `/map/space` and `/map/overlaps` carry a `coverage` block. The map shows it as
  one line under the scope name (`frontend/src/map3d/Coverage.tsx`).
- A folder not compared for copies is drawn as a grey outline.
- Each folder gets `GRAPH_REBUILD_TIMEOUT` seconds (default 1200).

Behaviour choices are listed in `docs/CHANGELOG.md` under 2026-12-22.

## The run on the owner's real folders (Windows, 2026-12-22)

The owner's project folders were reorganised on 2026-12-21, so 11 of the 13
folders in the saved scope no longer existed. The owner approved a new scope of 9
folders holding the same work. The refresh took 56 minutes.

- **Result:** 8 of 9 folders mapped and compared for copies. The ninth, the
  agents folder, went over 20 minutes and is listed with that reason. The R1 test
  "mapped, or listed with the reason" is met.
- **Not proven on real data:** the grey outline. The one unchecked folder has no
  point on the map, so nothing was drawn as an outline. It was checked with
  made-up folders only.
- **Mostly working copies, not real overlap.** One pair of folders shares 3,077
  overlaps. Nearly all involve seven git worktrees of one website, or the `local`
  and `tmp` folders of one application.
- **The websites folder nearly timed out,** with about two minutes to spare. The
  seven worktrees make up most of its graph (147 MB, against 14 MB on 2026-12-10).
- **Why the agents folder is slow is not known.** It was limited by the disk, not
  the processor, and it holds one very large project.
- **First map load took 31 to 48 seconds** in a fresh process, then under 2.
- **The copy check took about 9 minutes** and has no time limit of its own.

Backups from before the run, on Windows only:
`workspace/state/backup-2026-12-22-before-r1-refresh/` holds the scope, settings,
map layout, merged graph and lookup index. `refresh.log` in the same folder has
the timings and the result. To go back, stop the cockpit and copy the files to
where they came from.

## Next work, in order

### 1. Cleaner scope, then refresh again (needs the owner's yes)

- Exclude on Scope the folder of website worktrees, and the application's `local`
  and `tmp` folders. The map's "Shared files" list leads to them.
- Choose the projects inside the agents folder one by one instead of the whole
  folder. Each then gets its own 20 minutes and its own point.
- Excluding a folder cleans the map and the copy check. It does not save reading
  time: a folder's graph is built first and filtered after.
- Done when every chosen folder is mapped or listed with a reason, and the
  largest overlap pair is no longer made of working copies.

### 2. Repair the lookup index on Windows (needs the owner's yes)

- 50 of the 52 projects indexed before the run point at folders that have moved.
  Agent lookups use this index too. The refresh added 8 of the chosen folders and,
  by design, removed nothing, so it now holds 60.
- The refresh also reported one lookup problem: a project whose recorded graph
  file was in the cockpit's own old folder.
- Add the projects at their new paths, then remove the old entries. Back up the
  index first. Get the owner's yes for the removals; R1 never drops a project.
- Until then, copies between two projects inside the same chosen folder do not
  show, because the folder is indexed as one project.
- Done when every indexed project's folder and graph file exist, and
  `python -m backend.lookup index scan` finishes without errors.

### 3. Fix the test that keeps CI red (small, no approval needed beyond the usual)

`test_local_documents_are_read_once_and_cloud_only_ones_never` in
`tests/test_document_text.py` fails on Linux and Mac, and passes on Windows. The
fixture can only make a cloud-only file on Windows; elsewhere it sets `cloud` to
`None` and leaves an ordinary file, which is correctly opened. The line
`assert opened == []` does not allow for that. Only assert it when `org["cloud"]`
is set. This was failing before R1.

### 4. Then ask about R2

R2 (real projects as points) would remove the need to choose projects one by one.

## Open risks

| Risk | Effect | What to do |
|---|---|---|
| A single very large project still goes over 20 minutes | It is listed as skipped | Find what is slow before raising the limit |
| The scope goes out of date when folders move | The rebuild refuses, names the missing folder and keeps the old map | Choose the folders again on Scope |
| Working copies in scope | Overlap counts mislead the merge-or-retire decision | Step 1 |

## Checks at handoff

- Backend: 603 passed, 2 skipped, 1 failed (the test in step 3). CI for `32a139b`:
  Windows tests and the frontend build passed, Linux failed on that same test.
- Frontend build passed. Map checked at 1440 by 900 and 390 wide.
- Governance preflight passed with no warnings.
- Highest complexity in the new code: 18 (`_copies` in `map_refresh.py`).
- No servers left running. The older stash on the Mac was left alone.

## Things to know

- **This repo is public.** No machine paths, user names, private project names or
  anything from `workspace/state/` in commits. That is why this note describes
  some folders instead of naming them.
- The API allows 60 requests a minute per route. A script that polls the rebuild
  status faster gets HTTP 429.
- Paid graph escalation is off unless `GRAPH_ESCALATION_ENABLED` is set. The run
  above forced it off. Keep agent work on the owner's subscription login.
- Installed git hooks rebuild this repo's own graph in the background after a
  commit or merge. That is not the owner's map.
- For a trial, use a scratch copy with its own `STATE_DIR`. A rebuild also writes
  `graphify-out/merged-graph.json` under the repo root.
- The cockpit never changes, moves or deletes the owner's files.

Milestone status: R1 is built and has run on the owner's real folders; it is
waiting for the owner's look. M2 to M8 are also waiting for that look. R2 to R5
are not approved.
