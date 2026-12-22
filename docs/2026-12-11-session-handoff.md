# Session Handoff: 2026-12-11

Created: 2026-12-11
Last updated: 2026-12-22
Superseded by: `docs/2026-12-22-session-handoff.md` (kept as the record of that day)
Why: the owner is restarting Windows for updates. This note is enough to resume
without the chat thread.

## State at handoff

- `main` is at the handoff commit, one after `1fc5d67`. It is pushed and the
  working tree is clean.
- Code last changed in `f902c27` (repeated code on the 3D map, click lighting,
  outer rings off by default). No code changed today; today's commits are docs only.
- At `f902c27` all backend tests passed and the frontend built (see that day's
  run). Re-run `pytest` and `npm run build` in `frontend/` before the next change.
- The cockpit was running from the previous day's launch. The restart stops it.
  Start it again with `launcher/launch-cockpit.ps1` (API on 127.0.0.1:8000, UI on
  `http://localhost:5173`: use `localhost`, because the UI listens on IPv6 only).
  Add `-Restart -NoBrowser` if an old copy is still running.
- Removed today, outside the repo, with the owner's approval: a stray standalone
  "Sharing Preview" copy of the cockpit under the user's local app data folder and
  its desktop shortcut. It had no scheduled tasks, startup entries or other
  references. Every file its one unique commit touched is on `main`. Nothing in
  this repo depended on it.

## What happened today

1. **The owner tested the new map.** A rebuild over the saved 13-folder scope
   seemed to hang. It had not: it was on the largest chosen folder. That folder
   hit the 300-second per-folder limit, was skipped, and the build finished.
   `/graph/rebuild/status` listed the skip, but the map does not show it.
2. **The owner saw folders with no lines** and judged that the map "doesn't
   necessarily appear to be getting to what I need".
3. **Cause found.** The map's points come from the map build (`/graph/rebuild`).
   Its lines come from the lookup index's copy findings (`_active_overlap_report`
   in `backend/main.py`), last built the day before over a different list of 52
   projects. Several chosen folders were never compared, so no line meant "not
   checked", not "nothing shared". A map rebuild does not re-run the copy check,
   and the screen never says what was compared or when.
4. **Best-practice audit and owner interview.** Recorded in
   `docs/2026-12-11-map-alignment-audit.md`, which is the source of truth for the
   next work. Read it first.

## Owner decisions (2026-12-11, from the interview)

1. **The map's main job is deciding which projects to merge or retire.**
2. **The 3D picture stays the main view.** Improve it for that decision; do not
   replace it with a list or grid.
3. **Connected means:** copied files or code, one project uses the other, and
   same purpose or topic.
4. **One refresh updates everything:** map and copy check over the same folders,
   with a progress line. Slower is fine.
5. **Points are real projects,** grouped under their top folder. Today they are
   the top folders, several of which hold many projects.
6. **Retire signs:** not changed in months; another project covers it; never
   finished; sits in an archive folder but still looks active.
7. **Purpose is judged by an agent on the owner's own login,** Claude or ChatGPT,
   through the local agent command (the same route M7 uses). Never an API key.
   Keep the result so it is not paid for twice.
8. **Large folders get more time** so they stop dropping out, with progress shown.

## Plan drift (flagged to the owner)

These decisions change the map's purpose from "show the shape" to "support merge
or retire". The audit proposes new slices R1 to R5, outside M1 to M8. **Update
2026-12-22: the owner approved R1 and it is built; R2 to R5 still need a go.** The
rest of this note is as written on 2026-12-11. Ask before starting each one. When
they agree, record the go in the audit doc and in "The map as a working tool" in
`docs/2026-12-01-agent-lookup-engine-plan.md`.

## Next, in order (once the owner says go)

### R1, one honest refresh (first; it fixes what the owner hit today)

Backend first, then the view.

- **One rebuild covers both halves.** After the map build in `_run_scoped_rebuild`
  (`backend/main.py`), bring the lookup index and copy findings up to date for the
  same scan roots. Today that is a separate command-line step:
  `python -m backend.lookup index add ROOT` / `index refresh` / `index scan` and
  `copies scan` (see `backend/lookup.py`). Call the services directly; do not
  shell out to the CLI. Do not drop index projects outside the scope without
  asking: the agent lookups (function 1) use them too.
- **Longer limit for large folders.** `_run_graphify_rebuild_command` passes
  `timeout=300` to `run_graphify_update`. Make it configurable, with a larger
  default for scope rebuilds (the owner suggested about 20 minutes).
  `_run_process` in `backend/services/graphify_service.py` already stops the whole
  process tree on timeout (commit `5ce6180`); keep that.
- **Progress.** `_REBUILD_STATUS` only says `running`. Add the current folder, its
  number out of the total, and the phase (map, index, copies).
- **Coverage on the map.** Give `/map/space` and `/map/overlaps` a coverage block:
  folders mapped, folders skipped with the reason (timeout, empty graph), and when
  copies were last checked and over which folders. Show it as one line under the
  scope name, and show unchecked folders differently from "no overlap".
- **Empty graph.** One small chosen folder produced an empty graph. Report it as
  "nothing to map" rather than silently dropping the point.
- Tests: extend `tests/test_map_space.py` and add cases for the timeout skip, the
  empty graph and the coverage block.

### R2 to R5

As written in the audit doc: projects as points (R2), retire signs (R3), three
kinds of connection with on and off switches (R4), and the decision panel with
remembered choices (R5). The cockpit stays read-only throughout.

## Still waiting on the owner

- A look at M2 to M8, the map overlap lines (`b3d4179`) and the repeated-code view
  (`f902c27`). The owner started testing the repeated-code view today, and the
  coverage problem above interrupted it.
- The earlier question of whether the largest agent folder belongs in scope is
  answered: keep it and map it with more time (decision 8).
- Parked by the owner: the Code Projects sort (business versus personal) and the
  large-folder build warning (R1 replaces it).

## Possible follow-ups (only if asked)

- `/map/about` returns 404 for an opened selected folder.
- A lock around the outside-connections cache.

## Things to know

- **Rules for this repo:** work directly on `main`, pull first and push when done.
  The repo is public: no machine paths, user names, private project names or
  anything from `workspace/state/` in commits. Agent runs use the subscription
  login only. Never commit, merge or do content work in other projects. The
  cockpit never changes, moves or deletes the owner's files.
- **Process rules:** function over form, so backend answer first, then the view.
  For every cockpit screen, follow `docs/2026-12-07-cockpit-design-guide.md`:
  check at 1440×900 and 390 wide, and the owner looks before anything is called
  done. Stop servers you start. End each slice with a one-line milestone status.
- **Code and docs rules:** a complexity score of 11 to 20 means design review; 21
  or more means a refactor or a recorded exception. Report installs. New docs get
  a `YYYY-MM-DD` prefix and a "Last updated" line. Update docs in the same task.
- **Rebuild layout:** each chosen folder's graph is built in the cockpit's own
  state (`_graph_build_dir`), filtered, then merged into
  `graphify-out/merged-graph.json`. Nothing is written into the chosen folders.
- **Lines:** the map's lines come from `backend/services/overlap_layer.py`, fed
  by the lookup index's findings with the owner's statuses applied. The families
  view comes from `backend/services/overlap_families.py`.

Milestone status: M1 is complete. M2 to M8 are built and waiting for the owner's
look. R1 is built and has run on the owner's real folders (2026-12-22); it is
waiting for the owner's look. R2 to R5 are proposed and waiting for the owner's go.
