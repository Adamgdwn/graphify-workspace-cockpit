# Integration Guide

Last Updated: 2026-12-01

This guide covers how external systems — particularly the User AI Operating
System (UAOS) — consume the Graphify Workspace Cockpit API, the shape of the
handoff contract, and what a consumer must validate before proposing a mission.

---

## UAOS Handoff Contract

After a recommendation is accepted, queued, dry-run, and executed inside the
cockpit, the resulting action record becomes available to UAOS as a mission
candidate through the handoff endpoint.

### Endpoint

```
GET /actions?status=executed&format=uaos
```

Requires the same `Authorization: Bearer <key>` or `X-API-Key: <key>` header
as all other non-health endpoints when `API_KEY` is configured.

### Response shape

```json
{
  "schema_version": "1.0",
  "exported_at": "2026-06-14T...",
  "actions": [
    {
      "id": "uuid",
      "source_recommendation_id": "uuid",
      "action_type": "create_note | tag_for_archive",
      "description": "human-readable action description",
      "rec_title": "recommendation title",
      "rec_summary": "2-3 sentence summary from the recommendation card",
      "evidence": ["project-area-id", "..."],
      "confidence": 0.75,
      "risk": "low | medium | high | unknown",
      "proposed_action_text": "concrete proposed action from the recommendation",
      "action_plan": {
        "canonical_target": "optional structured target",
        "concrete_steps": ["optional structured steps"]
      },
      "result": {
        "success": true,
        "file_created": "workspace/state/notes/...",
        "message": "Created ..."
      },
      "rollback_note": "To undo: delete ...",
      "approved_at": "iso timestamp",
      "executed_at": "iso timestamp",
      "created_by": "adam",
      "uaos_mission_hint": {
        "proposed_mission_title": "derived from action description",
        "stop_triggers": [
          "stop before deleting files",
          "stop before external commits",
          "stop before mutating source outside workspace/state/"
        ],
        "approval_level": "A2",
        "files_in_scope": ["evidence nodes that are file paths"],
        "non_goals": ["destructive action", "external service calls"]
      }
    }
  ]
}
```

### Consumer validation requirements

Before a UAOS agent proposes a mission from a handoff record, it **must**
validate all of the following. Fail any check → log reason and stop.

| # | Check | How to fail |
|---|-------|-------------|
| 1 | `result.success` is `true` | Reject failed actions |
| 2 | `confidence >= 0.6` | Reject low-confidence cards |
| 3 | `risk` is `"low"` or `"medium"` | Reject `"high"` or `"unknown"` risk |
| 4 | No `stop_triggers` would be crossed | Parse `uaos_mission_hint.stop_triggers`; fail if the proposed mission would trigger one |
| 5 | Evidence nodes still exist in the current graph | Call `GET /graph/summary` or re-run `graphify query` to confirm the nodes are current |
| 6 | No conflicting decision for the same target | Call `GET /decisions` and check for a newer `archive` or `paused` classification on the same `target_id` |

The validator at `uaos_agent_spine/graphify_handoff.py` (REQ-0050) implements
these checks against locally supplied records. Wire it to the live endpoint
when UAOS begins consuming cockpit actions directly.

---

## Real-time State Synchronisation

The cockpit supports lightweight ETag-based polling. All list endpoints return
an `ETag` response header.

```
GET /decisions      → ETag: "d41d8cd98f00b204e9800998ecf8427e"
GET /recommendations → ETag: "..."
GET /actions        → ETag: "..."
```

A consumer that wants near-real-time state (< 30 seconds) should:

1. Store the last `ETag` value per endpoint.
2. On each poll, send `If-None-Match: <stored-etag>`.
3. If the response is `304 Not Modified`, no change — skip.
4. If the response is `200 OK`, update the stored ETag and process the new body.

Recommended poll interval: **15 seconds** (matches the frontend's built-in
polling). WebSocket upgrade path is documented below.

### Future: WebSocket upgrade

The current polling approach is intentionally simple. If sub-second latency
becomes necessary, a future WebSocket endpoint can be added at
`ws://<host>/ws/events` that pushes `{type: "decisions_changed", etag: "..."}`.
The frontend already uses `useRef`-based ETag tracking that is compatible with
a WebSocket drop-in.

---

## Multiple Named Graphs

The cockpit supports multiple named graph files. The active graph is the one
used by all query, map, and recommendation endpoints.

```
GET /graphs                          # list all available graphs
POST /graphs/{name}/activate         # switch the active graph (no restart needed)
POST /graph/upload                   # upload a new graph.json and activate it
```

A UAOS agent can push an updated repository graph to the cockpit after running
`graphify update` in that repository:

```bash
# 1. Update the repository graph (run from the repository root)
graphify update . --no-cluster

# 2. Push to cockpit
curl -X POST \
  -H "X-API-Key: $COCKPIT_KEY" \
  -F "file=@graphify-out/graph.json" \
  http://cockpit.example.com/api/graph/upload
```

---

## Supabase Storage Backend

When `STORAGE_BACKEND=supabase`, the cockpit stores decisions, recommendations,
actions, and sessions in a hosted Supabase database. The API surface is
identical — no frontend changes are required.

### Setup

1. Create a Supabase project at [supabase.com](https://supabase.com).
2. Run migrations in order:
   ```bash
   psql "$DATABASE_URL" < db/migrations/001_initial.sql
   psql "$DATABASE_URL" < db/migrations/002_recommendation_action_plans.sql
   ```
   You may also use `supabase db push` if your local Supabase project is
   already configured to apply the repo migrations in lexical order.
3. Set env vars:
   ```
   STORAGE_BACKEND=supabase
   SUPABASE_URL=https://your-project.supabase.co
   SUPABASE_KEY=your-anon-or-service-role-key
   ```
4. Start the backend. All existing data remains in the file backend until
   manually migrated.

### Required schema shape

`001_initial.sql` creates the base tables. `002_recommendation_action_plans.sql`
adds the JSONB columns used by current recommendation and action records:

| Table | Required current columns |
|---|---|
| `recommendations` | `action_plan`, `overlap`, `overlap_dossier` |
| `actions` | `action_plan` |

When `STORAGE_BACKEND=supabase`, `/health`, `/settings`, and `/settings/org`
include a `storage` object. If `storage.ready` is `false`, Supabase mode is not
hosted-beta-ready; apply `db/migrations/002_recommendation_action_plans.sql`
before creating recommendations, overlap recommendations, or queued actions.

### Data migration (file → Supabase)

No automatic migration tool is provided. To migrate existing state:

1. Start with both backends available.
2. Export decisions: `cat workspace/state/decisions.json | jq '.[]'`
3. Import to Supabase via the API or SQL.
4. Repeat for `workspace/state/recommendations/*.json` and
   `workspace/state/action-queue/*.json`.

### Row-level security

The Supabase schema has RLS disabled by default. The cockpit's API key
middleware is the auth boundary. Before any public or multi-tenant deployment,
enable RLS and add policies (commented lines in `db/migrations/001_initial.sql`).
Do not expose service-role keys to browser clients.

---

## User Identity

The cockpit resolves the API key to a user name via `config/users.json`.

```json
{ "your-api-key-here": "adam" }
```

Copy `config/users.json.example` to `config/users.json` and add entries.
A key not listed in `users.json` resolves to `"adam"` (single-user default).
Unauthenticated local access resolves to `"local"`.

The `created_by` field appears on all decisions, recommendations, and actions.
The UAOS handoff envelope includes `created_by` so the consuming agent can
filter by who made a decision.

---

## Organisation Settings

```
GET /settings/org
```

Returns the active graph, Ollama endpoint, storage backend, and a list of the
last-seen user identities with timestamps (populated by `GET /decisions` and
other polling calls). Useful for a UAOS agent to confirm the cockpit is reachable
and to check which devices have recently been active.

---

## Stop Conditions

The handoff endpoint is **read-only**. The cockpit never:

- executes actions on behalf of a UAOS agent;
- grants write access to workspace files through the handoff endpoint;
- initiates outbound connections to UAOS.

UAOS pulls from the cockpit; the cockpit never pushes to UAOS.

Before proposing a mission from a handoff record, the UAOS agent must stop for
Adam approval if any of the `uaos_mission_hint.stop_triggers` would be
crossed — even if all other validation checks pass.

---

## Runtime Readiness Endpoint

```
GET /runtime/status
```

Requires the same `Authorization: Bearer <key>` or `X-API-Key: <key>` header
as other non-health endpoints when `API_KEY` is configured.

The response includes:

- `state`: `ready`, `partial`, or `not_ready`
- `backend`, `graphify`, `ollama`, `graph`, `auth`, `storage`, and
  `connectors` status objects
- structured `warnings`
- `next_best_action` for the cockpit UI

Use this endpoint for setup and hosted-beta readiness checks. `not_ready`
means the active graph is missing or invalid. `partial` means the core
workspace can load, but Graphify, Ollama, storage, or connector status needs
operator attention.

---

## Cloud Connectors (SharePoint + OneNote)

The cockpit can ingest cloud knowledge sources into the active graph. Cloud
nodes become first-class graph citizens: they appear in `GET /graph/summary`,
surface as evidence in recommendations, and can be referenced in decisions.

This section covers the governance constraints defined in REQ-0051.

### Connector endpoints

```
GET    /connectors                       # list configured connectors with status
POST   /connectors/microsoft/auth        # start Microsoft device code auth flow
POST   /connectors/microsoft/auth/poll   # poll until sign-in completes
POST   /connectors/{id}/sync             # trigger background sync (202 Accepted)
GET    /connectors/{id}/status           # last sync status and item count
DELETE /connectors/{id}/auth             # revoke token and clear token cache
```

All connector endpoints require the same API key auth as other non-health
endpoints when `API_KEY` is configured.

### Setup

1. **Register an Azure AD app** at [portal.azure.com](https://portal.azure.com) →
   App registrations → New registration.
   - Platform: Mobile and desktop applications
   - Redirect URI: `https://login.microsoftonline.com/common/oauth2/nativeclient`
   - API permissions (delegated): `Files.Read.All`, `Notes.Read.All`
   - No client secret required (public client / device code flow)

2. **Set env vars** in `backend/.env`:
   ```
   MICROSOFT_CLIENT_ID=your-azure-app-client-id
   MICROSOFT_TENANT_ID=common
   ```

3. **Configure connector targets** by copying `config/connectors.json.example`
   to `config/connectors.json` and adding real site URLs:
   ```json
   {
     "sharepoint": {
       "site_urls": ["https://your-tenant.sharepoint.com/sites/team-site"]
     }
   }
   ```

4. **Authenticate** via the Settings tab → Connected Sources → Connect Microsoft
   Account. The device code UI shows a 8-character code and a URL. Sign in on
   any device. The token is cached in `workspace/state/connector-tokens/` and
   refreshed automatically — the code flow only needs to be repeated if the
   token is revoked.

5. **Sync** with the "Sync Now" button in Settings, or call
   `POST /connectors/sharepoint/sync`. The sync runs in the background;
   `GET /connectors/sharepoint/status` returns progress.

### What sync does

- **SharePoint**: discovers drive files in configured site collections (top-level
  listing, up to 200 files per drive). Converts each file to a graph node with
  `source: "sharepoint"`, `site_url`, `file_path`, `modified_at`.
- **OneNote**: lists all notebooks and sections accessible to the authenticated
  user, fetches all pages (up to 100 per section). Converts each page to a
  graph node with `source: "onenote"`, `notebook`, `section`.
- **Ingestion**: new nodes are merged into the active graph. Lightweight
  term-overlap edges connect cloud nodes to existing local nodes where ≥ 2
  shared tokens are found. The merged graph is written as
  `workspace/state/graphs/cloud-merged-{timestamp}.json` and activated
  automatically. The prior graph is not deleted.
- **Deduplication**: nodes are keyed by `source:item_id`. Re-syncing does not
  add duplicates.

### Map tab — cloud node visual distinction

Cloud nodes (`source: "sharepoint"` or `source: "onenote"`) are distinguished
from local nodes in the Map tab by node type color. Existing type badges
(`document` → teal, `note` → amber) already differentiate them from local
`code` nodes (blue).

### REQ-0051 stop triggers (verbatim from UAOS integration spec)

The following actions are outside the scope of cloud connector access and must
never be added without a new governance decision from Adam:

| Stop trigger | Applies to |
|---|---|
| No write, update, delete, or share operations | All Microsoft 365 surfaces |
| No access to email, calendar, Teams, or Planner | All M365 surfaces |
| No admin or tenant settings access | Azure AD, SharePoint admin, Exchange |
| No reading content from accounts other than the authenticated user | SharePoint sites, OneNote notebooks |
| No reading content from sites not listed in `config/connectors.json` | SharePoint only |
| No storing raw page/file content in committed files or the graph | All connectors |

Raw content (document text, page HTML) is used only to compute edges. It is
not stored in the merged graph — only metadata (name, URL, source, timestamps)
is persisted as node attributes.

### Token security

- Token cache: `workspace/state/connector-tokens/microsoft.json` — excluded
  from git via `.gitignore`
- Token is never printed, logged, or committed
- Revoke at any time via Settings → Disconnect Microsoft Account, or
  `DELETE /connectors/microsoft/auth`
- `workspace/state/` is already excluded from git; the connector-tokens
  subdirectory is additionally called out explicitly in `.gitignore` for clarity

---

## Agent Lookup (MCP, HTTP and command line)

Added 2026-12-01 (lookup engine plan, Chunk 7). Coding agents ask code and
document questions through four read-only tools: `search`, `trace`, `impact`
and `findings`. The same request gets the same answer text on every surface.
The request contract is in `backend/services/lookup_tools.py`, and the tool
permissions are in `docs/2026-06-24 - tool-permission-matrix.md`. The cockpit uses the
same index: Ask sends `search` and `trace` requests, and the Findings tab
reads the stored findings, so the owner sees what the agents see.

In the commands below, `<repo>` is the absolute path of this repository and
`<python>` is its backend interpreter: `<repo>/backend/.venv/Scripts/python.exe`
on Windows, or `<repo>/backend/.venv/bin/python` on Linux and macOS.

### Build the index (the only write)

Each repository needs a current `graphify-out/graph.json` (`graphify update .`).
From `<repo>`:

```bash
<python> -m backend.lookup index add /path/to/some-repo        # name defaults to the folder name
<python> -m backend.lookup index add /path/to/other --name other
<python> -m backend.lookup index refresh                       # rebuild every indexed repository
<python> -m backend.lookup index list
```

The index is written to `<state>/lookup-index.sqlite3`. That is
`workspace/state/` unless `STATE_DIR` is set, and the index refuses synced
folders such as OneDrive. It is derived data: delete it and run `index add`
again at any time. Index only repositories you trust, because their names and
docstrings reach the agent's context.

### Findings: overlaps and gaps

`findings` answers from the last scan, so run one after building or
refreshing the index:

```bash
<python> -m backend.lookup index scan       # about 10 s for 14 repositories once files are cached
<python> -m backend.lookup findings overlap
<python> -m backend.lookup findings gap
<python> -m backend.lookup index baseline   # mark today's findings as known
<python> -m backend.lookup findings overlap --all   # include known findings
<python> -m backend.lookup index scan --semantic    # add documents with similar meaning (needs local Ollama)
```

- **What the scan reads.** Each indexed repository's tracked text files
  (`git ls-files`), for hashing only. It skips binary, generated and files
  over 1 MB, and it never opens names that look like secrets (`.env*`, keys,
  certificates, `*secret*`, `*credential*`). Only hashes, locations and
  scores are stored.
- **Overlap methods,** strongest first:
  - `exact_file`: identical files.
  - `exact_section`: identical Markdown sections.
  - `token_clone`: one copied code block of about 100 tokens or more, reported
    once with every file that holds it.
  - `near_duplicate`: documents that share at least half of the smallest
    copy.
  - `semantic` (only with `--semantic`): two documents in different
    repositories that say similar things in different words. Neither tier
    above lists them together, each is among the other's three most similar
    documents, and their cosine similarity is at least 0.92.
  - Each overlap comes with a suggested action.
- **The semantic tier.**
  - It needs Ollama running on this machine with `nomic-embed-text`
    (`ollama pull nomic-embed-text`). `OLLAMA_URL` (default
    `http://localhost:11434`) must be a loopback address; anything else is
    refused, so document text never leaves the machine. `--model` picks
    another embedding model.
  - The first run embeds the first 8,000 characters of every document. On a
    CPU-only machine that took 41 minutes for 1,308 documents in 14
    repositories. Vectors are cached in `embedding-cache.sqlite3` beside the
    index, so later scans embed only changed text (74 s in all, the same
    day).
  - If Ollama is not running, the scan still stores the other tiers, and
    its record says why the semantic tier did not run.
- **Gap checks.** On by default: `graph_current`, `readme`,
  `agent_instructions`, `tests` and `graph_not_committed`. Opt-in:
  `graph_hook`, `ci` and `license`.
- **Manifest.** Change which checks apply in `findings-manifest.json` beside
  the index:

  ```json
  {"repos": {"my-site": {"skip": ["graph_not_committed"], "add": ["ci"]}}}
  ```

  An unknown check name stops the scan, so a typo cannot quietly turn a check
  off.
- **Baseline.** `findings-baseline.json` beside the index holds the
  fingerprints recorded by `index baseline`. Answers then show only findings
  that are not in it.
  - An overlap's fingerprint comes from its method and the files involved.
    Editing a copy keeps the fingerprint; a new copy of the same block makes
    a new finding.
- **Cockpit.** The Findings tab shows the repository-by-check matrix and every
  overlap, filtered by method and repository, with known (baseline) and
  dismissed findings hidden until asked for. It reads `GET /api/findings`:
  the same stored scan, not cut to a token budget, each finding with a `known`
  flag. "Dismiss as intended" saves a review status through
  `PATCH /overlap/status/{fingerprint}`, so the fingerprint is the finding's
  one ID in the page and in the status store. `POST /overlap/status/bulk`
  (`{"keys": [...], "status": ..., "note": ...}`) sets one status on many
  findings and returns each one's earlier record as `previous`;
  `POST /overlap/status/restore` (`{"previous": {...}}`) puts those back.
  The 3D map's repeated-code view uses them for "This is intended" and Undo.
- **Map and review.** The Map's Overlap mode shows the same findings (known
  ones left out) with `Show on map`, which outlines the finding's repository
  groups or file nodes. `Triage` (`POST /overlap/triage` with
  `{"fingerprint": ...}`) asks the local Ollama model to classify the
  finding from its method, detail and paths; file contents are not sent.
  `Create task` (`POST /recommendations/from-overlap` with the fingerprint
  and an optional triage result) makes a recommendation. Both read the
  finding from the index and answer 404 for an unknown fingerprint.

### Copies of a project across folders

The copy scan finds every copy of a project under the folders you list, even
when the names differ, and stores each group as a `folder_copy` finding.
List the roots in `working-copy-roots.json` beside the index:

```json
{"roots": [
  {"label": "profile", "path": "C:/Users/me", "mode": "full", "exclude": ["go/pkg"]},
  {"label": "cloud", "path": "C:/Users/me/OneDrive - Example", "mode": "metadata"}
]}
```

```bash
<python> -m backend.lookup copies roots          # check the roots and modes
<python> -m backend.lookup copies scan --verify  # the tune-up; --verify snapshots each metadata root before and after
```

- **Modes.**
  - `full` (local code folders): files are listed. Read-only git runs in git
    folders, with optional locks and the file-system monitor off. A few
    shared files are hashed to confirm a match.
  - `metadata` (OneDrive and business folders): names, sizes, times and
    attributes only. No file is opened and no git command runs.
- **In any root:**
  - Cloud-only files are never opened.
  - Secret-looking names are skipped.
  - Nothing is written inside a scanned folder.
- **What is skipped.**
  - A full root does not enter synced folders: reparse-point folders on
    Windows, network and FUSE mounts on Linux (rclone or onedriver OneDrive,
    NFS, SMB), and `Library/CloudStorage` and `Library/Mobile Documents` on
    macOS. Cloud-only means Windows' offline and recall attributes, or a
    macOS dataless placeholder; macOS's hidden flag counts as hidden.
  - No root enters dot folders, hidden folders, `node_modules` and similar
    folders, or another root.
- **Projects and copies.**
  - A project is a git folder, or the top-most folder with a build marker.
  - Copies share a main remote (`origin`) or a first commit, or most of their
    files by path and size.
  - Folders with different main remotes are never grouped: they are
    separate projects that share a template.
- **Which copy is current.** The scan then compares the copies in each group
  and prints a verdict, diverged groups first:
  - `diverged`: no copy has all the work. Fold the missing work into one
    copy before archiving any.
  - `stale copies`: one copy (marked `*`) has everything, and the others
    lack some of it. They are candidates to archive.
  - `in step`: no copy has work the current one lacks.
- **How copies are compared.**
  - Git copies in full roots compare commits. A copy's own work is every
    commit on `HEAD` or a local branch. The other copy has that work when it
    holds the commit on any branch, fetched branches included.
  - Uncommitted changes come from `git status` with optional locks off.
    Nothing is fetched.
  - Other pairs compare file listings: files only in one copy, and files
    that differ, with the newer side. Contents are hashed only in full
    roots. In a metadata root a same-size file with another time is reported
    as unconfirmed.
  - Files the git copy's ignore rules exclude do not count.
  - Linked worktrees (marked `~`) are listed with their branch and
    uncommitted changes. The repository's main checkout stands for them in
    the verdict.
- **Who made the changes.** A `who` line follows each copy with work:
  - Commits carry a `commit record`: the author and the `Co-authored-by`
    names.
  - Uncommitted changes, and files only a plain-folder copy has, are matched
    to file edits in the agent session logs by path and time:
    `agent session log` with the agent and model, or `no record`. No record
    is not assumed to be yours; shell commands, other tools and hand edits
    all look alike.
  - The logs read are the Claude Code (`~/.claude/projects`) and Codex
    (`~/.codex/sessions`) folders, unless the roots file lists its own:

    ```json
    {"roots": [...], "agent_logs": [
      {"agent": "Claude Code", "format": "claude", "path": "C:/Users/me/.claude/projects"}
    ]}
    ```

    An empty `agent_logs` list reads none. Only paths, times, the agent, the
    session id and the model are kept, cached per log, so later scans read
    only logs that changed.
- **Timing.** On one profile folder with 66 projects and 50,000 files:
  22 s the first time and 8 s warm for the listing, plus about 5 s to
  compare 8 groups. Reading 3.3 GB of session logs took 7 s once, then under
  1 s.
- **Output.**
  - The listing goes to `working-copies.sqlite3`, each group's comparison
    to its `copy_status` table, and the attribution to `copy_authors`. The groups are in `GET /api/findings` as
    `working_copies`, with the verdict at the start of each detail, and in
    the `findings` tool for agents.
  - Overlap triage and the overlap `Create task` refuse folder copies:
    they are reviewed under Working copies.
- **In the cockpit.** The Findings tab has a Working copies section, and
  the Command Center a Working Copies card counting the groups that need
  a decision.
  - Each group shows its copies with their role (current, suggested to
    keep, holds work, behind, in step, linked worktree, kept on purpose),
    what each has or lacks against the kept copy, who made it, and the
    next steps.
  - Expand **Possibly stale** for the files on either side that differed in
    size or hash and had an earlier modification time at the scan. Candidates
    can appear on both sides of a mixed comparison. Selecting another reference
    reverses the comparison. Equal timestamps leave the order unknown.
  - A folder is flagged when at least two differing shared files under it are
    older on that side and the saved comparison has no newer, tied or unique
    path in that subtree. A single older README therefore stays a file flag.
    Folder flags require two full roots and a pair with zero unverified files.
    A release comparison or outstanding local Git work on the candidate side
    suppresses folder flags, as does an unknown Git upstream on that side.
    Git-history-only pairs have no file-age evidence. Flags describe the
    retained inventory and can be reviewed before a decision to revise or remove a copy.
  - Mark current sets the copy to keep; Keep on purpose stops nudges about
    a copy; Dismiss group hides the group; Create task makes a
    recommendation from the next steps. The review is kept by the group's
    fingerprint, so a copy added or removed starts a new review.
  - API: `GET /api/working-copies`, `PATCH /api/working-copies/{fingerprint}`
    (`current_copy`, `dismissed_copies`, `status`, `recommendation_id`)
    and `POST /recommendations/from-working-copy` (`fingerprint`).
  - The cockpit only reports. Moving, merging and deleting copies stay
    with you.

### Business documents by name

The document scan lists every `metadata` root in `working-copy-roots.json`,
so agents can find a business document by its name or folder:

```bash
<python> -m backend.lookup documents scan --verify          # --verify snapshots each metadata root before and after
<python> -m backend.lookup search "proposal" --kind business  # --repo ROOT limits it to one root
```

- **Names only.** Each file's path, name, size, modified time and whether it
  is cloud-only are listed. No file is opened, so nothing downloads and the
  text of a document is not searched.
- **What is skipped.** Dot, hidden and system files, Office lock files
  (`~$...`), secret-looking names, links, generated folders such as
  `node_modules`, folders the root excludes, and git folders (code is the
  copy scan's).
- **Search.** `search` with kind `business` (CLI, `POST /api/graph/query`
  and MCP alike) ranks exact names first, then names and folders with
  every word (names weigh more), then any word. Handles are
  `root:folder/file.ext`, with size, date and a cloud-only flag. A search
  without a kind or repository adds a note when business documents also
  match.
- **Output.** `business-documents.sqlite3` beside the index, replaced by
  each scan. On one organization folder of about 4,500 documents the scan
  takes under a second.

### MCP server (Claude Code, Codex)

The server runs over stdio from any working directory when `PYTHONPATH` points
at `<repo>`.

Claude Code:

```bash
claude mcp add graph-lookup --scope user -e PYTHONPATH=<repo> -- <python> -m backend.lookup mcp
```

Codex (`~/.codex/config.toml`):

```toml
[mcp_servers.graph-lookup]
command = "<python>"
args = ["-m", "backend.lookup", "mcp"]
env = { PYTHONPATH = "<repo>" }
```

### HTTP

`POST /api/graph/query` on the running backend. The API key applies when
`API_KEY` is set, and so does the app rate limit. The body is one request
selected by `tool`:

```bash
curl -s -X POST http://127.0.0.1:8000/api/graph/query \
  -H "Content-Type: application/json" -H "x-api-key: $API_KEY" \
  -d '{"tool": "trace", "handle": "run_query", "direction": "in", "depth": 2}'
```

Every answer returns HTTP 200, including `not_indexed` and `nothing_found`.
Invalid requests return 422 with the field that failed. The JSON holds the
answer's fields (`status`, `items`, `total`, `truncated`, `freshness`,
`notes`, `budget`, `tokens`) and `text`, the compact form that agents read.

### Command line

```bash
<python> -m backend.lookup search "semantic edges"
<python> -m backend.lookup trace "myrepo:src/app.py:120" --direction in --depth 2
<python> -m backend.lookup trace handler --to helper --repo myrepo
<python> -m backend.lookup impact --file src/app.py --repo myrepo
<python> -m backend.lookup findings gap
```

Add `--json` for the HTTP payload. Add `--index PATH` to use another index
file.

### Reading an answer

- `ok`: the results are listed.
- `nothing_found`: the index covers the question and the answer is empty.
- `not_indexed`: the index has no data (no index, unknown repository, or a
  file that is not in the graph), so the empty answer proves nothing. Fall
  back to reading files.
- `ambiguous`: a name matches several symbols. Repeat with one of the listed
  uids.
- Freshness lines say when a graph or the index is out of date. Matches
  found by name alone across repositories are marked `NAME_MATCH`.
