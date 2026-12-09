# Session Handoff: 2026-12-09

Created: 2026-12-09
Last updated: 2026-12-09
Why: the owner is restarting Windows for an update. This note is enough to
resume without the chat thread.

## State at shutdown

- `main` is at `24e5575`. It is pushed and the working tree is clean.
- All 492 backend tests pass and the frontend builds.
- No test servers or background processes are left running.
- After the restart, start the cockpit with `launcher/launch-cockpit.ps1`
  (backend on 8000, frontend on 5173). Use `-Restart` if an old copy is still
  running; the owner's last "looks the same as before" turned out to be an
  old backend.

## Where the plan stands ("The map as a working tool", M1–M8)

- **M1 (3D map):** complete.
- **M3 (click a point, a link or an item):** built in `27fdfc8`. The owner
  is still reviewing it for usability.
- **No drift.** Today's two commits fixed M1's outside ring, found while the
  owner was reviewing M3. The plan has a decision bullet under "Outside
  connections" and a note under M3:
  - `78d2596`: the ring now finds the links it was missing. It matches plain
    folder names (without the number in front), counts worktrees and
    shortcuts as their project, and counts a local project's GitHub address
    as that project. Outside-connection rules version is 4.
  - `24e5575`: with one folder chosen, each outside line starts at the part
    of the folder whose files make the link. Links from outside to the
    folder as a whole start at the map's centre. Panels show up to 10
    file:line examples.
- **Order the owner approved:** M3, then M5 (overlaps as a work list), then
  the M2 piece "building a map writes nothing into the chosen folders", then
  the rest of M2, M4, M6, M7, M8.

## Owner feedback today (end of session)

- "The look and feel is quite a bit better."
- "I'm still not at a decision-making level with this." The map does not yet
  help the owner decide anything. **Ask what is missing** before calling M3
  done. M5 (overlaps ranked as a work list) is the planned answer to "what
  do I do about this"; check that with the owner rather than assume it.
- **Where the AI button should live:** the owner dragged it to the map page
  header, right of the "Code map" title and left of the "Find a file,
  function or document" box. That spot is saved only in this browser
  (`localStorage` key `copilot_pos`), so it does not survive another browser
  or a cleared cache. The button is `position: fixed` (see
  `frontend/src/components/AICopilot.tsx` and `.copilot-toggle-btn` in
  `frontend/src/styles.css`). This is the decision for design guide row 3
  ("AI button covers content mid-screen").

## Next, in order

1. **Design guide row 3:** give the AI button that header spot as its home
   on every screen, so it never covers a side panel. Mount it in the header
   row, not as a fixed pixel spot. Decide with the owner whether it should
   stay draggable. Label the connection-status dot, which is the other half
   of row 3. Update the guide's row 3 status when done.
2. **Ask the owner what would make the map decision-ready.** Then close M3
   with a one-line milestone status.
3. **Remove the old 2D map (`#map-2d`) in one change,** repointing Findings,
   Recommendations and Decisions to the 3D map. This waits for the owner's
   M3 sign-off.
4. **M5, then the M2 no-writes piece,** then the rest of M2, M4, M6, M7, M8.

## Owner decisions still open

- Recording a findings baseline (`index baseline`).
- The manifest skip for the website repository's committed graph.
- Linux items (system Graphify upgrade, old records).
- Any SharePoint or Microsoft connector sync.
- The Mac's old branches and stash.
- The Scope screen fixes.
- Whether a chosen folder's own GitHub copy (0 mentions on the ring) should
  fold into its point instead of showing as a separate ring point.

## Things to know

- Run pytest with `--basetemp` in a scratch folder. The default temp
  folder fails with a PermissionError on cleanup.
- `test_business_documents::…out_of_order_scans` is timing-based. It
  sometimes fails, and the same code passes on a rerun.
- Saved ring results are in `workspace/state/outside-connections.json`, keyed
  by the rules version and profile. Change `OUTSIDE_RULES_VERSION` whenever
  the matching rules change, or an old backend's results will be reused.
- On a one-folder map, the "docs" point sits near the centre. Lines that
  start at the centre (outside → whole folder) can look like they start at
  docs.
