# File Summaries

Document type: context-saving file guide
Status: current
Owner: Adam Goodwin

This is a short routing guide, not a replacement for source inspection. Open the
target file only when the current task needs its details.

## Root

| Path | Summary |
|---|---|
| `AGENTS.md` | Repo-local agent rules, governance triggers, Graphify policy, and working constraints. |
| `AGENT_QUICKSTART.md` | One-page restart path for agents after clearing or compaction. |
| `START_HERE.md` | Lightweight active-plan router and current pause state. |
| `README.md` | Product overview, local/Docker setup, safety model, and configuration reference. |
| `project-control.yaml` | Selected use case, risk tier, governance level, required docs, and agent controls. |
| `.gitignore` | Keeps generated graphs, runtime state, dependency folders, caches, logs, and env files out of commits. |

## Backend

| Path | Summary |
|---|---|
| `backend/main.py` | Import-compatible FastAPI facade plus remaining graph/settings/recommendation/action/mission/rebuild/overlap behavior. Large file: search first. |
| `backend/app.py` | FastAPI construction, rate limiting, CORS, and API-key middleware registration. |
| `backend/auth.py` | API-key middleware with dynamic config callbacks for tests/runtime patching. |
| `backend/config.py` | Backend path, env, graph, API-key, CORS, and secret-marker defaults. |
| `backend/graph_schema.py` | Shared graph validation and normalization helpers for `nodes`, canonical `links`, and legacy/internal `edges`. |
| `backend/state_store.py` | Atomic JSON write helpers for local persisted state. |
| `backend/storage_status.py` | File/Supabase storage readiness and required-schema-column warnings. |
| `backend/services/graphify_service.py` | Graphify CLI availability, command execution, timeouts, and structured errors. |
| `backend/services/lookup_index.py` | Derived SQLite lookup index over per-repo `graph.json` files: stable node uids, links in both directions, unresolved references, FTS5 search, per-repo freshness meta; one-transaction rebuild per repo. Lives at `LOOKUP_INDEX_FILE` under the state directory and refuses synced folders. Schema 3 adds the findings tables. |
| `backend/services/findings.py` | Findings scan (`index scan`): reads the indexed repositories' tracked text files (hashes only; secret-like names never opened), finds overlaps in tiers (exact file, exact Markdown section, token-clone classes, near-duplicate documents), runs named gap checks against an optional manifest, and replaces its findings (not the copy scan's `folder_copy` findings) in one transaction. Also the baseline file that hides known findings. |
| `backend/services/working_copies.py` | Copy scan (`copies scan`): finds project folders under the roots in `working-copy-roots.json`, lists their files (metadata roots: names, sizes, times and attributes only; no file opened, no git), groups copies by main git remote, first commit or matching files (full roots skip synced folders on Windows, Linux and macOS, and cloud-only files, including macOS dataless placeholders, are never opened), stores the listing in `working-copies.sqlite3` and the groups as `folder_copy` findings. Also the metadata-root snapshot used by `--verify`. |
| `backend/services/working_copy_status.py` | Which copy is current (run by `copies scan`): compares the copies in each group by commits (git copies in full roots; fetched branches count as holding a commit) or by file listing (files only in one copy, newer versions; hashes only in full roots), leaves linked worktrees out of the verdict, gives each group `diverged`, `stale copies` or `in step`, and stores the comparison in the `copy_status` table. |
| `backend/services/working_copy_authors.py` | Who made the changes (run by `copies scan`): commit authors and co-author names for each copy's own commits, and uncommitted or listing-only changes matched by path and time to file edits in the Claude Code and Codex session logs (only paths, times, agent, session and model kept, cached per log); labels each change `commit record`, `agent session log` or `no record`; stores `copy_authors`. |
| `backend/services/business_documents.py` | Business documents by name (`documents scan`): lists every metadata root's files (path, size, time, cloud-only flag; no file opened; dot, hidden, lock, secret-named, generated and git folders skipped) into `business-documents.sqlite3` with a full-text table over name and folder words, and answers `search` kind `business` and the match count noted on unfiltered searches. |
| `backend/services/working_copy_report.py` | The Working copies view (`GET /api/working-copies`): reads the copy inventory read-only, applies the owner's review (current copy, copies kept on purpose, group status) and words the next steps and the Create task recommendation. |
| `backend/services/semantic_findings.py` | Embedding tier of the findings scan (`index scan --semantic`): documents chunked and embedded by a local Ollama model (loopback only), vectors cached by model and chunk hash beside the index, and pairs that are mutual nearest neighbours above a threshold, in different repositories and unexplained by the other tiers, stored as `semantic` findings. |
| `backend/services/lookup_query.py` | Read-only query core over the lookup index: `search`, `trace` (incl. shortest path), `impact` and `findings` (stored scan results, new-only once a baseline exists), plus `findings_report` (every stored finding and the check matrix, unbudgeted, for the cockpit). Answers carry `repo:path:line` handles, relation and confidence, a status (`ok`, `nothing_found`, `not_indexed`, `ambiguous`), freshness per repo, and a token budget with explicit truncation. Never reads source files. |
| `backend/services/lookup_tools.py` | One request contract (`SearchRequest`, `TraceRequest`, `ImpactRequest`, `FindingsRequest`) with strict caps, the tool descriptions, and `run_query`, shared by every lookup surface. |
| `backend/lookup.py` | `python -m backend.lookup`: the lookup command line (queries, plus `index add/refresh/remove/list/scan/baseline`, `copies scan/roots` and `documents scan`, the only index writes) and the read-only `graph-lookup` MCP server over stdio (`mcp` subcommand). |
| `backend/services/evidence_graph.py` | Lookup by ID, adjacency, search ranking and neighbourhood walks over the cockpit's workspace graph, for `/graph/evidence`, `/graph/search` and `/graph/node`. |
| `backend/services/overlap_layer.py` | Sums overlap findings into lines between Overview groups, overlap inside a group, and ghosts for repositories not on the map, for `GET /graph/overlap-layer`. |
| `backend/services/overlap_families.py` | Groups overlap findings by the set of projects holding a copy (families), ranked by extra copies, for the 3D map's repeated-code view (`GET /map/families`). |
| `backend/services/map_refresh.py` | The lookup and copy half of a map rebuild (adds or updates each mapped folder in the index, then compares files) and the `coverage` block saying which chosen folders are mapped and checked, with reasons. |
| `backend/routes/graph_query.py` | `POST /api/graph/query`: the lookup tools over HTTP, behind the API key and rate limit. |
| `backend/routes/findings.py` | `GET /api/findings`: every stored finding with locations and a `known` flag, the repository-by-check matrix and check descriptions, for the cockpit's Findings tab (read-only). |
| `backend/routes/ask.py` | Ask endpoint: maps each Ask mode to a lookup request (search or trace), shapes evidence and follow-ups, and writes session transcripts. |
| `backend/routes/chat.py` | In-cockpit assistant config and SSE chat streaming route. |
| `backend/routes/cluster_selection.py` | Source/cluster selection route and available-cluster/source calculation. |
| `backend/routes/connectors.py` | Microsoft connector auth, sync status, and background SharePoint/OneNote sync routes. |
| `backend/routes/decisions.py` | Decision ledger storage helpers and routes. |
| `backend/routes/runtime.py` | Health and runtime readiness response builders and routes. |
| `backend/connectors/base.py` | Connector item models plus shared graph node/link contract helpers. |
| `backend/connectors/ingest.py` | Merges connector data into active graph files with canonical links. |
| `backend/connectors/sharepoint.py` | SharePoint adapter and graph node conversion. |
| `backend/connectors/onenote.py` | OneNote adapter and graph node conversion. |
| `backend/connectors/microsoft_auth.py` | Microsoft OAuth flow/cache helpers for connector sync. |

## Frontend

| Path | Summary |
|---|---|
| `frontend/src/App.tsx` | Main cockpit shell, tab navigation, shared state, and layout composition. |
| `frontend/src/api/client.ts` | Shared API client for base URL, API key, multipart handling, and auth error copy. |
| `frontend/src/tabs/Dashboard.tsx` | Command Center, workspace readiness, graph health, and attention cards (including Working Copies: copy groups that need a decision). |
| `frontend/src/tabs/Ask.tsx` | Ask flow: answers from the lookup index, evidence handles that open on the Map, and follow-ups that keep their mode. |
| `frontend/src/tabs/Map.tsx` | Cytoscape graph map, filtering, and node detail inspection. Evidence loads one scope at a time (whole graph, an Overview group, or a node's neighbourhood) and reads a node's excerpt when it is opened. Overlap mode opens the overlap findings panel and outlines a shown finding's repository groups or file nodes. |
| `frontend/src/components/MapOverlapPanel.tsx` | The Map's Overlap panel: overlap findings (known ones left out) filtered by method and review status, with `Show on map` and the Command Center hand-off. |
| `frontend/src/components/mapOverlay.ts` | Lines and ghost nodes drawn over the Map: one finding sized by its score, the Overview overlap layer, and dashed lines to work that is not on the map. |
| `frontend/src/components/MapSearch.tsx` | The Map's search box: finds a file or symbol and opens its neighbourhood in Evidence. |
| `frontend/src/domain/evidence.ts` | Evidence scopes, the `/graph/evidence` request path and the `/graph/search` call. |
| `frontend/src/components/OverlapFindingCard.tsx` | One overlap finding with its review workflow (triage, create task, dismiss or reopen), shared by the Findings tab and the Map. |
| `frontend/src/domain/findings.ts` | Finding and review types, method labels and the findings API calls (`/api/findings`, `/overlap/status`, `/overlap/triage`, `/recommendations/from-overlap`). |
| `frontend/src/components/WorkingCopies.tsx` | The Working copies section of the Findings tab: one card per copy group (verdict, copies with role, comparison and attribution, next steps) with Mark current, Keep on purpose, Create task and Dismiss group. |
| `frontend/src/domain/workingCopies.ts` | Copy-group types, role and verdict labels, and the working-copies API calls (`/api/working-copies`, `/recommendations/from-working-copy`). |
| `frontend/src/tabs/Findings.tsx` | Findings tab: the Working copies section, gap check matrix, overlap list filtered by method and repository, known and dismissed toggles, and dismiss/reopen saved by fingerprint. |
| `frontend/src/tabs/Decisions.tsx` | Decision ledger UI. |
| `frontend/src/tabs/Recommendations.tsx` | Recommendation cards, decision packets, accept/reject/defer flows. |
| `frontend/src/tabs/WorkQueue.tsx` | Approval-gated action queue and dry-run/execution status. |
| `frontend/src/tabs/Settings.tsx` | Graph source controls, API key, runtime status, uploads, and connector settings. |
| `frontend/src/components/AICopilot.tsx` | Floating assistant panel with SSE streaming chat. |
| `frontend/src/styles.css` | Global cockpit layout and visual system. |

## Tests And Fixtures

| Path | Summary |
|---|---|
| `tests/fixtures/` | Small graph fixtures for canonical links, legacy edges, and malformed graph validation. |
| `tests/test_graph_schema.py` | Graph normalization and validation contracts. |
| `tests/test_settings_counts.py` | Settings counts across graph relationship shapes. |
| `tests/test_graph_upload.py` | Upload name, size, JSON, node/link, and activation validation. |
| `tests/test_graph_activation.py` | Graph activation contract and failure handling. |
| `tests/test_graphify_service.py` | Graphify service readiness and error contracts. |
| `tests/test_lookup_index.py` | Lookup index build, per-repo rebuild isolation, rollback, stable uids, and the synced-folder guard. |
| `tests/test_lookup_query.py` | Query core tools, statuses (including not indexed), budget truncation, freshness, handle resolution, and stored findings with the baseline. |
| `tests/test_semantic_findings.py` | Semantic tier with a fake embedder: chunking, the loopback-only rule, mutual cross-repository pairs that skip explained files, the vector cache, the status recorded when Ollama is unreachable, and the CLI flag. |
| `tests/test_findings.py` | Findings tiers (exact files and sections, clone classes, near duplicates), winnowing, boilerplate and secret-file skipping, manifest and checks, an end-to-end scan over real git repositories, baseline, and rollback. |
| `tests/test_map_refresh.py` | One rebuild over map, index and copies: skipped, empty, excluded and nested folders, name clashes, kept index projects, progress, failures that keep the map, and the coverage block. |
| `tests/test_findings_review.py` | Overlap triage and recommendations by finding fingerprint (prompt, model fallback, 404 for unknown fingerprints, 409 for folder copies) and the chat overlap context from findings. |
| `tests/test_working_copies.py` | Copy scan: a planted repository, clone, fork, renamed non-git copy and metadata-root copy grouped correctly; no git command or file opened in the metadata root; no secret or offline file hashed; the snapshot unchanged; roots-file validation; remote normalisation; an orphaned worktree's `.git` file not listed; the CLI and the file scan keeping folder copies, with the 11b verdict and stored comparison. |
| `tests/test_working_copy_status.py` | Which copy is current: a repository, a clone behind it, a linked worktree and a non-git backup give `stale copies`; uncommitted work makes the group diverged while git writes nothing (an index-stale file included); a commit the other copy has fetched is not work it lacks; status parsing. |
| `tests/test_working_copy_authors.py` | Who made the changes: planted Claude Code and Codex logs label changes by agent, model and session, or `no record` (a failed patch, an edit too early); co-author names without e-mail; no session text stored; logs re-read only when changed; `agent_logs` validation. |
| `tests/conftest.py` | Settings shared by every test: git runs with an empty global config, so a developer's global ignore file or other settings cannot change what the planted repositories track. |
| `tests/test_business_documents.py` | Business documents: a planted metadata root listed with no file opened (a spy on file opening) and its snapshot unchanged; lock, dot, hidden, secret-named, git-folder and full-root files left out; a cloud-only file flagged; ranking by name and folder, stemming, exact names, root filter; the match note on a code search; the same answer on the API, MCP and CLI; the answer before any scan; no metadata root. |
| `tests/test_working_copy_report.py` | Working copies view and API: the planted diverged group's suggestion, roles and next steps; marking a copy current, keeping one on purpose, dismissing the group, 422 and 404; Create task; the view before any copy scan. |
| `tests/test_lookup_surfaces.py` | Same answer on API, MCP and CLI; request validation; API key; MCP over real stdio; CLI index commands; the cockpit's findings endpoint and review status keys containing `/`. |
| `tests/lookup_fixtures.py` | Two small repository graphs shared by the lookup tests. |
| `tests/test_lookup_benchmark.py` | Measurement harness scoring, transcript parsing, run planning, session isolation flags and the pass threshold. |
| `tests/test_connector_ingest.py` | Connector graph node/link contracts and merge behavior. |
| `tests/test_runtime_status.py` | Workspace readiness endpoint behavior. |
| `tests/test_api_key_auth.py` | API-key middleware behavior. |
| `tests/test_clean_state.py` | Empty-state local persistence behavior. |
| `tests/test_supabase_schema_contract.py` | Supabase schema readiness contract. |

## Scripts

| Path | Summary |
|---|---|
| `scripts/lookup_benchmark.py` | Chunk 8 measurement harness: the same questions through isolated headless Claude Code sessions in four arms (native, Graphify CLI, lookup service, upstream MCP), scored against a private rubric, then summarised against the pass threshold recorded in the plan. |

## Docs

| Path | Summary |
|---|---|
| `docs/context-map.md` | Context routing by task type. |
| `docs/relationship-map-plan.md` | Active concise plan for relationship-map behavior, physical links, overlaps, gaps, and decision overlay. |
| `docs/workspace-scope-and-signal-plan.md` | Completed workspace scope and signal plan; load only for scope/filter history or regressions. |
| `docs/stabilization-plan.md` | Completed hosted-beta stabilization plan and chunk evidence; load only for stabilization history or regressions. |
| `docs/current-build-pathway.md` | Archived 0-to-1 build history; load only for old evidence or regressions. |
| `docs/2026-06-24 - architecture.md` | Full architecture overview and data flow narrative. |
| `docs/ARCHITECTURE_MAP.md` | Concise source routing map for implementation work. |
| `docs/FILE_SUMMARIES.md` | This context-saving guide to important files and generated/local-only paths. |
| `docs/KNOWN_ISSUES.md` | Current known limitations, owner-review gates, and post-stabilization notes. |
| `docs/2026-06-24 - deployment-guide.md` | Hosted deployment and environment guidance. |
| `docs/2026-06-26 - runbook.md` | Operator procedures and smoke checks. |
| `docs/2026-06-24 - manual.md` | User/operator manual. |
| `docs/standards/` | Local engineering, governance, context-hygiene, and ship-ready standards. |

## Generated Or Local-Only

| Path | Summary |
|---|---|
| `graphify-out/` | Generated local repo graph and caches. Ignored; rebuild with `graphify update . --no-cluster`. |
| `workspace/state/` | Local runtime state. Ignored and user-specific. |
| `frontend/node_modules/`, `frontend/dist/`, `frontend/build/` | Dependency and build output. Ignored. |
| `.venv/`, `backend/.venv/`, `__pycache__/`, `.pytest_cache/` | Python environments and caches. Ignored. |
