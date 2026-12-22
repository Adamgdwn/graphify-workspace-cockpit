# Changelog

All notable changes to the Graphify Workspace Cockpit are recorded here.
Entries follow the chunk build sequence. Each entry covers what was added,
changed, or fixed in that chunk.

---

## Map: one honest refresh, slice R1 (2026-12-22)

One rebuild now updates the map, the lookup index and the copy check over the
same chosen folders, and the map says what it covers.

- After the map is built, the rebuild adds or updates each mapped folder in the
  lookup index and compares the files again
  (`backend/services/map_refresh.py`). Projects outside the chosen folders stay
  in the index. An indexed project keeps its own graph file. If the lookup or
  the copy check fails, the new map is kept and the problem is reported.
- Each folder gets 20 minutes instead of 5 (`GRAPH_REBUILD_TIMEOUT`, in
  seconds). A folder that runs over is stopped and listed as skipped.
- `GET /graph/rebuild/status` reports the step (map, index, copies), the folder
  and its number out of the total. Scope, Settings and the old map show it.
- `GET /map/space` and `GET /map/overlaps` carry a `coverage` block: which
  chosen folders are mapped, why the others are not, and which were compared
  for copies and when. The map shows it as one line under the scope name, with
  the reasons in the side panel.
- A folder not compared for copies is drawn as a grey outline and its panel
  says so, so it no longer looks like a folder with no overlap.
- A folder with nothing Graphify can read is reported as "nothing to map".
- Changed behaviour of the copy check, including `index scan`: folders excluded
  on Scope are not compared, and a file inside nested indexed projects belongs
  to the deepest one, so it is no longer reported as a copy of itself.
- Fixed: a project that only shares its name with a folder on the map no longer
  has its overlaps drawn on that folder.

## Map: repeated code, highlighted connections, outside ring off (2026-12-10)

Asked for by the owner after looking at the overlap lines: the map should tell
the story of the same files copied into several projects, not of what the code
names outside. This goes beyond slice M8 of the map plan.

- Picking a point lights its own lines and the points they reach and fades
  everything else; picking a line lights its two ends.
- What the code names outside the chosen folders (GitHub repositories, other
  projects) is no longer drawn by default. The side panel counts them and has a
  switch to show them on the outer ring again.
- A "Repeated code" view (switch beside "Folders"): overlap findings grouped
  by the set of projects that hold a copy (`GET /map/families`,
  `backend/services/overlap_families.py`). Each family is an amber hub joined
  to every project holding a copy; projects sit on an outer shell, grouped by
  map folder, and each hub settles between its projects. Families are ranked
  by extra copies (every copy past the first). Known and dismissed findings
  and whole-folder copies are left out, as are families with no project in
  the chosen folders (counted).
- "This is intended" marks a whole family's findings dismissed in one step
  (`POST /overlap/status/bulk`), so deliberate copies such as shared standards
  leave this view and Overlaps and gaps. "Undo" puts each finding's earlier
  review record back exactly (`POST /overlap/status/restore`).
- The layout store can keep a layout made by another rule (`make` and `salt`
  on `LayoutStore.get_or_make`).

---

## Map: lines between folders that share files (2026-12-10)

- The 3D map now draws an amber line between two folders that share
  files, stronger where more is shared. The lines come from the same
  findings as Overlaps and gaps, less those marked known or dismissed. A
  project that sits inside a chosen folder is placed on that folder (or on
  the part of it that holds the file) by its path, so its overlaps no
  longer go missing (`GET /map/overlaps`, `backend/services/map_space.py`).
- Clicking a line says how many files the two share and of what kind,
  with a link to Overlaps and gaps. Clicking a folder lists the folders it
  shares with, the overlaps repeated inside it, and the projects off the
  map it shares most with. The side panel lists the largest shared pairs
  (`frontend/src/map3d/OverlapPanels.tsx`).

## Fix: the clean-up list no longer ties up the cockpit (2026-12-10)

- The clean-up check (M6) looked for each file's name in the whole
  project's text once per file. On a project of thousands of files that
  ran for more than 20 minutes and slowed every other screen (the
  Overlaps list took about 3 minutes to load instead of 5 seconds). It
  now notes once, for every word in the project's file names, which files
  hold that word, and looks for a name only in those files; names whose
  words are in no file name are still looked for everywhere
  (`backend/services/waste.py`).
- A kept answer (the clean-up list and the check of folders not chosen)
  is now worked out once when two screens ask for it together; the
  second waits for the first instead of doing the same work beside it
  (`backend/services/kept_answer.py`).

## Fix: Build filters a large folder's graph in seconds (2026-12-10)

- After Graphify built a folder, the cockpit's scope filter listed the home
  folder again for every node to look for OneDrive accounts, and checked
  "is this path inside that folder" by building every parent path. On a
  graph of about 12,900 nodes that step took 264 s; it now takes about
  18 s, with identical output (same nodes, links and tiers). The OneDrive
  folders are listed once per graph, as the folder-tree inspection already
  did, and the inside-folder check compares path text the way pathlib does
  (`backend/workspace_scope.py`).
- This step runs inside the cockpit and has no timeout, so a slow filter
  showed as a Build that stayed "running" with no Graphify process left.
- Complexity exception: `filter_workspace_scope_graph` scores 34 (radon),
  unchanged by this fix (its loop was only wrapped). A refactor into
  smaller steps is due the next time its rules change.

## Fix: a graph build stops at its timeout (2026-12-10)

- A Graphify build that ran past its timeout (5 minutes for a local build)
  was reported as timed out, but on Windows only the launcher process was
  stopped: Graphify's worker processes held the output open and kept
  running (33 minutes over a whole code folder, until stopped by hand).
  The cockpit now stops the whole process tree on a timeout (`taskkill /T`
  on Windows, the process group elsewhere), so the build ends when the
  timeout says it does (`backend/services/graphify_service.py`).

## Progress since the last check: M8 (2026-12-09)

- New **Progress** screen (`#progress`, under More) and a fourth card on
  the home: what is new and what is gone in the clean-up list, the
  overlapping project pairs (and projects with files repeated inside) and
  the copy groups that need a look since the owner's last check; pairs
  whose overlap count rose or fell; and the choices recorded since then.
- **Mark as checked** keeps today's lists as the new starting point, with
  a line of counts per check under **Past checks** (the last 30). Kept in
  `progress-checks.json` in local state; nothing in the chosen folders is
  read beyond what the lists already read, and nothing there is written.
- Items of folders chosen or dropped since the last check are not counted
  as new or gone, and the answer says so; a list longer than the clean-up
  list's 200-item cap is compared by count only.
- Agents: `python -m backend.lookup progress [--mark] [--refresh] [--json]`;
  the server answers `GET /progress` and `POST /progress/checked`.

## Suggestions with cost and benefit: M7 (2026-12-09)

- Every clean-up item and every overlap item has **Options, cost and
  benefit**: what the owner could do, each with a cost, a benefit and a
  risk, always including Ignore. The options come from rules at once.
- **Get options for this item** asks the owner's own agent command (Claude
  Code on a claude.ai login, or Codex on a ChatGPT login; never an API key,
  and it refuses to run when one is set) to weigh the options against the
  item's facts and short excerpts, with a recommendation, steps and what to
  check first. The answer is kept with a fingerprint of the facts, so the
  same question is not paid for twice; when the item changes it says so.
- Clean-up keeps the owner's choice per item; ignored items move under
  **Show ignored** and leave the counts. Overlaps gains Ignore for pairs
  where one project replaces the other.
- Agents: `python -m backend.lookup suggest PATH|KEY [--ask [--refresh]]`,
  `suggest --pair A B ITEM`, `choose PATH OPTION|none`; the server answers
  `GET /suggestions`, `POST /suggestions/ask`, `PUT /suggestions/choice`.
- The cockpit still only advises: it never changes the owner's files.

## Clean-up list of waste: M6 (2026-12-09)

- New **Clean-up** screen (`#waste`): waste in the chosen folders, one
  panel per kind, each item with its reason and how sure (sure, likely,
  worth a look): build output and caches committed to git, stale copies
  and extra worktrees (ones holding work first), documents nothing names,
  code files nothing names, and functions nothing calls.
- Clean-up replaces Stale copies in the header; Stale copies is under
  More. The home's second card is Clean-up, with the stale-copy count kept
  in it.
- Agents: `python -m backend.lookup waste [--kind KIND] [--refresh] [--json]`;
  the server answers `GET /waste`. Kept for an hour.
- Read-only: git never takes a lock, cloud-only files are never opened,
  nothing is written in the chosen folders.

## Similar items in folders not chosen: M4 (2026-12-09)

- When the code map opens, Graphify checks the other folders under the same
  parent for files like the chosen ones: identical files, shared
  paragraphs, shared headings and distinctive file names. Templates and
  common names are counted, not listed.
- The map's head shows how many; the side panel lists every match beside
  its closest chosen file, with **Check again**. The answer is kept for an
  hour.
- Agents: `python -m backend.lookup elsewhere [--refresh] [--json]`.
- Read-only: cloud-only files are never opened, git projects are listed by
  git, and each folder's listing stops at 10,000 files.

## Document text, groups A and B: M2 complete (2026-12-09)

- Graphify reads the text of business documents that are on this computer
  (`.md`, `.txt`, `.csv`, `.html`, `.docx`, `.xlsx`, `.pptx`, `.pdf`) into
  local state. Cloud-only files are never opened; runs are verified and
  incremental.
- Search finds words inside documents after name matches, with a snippet.
- Documents with the same or nearly the same text show under Overlaps and
  gaps → Inside one project, grouped by their first two folders.
- **Scan for changes** reads new and changed documents after the listing;
  `python -m backend.lookup documents text --verify` does the same.
- New dependency: `pypdf` 6.21.4 (BSD-3-Clause).

## Inside one project, and plain folders, part of M2 (2026-12-09)

- Overlaps and gaps has an **Inside one project** list: files repeated
  within a single project, grouped by area, with keep one copy, keep both
  or ignore. These findings were stored before but never shown.
- A folder that is not a git repository is compared by walking it, under
  the same rules as tracked files; hidden, linked and cloud-only files are
  left out unopened. Project checks are skipped for it, and a pair with it
  shows the files they share.

## Map builds write nothing into the chosen folders, part of M2 (2026-12-09)

- Building the code map no longer creates a `graphify-out` folder inside
  each chosen folder. Each folder's graph, cache and manifest are kept in
  the cockpit's state under `graph-builds/`, through Graphify's
  `GRAPHIFY_OUT` setting. The graph itself is unchanged.
- `graphify-out` folders from earlier builds are left in place; delete them
  yourself if you no longer want them, except where a project commits its own.
- Help no longer lists this as an exception to "reports only".

## Front door: home, menu, one search, help (2026-12-09)

- The home says what Graphify does and shows the owner's two jobs: project
  pairs that overlap (top three, with a link to each) and copies that need a
  look, plus how old the last document scan is.
- The header is Start here, Overlaps and gaps, Stale copies, Map and Search;
  every other screen is under More. Saved evidence maps moved there.
- Search is one box over the indexed projects and the document listing,
  shown as two groups. A project result opens what it calls and what calls
  it (Ask, `#ask/explain/<handle>`); a document opens its evidence map.
  Saved decisions and recommendations search moved to `#records`.
- Help describes the current screens. Overlaps and gaps says it is loading,
  Scan changes warns when the last scan is over two days old, the Command
  Center's overlap card opens Overlaps and gaps, and the old 2D map link is
  gone from the map.

## Deeper-question measurement, Chunk 8b (2026-12-09)

- The benchmark harness judges a run that has only lookup questions, and
  accepts a relative output folder.
- Measured 10 two-level impact questions in 60 sessions: plain search and
  the lookup service were both fully correct, and the service used 96% of
  plain search's tokens (target 75%). Plain search stays the agent default.

## Overlaps and gaps between projects, slice M5 (2026-12-09)

- Overlap findings are now grouped by pair of projects, so two projects that
  share hundreds of files are one decision, not hundreds of rows. On the
  owner's index, one copied pair went from 696 rows to 18 areas.
- How a pair relates comes from git: a shared GitHub address means copies
  of one project; a shared first commit means one was started from the
  other, and the side with more commits since they split is suggested as
  the keeper; otherwise they are separate. The owner can choose the other
  keeper, or mark any pair as one replacing the other, or as separate.
- For one replacing the other, every file of the retiring project is
  sorted: the same, moved, newer in the keeper, changed only in the
  retiring one, changed in both, or only in the retiring one. Line endings
  do not count as a change. Each side is compared at the version with the
  most work, so a local copy behind GitHub is compared at what was last
  fetched.
- What only the retiring project has is grouped into areas named from the
  folders (generic ones such as `src` and `lib` skipped), features first,
  then tests, scripts and data, then documents. Each area notes a file of
  the same name elsewhere in the keeper, near-copies the overlap scan found,
  and where the keeper's own documents name it.
- Work that exists only on this machine is listed for each side: files not
  on the compared version, files that differ from it, commits not pushed.
- Decisions (bring across, leave behind, decide later; for separate
  projects keep one copy, keep both, ignore) are kept in
  `workspace/state/project-pairs.json`.
- The new screen is Overlaps and gaps (`#overlaps`). The map's folder panel
  links each overlapping folder to it. `GET /pairs`, `GET /pairs/detail`,
  `PUT /pairs/relation` and `PUT /pairs/decision` serve it, and agents get
  the same with `python -m backend.lookup pairs [A B]`.

## The outside ring finds the links it was missing (2026-12-09)

- A folder is also found by its name without the number in front, so
  "01. Site Builder" matches where files say "Site Builder". Each link keeps
  its file:line examples, so a mention of the same words as a company or
  product name can be told apart.
- Git worktrees of a project and shortcuts to it count as that project: they
  no longer show as separate points, and their names and paths count as
  mentions of it.
- Paths match through subfolders of the parent folder, not just its top
  level.
- A GitHub address of a project on this computer counts as that project, so
  the project appears once on the ring instead of twice.
- With one chosen folder, the map's points are its parts, so outside links
  had nothing to start from and were not drawn. Each mention the folder makes
  now starts at the part whose files hold it (for example docs or the top
  files), with that part's own count and examples; a mention of the folder as
  a whole, made by another project, starts at the centre of the map.
- A ring link's panel lists up to 10 file:line examples, up from 3.

## Click anything on the 3D map to see what connects it, slice M3 (2026-12-09)

- A click on a line between two points lists the links behind it, each way:
  for example "tests uses src: 649 (419 imports, 223 imports from, 7
  calls)", then each one as "a imports b" with its file and line.
- A point's panel lists which points it uses and is used by, the items in it
  that other points use most, and, for a folder, its overlaps with other
  folders.
- An item (from search, or any item named in a panel) shows its source, when
  its file last changed, what it uses, what uses it and where, what holds it,
  and its known copies. "Back" returns to the previous panel.
- `GET /map/about` serves these answers, and agents get the same as text
  with `python -m backend.lookup about NAME` or `about --link A B`.

## The 3D map after the owner's first look (2026-12-09)

- The map's title, scope line, search and view buttons now share one row, so
  the map starts about 170 px higher and fills the rest of the window.
- The computer the cockpit runs on is no longer an outside point; the side
  panel counts its mentions instead.
- When one chosen folder names another, the map draws a link between the two
  and lists it under "Between the chosen folders", instead of showing the
  chosen folder again on the outside ring.
- GitHub advisory pages (`github.com/advisories/...`) are no longer read as
  repositories. Kept outside results are read again when these rules change.

## A chosen folder no longer drops out of the map unseen (2026-12-08)

- Building a map from Scope read each folder's graph with the Windows default
  text encoding, so a folder whose text held a curly quote failed and was left
  out. Graph files are now read as UTF-8.
- When a folder is left out for any reason, the build status lists it with the
  reason (`skipped`), and Scope says "Map generated without N folders"
  instead of a plain success.

## The 3D map, slice M1 (2026-12-08)

- `#map` is now a 3D map. Folders are points (bigger points hold more
  items; a ring marks key items), linked folders sit closer together, and
  the scope's outside connections (other projects, machines, GitHub,
  OneDrive) sit on a ring around it. Click a point for its details,
  double-click or **Open** to see its parts, and use **Find on the map** to
  go to a file, function or document. **Show N hidden items**, **Home
  view** and a tick box per folder replace the old map's controls.
- Positions are worked out on the server and kept; the browser only draws,
  and only while something moves. three.js is loaded only by this screen.
- New read-only routes: `/map/space`, `/map/outside`, `/map/locate`.
  `/graph/summary` adds `key_count` and `hidden_count` per point and an
  `include_hidden` option.
- Agents: `python -m backend.lookup outside` lists the outside connections
  with file:line evidence.
- The old 2D map is at `#map-2d` until it is removed (plan slice M3).

## Outside connections, server side (2026-12-08)

- New `GET /workspace-scope/outside-connections`: for each project in the
  saved scope, the other projects it mentions and that mention it, the
  machines its documentation names, its GitHub repositories and OneDrive.
  Read from git-tracked text files; each connection lists the files and
  line numbers it came from. Archive folders are hidden and counted. The
  result is kept until the scope changes or `?refresh=true` is used.
- The code map will show these in step 2 (see the plan).

## Faster folder inspection on Scope (2026-12-07)

- **Inspect folder** walks each folder once. Before, every row in the tree
  recounted all the files beneath it, and the OneDrive check listed the
  home folder again for every folder visited. A parent folder holding about
  40 projects took 107 seconds and now takes about 3; a whole home folder
  that did not finish in 5 minutes now takes about 35 seconds.
- Folder totals add up from the rows below them, so a large parent folder
  shows its real file count instead of stopping at 10,000.

## Scope on the new look (2026-12-07)

- The Scope screen uses the design guide: one-line folder rows with the
  name, file counts and an "Ignored" or "Left out" label together, no inner
  scrolling, larger text, the guide strip, and **Generate map** as the one
  primary button.
- "Unsaved changes" no longer shows when nothing was changed. Folders that
  every scan ignores (caches, `.git`, generated output) are left out of the
  comparison with the saved scope.
- Added `frontend/src/ui.css` with the shared component classes from the
  guide, and removed Scope's old rules from the main stylesheet.

## Cockpit design guide (2026-12-07)

- Added `docs/2026-12-07-cockpit-design-guide.md`, the rules for one cockpit
  look: principles, colour and type tokens with checked contrast, page
  structure, components, how to check a screen, and the order in which the
  remaining screens move to the new look.
- Added `frontend/src/tokens.css` with the shared values, loaded before all
  other styles. The Harbor map uses it for text and line colours. No screen
  looks different yet.
- `AGENTS.md` and `CLAUDE.md` point every agent to the guide.

## Verified scans tolerate sync activity (2026-12-07)

- A verified document or copy scan no longer fails because a synced folder
  changed a few entries while it ran. It is still discarded when a
  cloud-only file became local, or when more than 50 entries in one root
  changed. The scan report counts added, removed, modified and downloaded
  entries.

---

## Session-start light check (2026-12-07)

- `copies check [FOLDER]` lists the folder's copies from the stored scan,
  with each copy's live branch, unpushed commits and uncommitted changes.
  `--refresh-after HOURS` refreshes an old scan first; `--hook` is for agent
  session start and never blocks it. It only reports.

---

## GraphFact import outcomes (2026-12-03)

- GraphFact batches count applied, skipped and rejected records separately.
  The summary identifies skipped relationship facts, including links whose
  endpoints have not arrived.

---

## Relative file age in Working Copies (2026-12-03)

- The Working Copies table flags older shared files and candidate folders
  against the selected reference, using the existing scan. Expand a flag to
  see the affected paths. File-based review tasks leave disposition to the owner.

---

## Dashboard wording and startup guidance (2026-12-03)

- The dashboard and Settings label the graph-size estimate as the reduction
  from full graph to summary. The agent lookup benchmark is recorded in the
  [active plan](2026-12-01-agent-lookup-engine-plan.md).
- Startup instructions point to that plan. Plain search and reading remain
  the default, and new cockpit features are paused.

---

## Working Copies release comparisons (2026-12-03)

- Working Copies identifies likely unpacked Python releases from the saved
  inventory. It shows distribution metadata, files omitted from the package,
  source differences and commits ahead of the last recorded upstream.
  Changing the kept copy reverses the comparison. New recommendations for
  these groups ask for review of the specific differences.

---

## Verified scan results (2026-12-03)

- A failed metadata verification now discards the document or copy scan.
  The cockpit keeps serving its last saved results. A verified copy scan
  uses temporary disk space beside the local inventory while comparing copies.

---

## Documents Tab (2026-12-03)

- Search the most recent local business-document listing by name or folder.
  An exact root label narrows the results. Matches show the document handle,
  size, date and cloud-only status. The panel shows listing freshness and
  explains how to create the first listing.

---

## Safe Scans On Mac And Linux (2026-12-03)

### Fixed
- The copy and document scans recognised only Windows cloud and sync
  markers. A full root now skips network and FUSE mounts on Linux (where
  OneDrive is mounted) and macOS file-provider folders; macOS dataless
  placeholders count as cloud-only, so they are never opened or hashed, and
  the macOS hidden flag counts as hidden (`working_copies.stat_attrs`,
  `remote_mounts`).
- `scripts/governance-check.sh` (run by the preflight) accepts a required
  doc under its date-prefixed name, newest first, so it passes again with
  the docs as named. Owner's choice over accepting the gap or adding
  undated alias files.
- Merged the Mac setup handoff (`docs/2026-12-03-mac-setup-handoff.md`).

### Verified
- Both document and working-copy scans passed on the approved Mac and Linux
  folders. Each scan verified zero changes to its metadata root. The active
  plan records the initial Mac stop and the successful retry.

---

## Business Documents By Name, And Linux And Mac Installs (2026-12-03)

### Added
- `python -m backend.lookup documents scan [--verify]`
  (`backend/services/business_documents.py`) lists the business documents
  in every `metadata` root by name, folder, size, date and cloud-only flag,
  opening no file, into `business-documents.sqlite3` beside the index.
- `search` kind `business` searches that listing on every surface (CLI,
  `POST /api/graph/query`, MCP); `repo` names a document root. A search
  without a kind notes how many business documents also match.

### Changed
- `lookup_query.fit` and `clamp_budget` hold the token-budget rule for any
  answer, so the document search cuts its items the same way.

### Fixed
- Tests no longer depend on the developer's global git config:
  `tests/conftest.py` gives every test git an empty one. A global ignore
  file listing `.env` had made a findings test fail on one machine.

### Verified
- Linux and Mac: each has its own clone and environment, passes the backend
  tests and answers lookups.

---

## Merge Of The CNS Line (2026-12-02)

### Changed
- GitHub `main` (CNS API and store, decision proof receipts, and the
  2026-06-29 to 2026-07-08 planning docs) was merged with the agent lookup
  engine work. `AGENTS.md`, `AGENT_QUICKSTART.md` and `START_HERE.md` route to
  both lines; the CNS role history in `docs/2026-12-01-cns-role.md` now
  includes the Phase 2 update and the 2026-07-08 convergence.
- Links to the docs `main` renamed with date prefixes (for example
  `docs/2026-06-24 - tool-permission-matrix.md`) now use the new names.

---

## Working Copies In The Cockpit (2026-12-02)

### Added
- Findings tab: a Working copies section. One card per copy group with the
  verdict, each copy's role, what it has or lacks against the kept copy, who
  made the changes, and the next steps. Actions: Mark current, Clear my
  choice, Keep on purpose, Create task, Dismiss group.
- Command Center: a Working Copies card counting the groups that need a
  decision, red when any is diverged.
- `GET /api/working-copies`, `PATCH /api/working-copies/{fingerprint}` and
  `POST /recommendations/from-working-copy`
  (`backend/services/working_copy_report.py`). The owner's review is kept by
  group fingerprint with the overlap review statuses.
- Next steps are worded against the kept copy: fold each copy's own work into
  it, archive copies with none, push unpushed commits. The cockpit only
  reports; it never moves, merges or deletes a copy.

### Changed
- The Command Center card grid fits its cards instead of four fixed columns.

---

## Working Copies: Who Made The Changes (2026-12-02)

### Added
- `copies scan` now attributes the work each copy holds
  (`backend/services/working_copy_authors.py`).
  - Commits: the author and `Co-authored-by` names (no e-mail addresses).
  - Uncommitted changes and files only one copy has: matched to file edits in
    the Claude Code and Codex session logs on this machine, by path and time
    (from 30 minutes before to 1 minute after the file's time).
  - Each change is labelled `commit record`, `agent session log` or
    `no record`; no record is never read as the owner's.
- From the session logs only paths, times, the agent, the session id and the
  model are stored; the edits found are cached per log, so a log is read
  again only when it changes.
- Optional `agent_logs` in `working-copy-roots.json` chooses the logs; an
  empty list reads none. The attribution is stored in `copy_authors`.

---

## Working Copies: Which Copy Is Current (2026-12-02)

### Added
- `copies scan` now compares the copies in each group and gives a verdict:
  `diverged`, `stale copies` or `in step`, diverged first
  (`backend/services/working_copy_status.py`).
  - Git copies: commits on any local branch that the other copy does not
    hold (its fetched branches count as holding them), plus uncommitted
    changes from `git status` with optional locks off. Nothing is fetched.
  - Other copies: files only in one copy, and files that differ, with the
    newer side. Contents are hashed only in full roots; in metadata roots a
    same-size file with another time is reported as unconfirmed.
  - Linked worktrees of one repository are listed with their branch and
    uncommitted changes, and left out of the verdict.
- Each `folder_copy` finding's detail starts with the verdict. The full
  comparison is stored in `copy_status` in `working-copies.sqlite3`.

### Changed
- The copy scan's git runner passes standard input and treats exit status 1
  as "nothing matched"; a worktree's `.git` pointer file is no longer listed
  as a file.

---

## Working Copies: Copy Inventory (2026-12-02)

### Added
- `python -m backend.lookup copies scan [--verify]` and `copies roots`
  (`backend/services/working_copies.py`).
  - Finds project folders under the roots in `working-copy-roots.json` beside
    the lookup index.
  - Groups copies of one project by main git remote, first commit, or
    matching files (path and size, hashed in full roots), even when folder
    names differ.
  - Stores each group as a `folder_copy` finding.
- Read-only rules:
  - `metadata` roots (OneDrive and business folders) are listed only: no file
    opened, no git command.
  - Cloud-only files are never opened, and secret-looking names are skipped.
  - `--verify` snapshots each metadata root before and after a scan.
- `GET /api/findings` returns folder copies apart, as `working_copies`.

### Changed
- The file findings scan keeps `folder_copy` findings instead of clearing
  every finding.
- Overlap triage and `Create task` answer 409 for a folder copy.

---

## Overlap Size And Outside Work On The Map (2026-12-02)

### Added
- Overview overlap layer (Overlap mode).
  - One amber line for each pair of groups that share overlap findings, as
    thick as their summed scores.
  - Dashed ghost nodes for repositories that are not on the map, and an
    amber ring for overlap inside one group.
  - Tapping a line lists its findings in the Overlap panel
    (`GET /graph/overlap-layer`).
- `Show on map` draws lines between a finding's files or groups, sized by
  its score and labelled "exact copy", "N% shared" or "0.NN similar
  meaning". Files outside the map or the view become dashed ghosts.
- Evidence from Ask or Recommendations whose repository is not on the map
  is still drawn: a ghost joined by a dashed line to a related item that is
  on the map.

### Changed
- Ask responses include `subject`, the handle an Explain traced from.

---

## Ask Through The Lookup Tools (2026-12-02)

### Changed
- Ask answers through the lookup index, using the same read-only tools as the
  agents: a question runs `search`, Explain runs `trace` in both directions,
  and Path runs `trace` with a target. No Graphify process starts per
  question.
- Answers show the lookup status, notes and freshness lines. Evidence rows
  show `repo · path line · kind`, and a trace shows the relation and its
  direction.
- Follow-ups are real Explain requests on a handle, not search text.
  When a name is ambiguous, Ask lists the candidates.
- Clicking an Ask evidence row opens that symbol on the Map (in its file),
  or names the repository when it is not on the map.
- Without a lookup index, Ask returns `LOOKUP_INDEX_MISSING` with the build
  command.

### Removed
- The Graphify output parsers and Ask's evidence filtering against the
  workspace graph, and `run_graphify_ask`.

---

## Evidence By Scope (2026-12-02)

### Added
- Map search: find a file or symbol in the workspace graph and open its
  neighbourhood in Evidence (`GET /graph/search`).
- `Open in Evidence` on an Overview group, `Show neighbourhood` and
  `Expand to two steps` on an Evidence node, and `Whole scope` to go back.
- `GET /graph/evidence`: one scope at a time (the whole graph, one Overview
  group, or a node's neighbourhood of up to 300 nodes).
- `GET /graph/node`: one node's source excerpt, purpose and decision context,
  read when the node is opened.

### Changed
- A workspace past the 15,000-node Evidence cap can still open Evidence for
  one group, a search result or a neighbourhood.
- Evidence nodes no longer carry excerpts, purposes or the full decision
  overlay. On this repository's graph the whole-scope payload fell from
  4.0 MB to 1.7 MB.
- Ask and Recommendations evidence opens the named node's neighbourhood. A
  finding handle (`repo:path`) opens that file, and a file in a repository
  not on the map says so.
- Decision packets read detail only for the evidence nodes they name.

### Removed
- `GET /graph/full`.

---

## Overlap Review On Findings (2026-12-02)

### Added
- Findings tab: the repository-by-check gap matrix and every overlap finding
  from the lookup index's findings scan (`GET /api/findings`).
- `index scan --semantic`: documents with similar meaning, from a local
  Ollama embedding model, stored as `semantic` findings.
- The Map's Overlap mode lists overlap findings and outlines a finding's
  repository groups (Overview) or file nodes (Evidence).

### Changed
- Overlap review uses one ID, the finding's fingerprint, everywhere: review
  status, `POST /overlap/triage` and `POST /recommendations/from-overlap`
  take a fingerprint and read the finding on the server.
- The Command Center counts untriaged overlap findings, shows the findings
  scan's freshness, and opens the Map on the top finding.
- The assistant's overlap context is the agents' `findings` answer.

### Removed
- The old semantic pass: `POST /graph/semantic-pass`, its status endpoint,
  `GET /graph/semantic-edges`, `semantic-edges.json`, the embedding cache,
  the Map's Semantic overlay and semantic tracing, and the Settings control.
  An audit found 4,570 of its 4,645 stored links joined nodes in one file.
- `GET /graph/overlap-summary`, `GET /graph/overlap-report` and the
  browser's overlap grouping and scoring rules.

### Fixed
- Review statuses whose key contained `/` were never saved (the route took
  one path segment).

---

## Agent Lookup Over MCP, HTTP and Command Line (2026-12-01)

### Added
- `POST /api/graph/query`: read-only `search`, `trace`, `impact` and
  `findings` over a local lookup index of each repository's Graphify graph.
  The existing API key and rate limit apply.
- `python -m backend.lookup`: the same four tools on the command line, plus
  `index add/refresh/remove/list` to build the index (the only way to write
  it).
- `python -m backend.lookup mcp`: a read-only MCP server (`graph-lookup`) over
  stdio for Claude Code and Codex. Setup is in `docs/2026-06-16 - integration-guide.md`.
- Every surface uses one request contract, so the same question gets the same
  answer text everywhere. Answers carry `repo:path:line` handles, relation
  and confidence, a status that separates "not indexed" from "nothing
  found", a freshness line, and a token budget.
- `docs/harness/README.md` records the harness decisions.

### Changed
- `mcp==2.3.0` is now a direct dependency (it was already installed through
  `graphifyy[mcp]`).

---

## Semantic Overlap Skips Same-File Pairs (2026-12-01)

### Changed
- The semantic pass no longer stores links between two nodes from the same
  source file. Those nodes share their file's text in the embedding input, so
  they looked alike for a trivial reason and filled nearly every neighbour
  slot. They are now excluded before ranking, so the slots go to links
  between different files. On this repository, 97.8% of the stored links had
  been same-file pairs; links between different files rose from 122 to 496.
- Semantic edge policy version is now 3. Semantic links saved by an earlier
  version are withheld as stale until **Semantic Analysis** is run again.

---

## Graphify Function Boundary And Speed Plan (2026-06-29)

### Added
- Active Graphify CNS speed/function plan:
  `docs/2026-06-29 - Graphify Quantum Speed Execution Plan.md`.
- Boundary doctrine:
  `docs/specs/2026-06-29 - Graphify Function Boundary And Speed Doctrine.md`.

### Changed
- Startup routing now sends CNS/API/store/speed work to the 2026-06-29 plan.
- Older Phase 2/Phase 3 docs are marked as historical when they conflict with
  implemented write lanes, GraphFact importer status, or the authority boundary.

---

## Frontend Production Bundle Serving (2026-06-26)

### Changed
- The Windows launcher now serves an **optimized production bundle** (`vite preview`)
  instead of the Vite dev server. The bundle is minified, pre-bundled, and split
  into cached chunks, so the cockpit loads far faster than the dev server's
  hundreds of on-demand transforms. `launch-cockpit.ps1` rebuilds the bundle only
  when frontend sources are newer than `dist/`, and accepts `-Dev` to fall back to
  the hot-reload dev server while editing the frontend.
- Heavy tabs (Map/cytoscape, Ask, Decisions, Recommendations, Settings, etc.) are
  now **code-split with `React.lazy` + `Suspense`**, so the initial Dashboard load
  no longer pulls in the large Map/cytoscape modules until those tabs are opened.

### Added
- `build:fast` and `preview` npm scripts in `frontend/package.json` for the
  launcher's bundle build/serve path.

## Semantic Analyzer Cold-Start Speed & Insight Diversity (2026-06-26)

### Added
- The embedding cache now **persists to disk** (`workspace/state/embedding-cache.json`).
  The previous in-process cache only sped up re-runs within one backend session;
  the first pass after a restart still re-embedded the whole graph. The cache is
  warmed from disk at startup and saved after any pass that embedded new nodes, so
  a restarted backend reuses unchanged embeddings instead of paying the full cold
  cost. It is rewritten only when a pass adds vectors (a fully-cached re-run skips
  the write).
- `SEMANTIC_EMBED_CONCURRENCY` setting (default `4`, clamped 1–16). Embedding
  batches are now sent to Ollama concurrently instead of strictly serially, so the
  cold first run overlaps inference when Ollama is configured for parallelism
  (`OLLAMA_NUM_PARALLEL`). Cache access is locked; the Ollama call runs unlocked so
  batches genuinely overlap.

### Changed
- Rebalanced the semantic overlap **insight classifier** so `drift_risk` is no
  longer a catch-all. Previously any sparse cross-cluster group containing a single
  high-similarity pair was labelled drift — and because the embedding model's
  baseline cosine similarity is high, nearly everything collapsed to drift. Drift is
  now reserved for its actual meaning: a **same-named artifact** that exists in two
  places and is similar but no longer near-identical (the copies have diverged).
  Sparse high-similarity groups without a same-name signal now distribute across
  `shared_pattern` / `gap_missing_bridge` / `cross_app_similarity` / `low_value` by
  structure (link count and density) rather than raw similarity. Both the heuristic
  summary classifier and the LLM-fallback heuristic were updated consistently.

## Semantic Analyzer Speed (2026-06-26)

### Added
- In-process embedding cache for the semantic similarity pass, keyed by
  `(model, sha256(text))`. Re-runs, threshold/neighbor tweaks, and overlapping
  scopes reuse vectors instead of re-calling Ollama, so only changed nodes are
  re-embedded — the dominant cost of a pass. The status payload now reports
  `embedded_via_model` and `embedded_from_cache`.

### Changed
- The semantic pass resolves source roots once per run and caches each file's
  source window, instead of re-resolving roots and re-reading files for every
  node (many nodes share a file). Cuts the pre-embedding overhead on large graphs.
- `numpy` is now a pinned backend dependency. It was only present transitively;
  without it the similarity step silently fell back to an O(n²) pure-Python
  cosine loop. Pinning guarantees the fast vectorized path on every install.

## CPU-Tier Local Model Tuning (2026-06-24)

### Added
- `OLLAMA_KEEP_ALIVE` setting (default `30m`), sent as a per-request `keep_alive`
  field on the chat and recommendation/triage Ollama calls. Keeps the local model
  resident between interactions so CPU-only machines avoid a multi-second cold
  reload each time. Because it travels in the request body, it works even though
  the launcher never starts the Ollama server itself.

### Changed
- `GRAPH_ESCALATION_DECIDER_TIMEOUT` default raised from 12s to 20s so the local
  routing decision completes on a cold CPU model load instead of silently falling
  back to the file/root heuristic. Only affects users who opt into escalation.

## Relationship Map Second Video Readiness (2026-06-21)

### Added
- Map-local Semantic Analysis run/rerun flow with status polling and Evidence-layer refresh.
- Semantic-link inspector options for canonicalize, bridge/reference, compare, keep separate, and dismiss decisions.
- `Explain next steps with AI` for clicked semantic links, passing exact endpoints, repos, paths, scores, signals, and options to the floating assistant.
- 15,000 visible-node Evidence cap with scope warnings.

### Changed
- Semantic overlap defaults now emphasize an actionable queue instead of dense raw similarity.
- Workspace Scope profile estimates now report selected source files and default-ignored paths without broad 10,000-file cap confusion.
- Duplicate/waste semantic copy now frames links as decision candidates rather than assuming one canonical home.

### Fixed
- Saved-scope rebuilds now allow explicitly included child folders under excluded parent paths.
- Running semantic analysis no longer shows a stale red "not run" alert while work is in progress.

## Windows Semantic Map Closeout (2026-06-21)

### Added
- Native Windows restart helper: `launcher\restart-cockpit.bat`
- `-Restart` support in `launcher\launch-cockpit.ps1` for refreshing the backend and frontend listeners after pulls or code changes
- Semantic Link inspector decision options for clicked bright semantic Evidence links

### Changed
- Windows launcher path is now documented as a usable local review and recording flow
- Demo checklist and recording notes now include Windows smoke commands and the semantic-link inspector walkthrough
- Relationship-map handoff marks this as a Windows-usable owner video verification build

### Verified
- Backend tests: `102 passed`
- Frontend production build: `npm run build`
- Native launcher restart, runtime health, Ollama model detection, current semantic cache, and overlap summary loading on Windows

## Chunk Thirty — Decision Packet View (2026-06-15)

### Added
- `GET /decision-packets/recommendations/{rec_id}` read-only endpoint for recommendation decision packets
- Expandable Decision Packet panel in Recommendation cards
- Markdown copy/export and JSON export for decision packets

### Changed
- Overlap-created recommendations now retain overlap metadata and triage dossier details for future packet review
- Recommendation packets combine evidence provenance, overlap dossier, action plan, related decisions, queued action state, and the existing approval gate

## Chunk Twenty-Nine — Recommendation Action Plans (2026-06-15)

### Added
- Optional `action_plan` on recommendations with canonical target, sources, concrete steps, conservative savings, risks, acceptance criteria, rollback, and open questions
- Implementation Brief sections in Recommendations and Work Queue
- Dry-run note content now includes richer action-plan context when present

## Chunk Twenty-Eight — Overlap Evidence Dossier (2026-06-15)

### Added
- Structured overlap triage dossier: why it matters, per-side purpose, similarities, differences, canonicality signals, and open questions
- Full path context under overlap pair labels in the Map panel

## Chunk Twenty-Seven — Node Provenance Inspector (2026-06-15)

### Added
- Full-graph node inspector provenance: repo, container, path, source location, symbol, kind, language, origin, root, id, purpose, metadata, and safe source excerpt

## Chunk Twenty-Six — Final Owner UI Readiness Sweep (2026-06-15)

### Added
- Final live browser walkthrough evidence across all seven tabs: Command, Ask, Map, Decisions, Recommendations, Work Queue, Settings
- Browser check for real Ask submission returning `Evidence nodes`

### Changed
- Closed the decision-flow polish path as integration complete without adding speculative product-code changes
- Updated `START_HERE.md` and `docs/current-build-pathway.md` to reflect the close-out state

## Chunk Twenty-Five — Confidence and Shipped Evidence (2026-06-15)

### Added
- `scripts/demo-path-smoke.mjs` — dependency-free live smoke check for backend health, graph summary, Ask evidence, decision/recommendation/action queues, overlap report, and rendered Command shell labels
- `docs/2026-06-24 - demo-path-checklist.md` — manual demo path for Command → Ask → Evidence → Map → Decision → Recommendation → Work Queue
- Demo readiness instructions in `docs/2026-06-26 - runbook.md`

### Changed
- Updated `docs/2026-06-19 - video-script-prompt.md` for the seven-tab workflow, Command-first demo path, overlap review workflow, current graph facts, and smoke evidence command

## Chunk Twenty-Four — Decision Command Center (2026-06-15)

### Added
- `Command` tab as the first cockpit tab
- Attention cards for pending recommendations, accepted-not-queued recommendations, dry-run-ready actions, untriaged overlaps, graph freshness, and semantic freshness
- Direct navigation from Command cards into the relevant tab or Map context

## Chunk Twenty-Three — Overlap Triage Workflow (2026-06-15)

### Added
- Durable overlap workflow records with statuses: untriaged, triaged, task-created, dismissed
- Status filters plus dismiss/restore workflow in the Map overlap panel
- Persisted task-created state after creating a recommendation from an overlap pair
- Restored triage verdicts from durable overlap records when Map loads

## Chunk Twenty-Two — Map Mode Polish (2026-06-15)

### Added
- Explicit Map modes: Explore, Trace, Overlap, Review
- Trace mode arms summary path tracing
- Overlap mode opens the semantic overlap workflow
- Review mode groups graph view, type, source, and edge-layer controls

## Chunk Twenty-One — Evidence Navigation (2026-06-15)

### Added
- Clickable Ask evidence nodes that navigate into focused Map context
- Clickable Recommendation evidence chips that navigate into focused Map context
- Map focus notices and soft warnings for missing evidence targets

### Changed
- Backend default CORS now supports both `localhost` and `127.0.0.1` dev origins

## Chunk Twenty — Decision-Flow Foundation (2026-06-15)

### Added
- Shared frontend decision metadata in `frontend/src/domain/decision.ts`
- App-level active cockpit context in `frontend/src/domain/cockpitContext.ts`

### Changed
- Decision vocabulary aligned across docs, UI, and backend expectations
- Legacy or unknown saved classifications render safely and normalize to `monitor` when edited

## Chunk Nineteen — Signal/Noise Filtering + LLM Triage (2026-06-15)

### Added
- Layer 1 heuristics: `sameName` flag per edge pair (basename comparison), `sameNameCount` per group, groups with same-name pairs sorted first and badged `≡ N`, same-name pair rows highlighted amber
- Similarity filter chips (70 / 80 / 85 / 90%) — filter on `maxSimilarity` so groups with any high-confidence pair stay visible
- "Same-name" toggle chip to isolate filename-matched groups
- `filteredGroups` useMemo derived from `overlapGroups`, used by both panel JSX and `triageAll()`
- `POST /overlap/triage` — LLM triage endpoint: accepts group data, builds structured prompt with same-name hint, calls Ollama `phi4:latest`, returns `{verdict, confidence, reason, action, model}`
- `TriageResult` interface and triage state (`triageResults`, `triaging`) in Map component
- "Triage" per-group button and "Triage All" toolbar button
- Verdict badge (colour-coded red/amber/gray/neutral) with confidence %, reason, and "Next step" action for **all** verdict types
- Task button verb reflects triage verdict: "Task: Merge →", "Task: Review →", "Task: Document →"
- `triage_verdict`, `triage_action`, `triage_confidence` optional fields on `CreateOverlapRecommendationRequest`; backend uses them for verdict-specific task title prefix and `proposed_action`

### Fixed
- **Highlight/fade bug**: `edge.faded { opacity: 0.03 }` was overridden by the later `edge.semantic-edge { opacity: 0.7 }` rule (equal specificity, last-wins). Added `edge.semantic-edge.faded { opacity: 0.03 }` as a two-class selector to win on specificity.
- **Clear regression**: After clearing a highlighted pair, all 1,988 edges snapped back to 70% opacity simultaneously. Fixed via `sem-browse` browse mode (opacity 0.22) — active whenever the Overlap panel is open but no pair is highlighted.

---

## Chunk Eighteen — Overlap Analysis + Actionable Consolidation (2026-06-14)

### Added
- Cross-cluster semantic edge filtering: isolates the 1,988 cross-repo edges from the 14,501 total; cross-edges are the ones where source and target nodes belong to different clusters
- `overlapGroups` useMemo: groups cross-edges by cluster pair, computes `edgeCount`, `avgSimilarity`, `topPairs` (top 6 by similarity), sorts by edge count
- Overlap Analysis panel in Map tab — toggled by "Overlap (N)" toolbar button
- "Highlight" button per group — dims all non-matching semantic edges on the Cytoscape canvas, brightens the selected pair; "Clear" restores browse mode
- `POST /recommendations/from-overlap` — creates a `mode: "duplicates"` recommendation from overlap evidence without requiring LLM
- "Create Task →" button per group — fires recommendation endpoint and shows ✓ confirmation
- `GET /graph/overlap-report` — server-side overlap computation (reference; frontend computes client-side)
- Real data finding: 14 cluster pairs, 1,988 edges; top pair is AI_BOOTSTRAP.md ↔ docs (771 edges, 80% avg)

---

## Chunk Seventeen — In-Cockpit AI Assistant (2026-06-14)

### Added
- Floating draggable/resizable `AICopilot` overlay panel rendered at App root — visible in every tab without navigation
- Collapsed state: 48×48px circular "AI" button; drag to reposition anywhere on screen; click to expand
- Expanded state: full chat panel with drag-to-move header and bottom-right resize handle
- `POST /chat` — SSE streaming endpoint using Ollama `/api/chat`; cluster-filtered graph nodes prepended as system context
- `GET /chat-config` and `PUT /chat-config` — persist `{system_prompt, model}` to `workspace/state/chat-config.json`
- `_prune_chat_sessions()` — prunes `workspace/state/chat-sessions/` to ≤50 on startup
- "X nodes used" chip on each assistant message shows how many graph nodes were in context
- Panel position, size, and expanded state persisted in `localStorage` (`copilot_pos`, `copilot_size`, `copilot_expanded`)
- Settings → "AI Assistant" section: editable system prompt textarea + model input + Save button

### Design decision
Original plan called for a Chat tab (sixth nav tab). Changed during implementation to a floating overlay panel so the assistant is available without leaving the current tab.

---

## Chunk Sixteen — Knowledge Base Cluster Selector (2026-06-14)

### Added
- `GET /cluster-selection` and `PUT /cluster-selection` — persist active source + cluster toggles
- Source toggles and cluster toggles in Settings → Knowledge Sources panel with select-all/deselect-all
- Cluster-filtered graph context layer for `POST /ask` and recommendation generation
- Map source chip ("X of Y sources active") with click-to-navigate to Settings

---

## Chunk Fifteen — Hardening, Polish, and Help (2026-06-14)

### Added
- Rate limiting via slowapi — 60 req/min per IP; `/health` exempt
- `POST /graph/rebuild` and `GET /graph/rebuild/status` — background graph rebuild with progress tracking
- `ErrorBoundary` per tab — tab errors no longer crash the whole app
- `HelpModal` — `?` header button with keyboard shortcuts, feature guide, and quick-start tips
- Graph rebuild button and token savings estimate in Settings
- `graph_stats` in `/settings/org` response (node count, edge count, last-modified)
- God node gold ring (top-5 nodes by edge weight highlighted in Map)

### Changed
- Session pruning: Ask sessions pruned to ≤50 on startup (was unbounded)

---

## Chunk Fourteen — Cloud Knowledge Base Connectors (2026-06-14)

### Added
- SharePoint + OneNote OAuth connector sync engine
- Background sync from cloud knowledge bases into the graph
- Cloud-source nodes visually distinguished from local nodes in Map
- Sync status and "Sync Now" button in Settings → Connected Sources

---

## Chunk Thirteen — Demo Polish and UX Quality (2026-06-14)

### Added
- Empty states in every tab with guided prompts
- Export JSON buttons in Decisions, Recommendations, and Work Queue tabs
- Graph node/edge count in Settings header
- `Ctrl+K` / `Cmd+K` global shortcut → switches to Ask tab and focuses textarea
- Responsive layout audit — all tabs usable at ≥768px (Android tablet landscape)

### Changed
- Button sizing, card padding, and visual consistency pass across all tabs
- Map: god node gold ring (top hub nodes highlighted)

---

## Chunk Twelve — Real Graph Foundation (2026-06-14)

### Added
- Live `graph.json` from real workspace: 533 nodes, 645 edges
- `demo_mode` flag in `/health` response
- Dismissible demo banner in frontend (stored in `sessionStorage`)
- Core tabs validated against live graph data; Settings validates graph and service status

---

## Chunk Eleven — Shared State / Cross-Device Sync (2026-06-14)

### Added
- Supabase storage backend option for decisions, recommendations, and actions
- Cross-device real-time sync when Supabase is configured
- `created_by` identity field on all records
- Multiple named graphs per organization
- Org settings panel in Settings tab
- `GET /actions?format=uaos` UAOS handoff export endpoint

---

## Chunk Ten — Network-Ready Deployment (2026-06-14)

### Added
- API key authentication gate (`API_KEY` env var; `Authorization: Bearer` or `X-API-Key` header)
- HTTPS via Caddy reverse proxy (`docker-compose --profile https`)
- Graph upload API (`POST /graph/upload`) — no SSH required
- Responsive layout for Android tablet (≥768px media queries)
- Windows Docker Desktop setup guide
- Configurable Ollama URL via `OLLAMA_URL` env var

---

## Chunk Nine — GitHub Packaging (2026-06-14)

### Added
- Environment variable layer (`GRAPH_PATH`, `STATE_DIR`, `CORS_ORIGINS`, `OLLAMA_URL`, `VITE_API_URL`)
- `Dockerfile` and `docker-compose.yml`
- Demo graph with three fictional projects (`cockpit`, `knowledge-hub`, `automation`)
- Clean README (local dev + hosted Docker modes)
- CI on push (GitHub Actions)
- Auth warning in docs

---

## Chunk Eight — Approved Actions (2026-06-14)

### Added
- `POST /actions` and `GET /actions` — action queue records
- Dry-run preview (`GET /actions/{id}/dry-run`) before any execution
- `POST /actions/{id}/execute` — explicit approval gate; writes result + rollback note

---

## Chunk Seven — Steady Work Mode (2026-06-14)

### Added
- `POST /missions` and `GET /missions` — bounded background analysis missions
- Background threading for mission execution
- Progress log per mission
- `POST /missions/{id}/cancel`

---

## Chunk Six — Recommendation Queue (2026-06-14)

### Added
- `POST /recommendations` and `GET /recommendations` — Ollama-backed recommendation cards
- Accept / reject / defer controls in Recommendations tab
- Evidence node inspection links

---

## Chunk Five — Decision Ledger (2026-06-14)

### Added
- `POST /decisions` and `GET /decisions` — persistent decision classifications
- `PATCH /decisions/{id}` — edit or retire a decision
- Map tab badges driven by decision status

---

## Chunk Four — Readable Map (2026-06-14)

### Added
- Cytoscape.js project-level graph view with hub-and-spoke layout
- Click-to-inspect side panel with node summary
- Filters by type, theme, and decision status
- "Why connected?" path tracing between selected nodes
- On-demand drill-down to file level

---

## Chunk Three — Ask Interface (2026-06-14)

### Added
- `POST /ask` — graph-backed Q&A via `graphify query/path/explain`
- Optional Ollama synthesis for natural language answers
- Evidence node list and follow-up question suggestions
- Session transcripts saved to `workspace/state/sessions/`

---

## Chunk Two — App Shell (2026-06-14)

### Added
- FastAPI backend with `/health` endpoint
- React/Vite TypeScript frontend
- Five-tab cockpit shell (Ask, Map, Decisions, Recommendations, Work Queue)
- `scripts/start.sh` launcher (uvicorn + Vite)

---

## Chunk One — Governance Baseline (2026-06-14)

### Added
- `docs/` structure: architecture, risk register, agent inventory, prompt register, tool permission matrix, roadmap, vision, domain language, context map
- `project-control.yaml` with risk tier and governance level
- `docs/standards/` and `docs/policy/` governance documents
- `AI_BOOTSTRAP.md` and `START_HERE.md`
