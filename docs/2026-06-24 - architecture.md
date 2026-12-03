# Architecture Overview

Document ID: ARCH-001
Status: current
Last Updated: 2026-06-15

## Summary

Graphify Workspace Cockpit is a local web application that turns a Graphify `graph.json` into a decision-making surface. The backend exposes graph query, recommendation, decision, action, decision-packet, overlap-review, and AI chat endpoints. The frontend renders a seven-tab cockpit shell (Command, Ask, Map, Decisions, Recommendations, Work Queue, Settings) plus a floating AI assistant overlay that is available in every tab.

## Components

| Component | Technology | Responsibility |
|-----------|------------|----------------|
| Backend API | Python FastAPI | Graph query, recommendation, decision, action, decision-packet, overlap-review, chat, and config endpoints |
| Rate Limiter | slowapi | 60 req/min per IP on all endpoints; `/health` exempt |
| Graphify Adapter | Graphify CLI subprocess | Run `graphify query/path/explain` against user-selected `graph.json` |
| Ollama Adapter | Ollama HTTP API | Local model synthesis for Recommendations, Chat, overlap triage and graph-route decisions (optional — degrades gracefully) |
| Graph Escalation Adapter | Graphify CLI `extract` | Optional elevated graph extraction for selected workspace scopes when explicitly enabled by env |
| Frontend Shell | React/Vite TypeScript | Seven-tab cockpit: Command, Ask, Map, Decisions, Recommendations, Work Queue, Settings |
| Command Center | React tab (`Dashboard.tsx`) | First-screen attention surface for pending recommendations, accepted-not-queued work, dry-run-ready actions, untriaged overlaps, graph freshness, and semantic freshness |
| AICopilot | React component (`AICopilot.tsx`) | Floating draggable/resizable overlay panel; SSE streaming chat; visible in every tab |
| Graph View | Cytoscape.js | Interactive project-level graph, click-to-inspect side panel, on-demand drill-down |
| Cluster Selector | Settings → Knowledge Sources | Source + cluster toggles; filters graph context for Ask, Chat, and Recommendations |
| State Store | JSON files on disk | Decisions, recommendations, actions, sessions, chat sessions, settings, cluster selection |
| Cloud Connectors | SharePoint + OneNote OAuth | Background sync from cloud knowledge bases into the graph |
| Lookup Index | SQLite (WAL, FTS5) | Derived index over each repository's `graphify-out/graph.json`: stable node uids, links in both directions, unresolved references, full-text search, per-repository freshness. Built only by the local `index` command; lives under the state directory, never in a synced folder (`backend/services/lookup_index.py`) |
| Findings Pipeline | Python module | Local `index scan`: overlap tiers (identical files, identical Markdown sections, token clones grouped into clone classes, near-duplicate documents, and with `--semantic` documents of similar meaning from a local Ollama embedding model in `semantic_findings.py`) and named gap checks with a manifest, stored as findings with a stable fingerprint, locations, method, score and suggested action; a baseline file hides known findings (`backend/services/findings.py`) |
| Copy Scan | Python module | Local `copies scan`: project folders under the roots in `working-copy-roots.json` (`full` or `metadata`), grouped into copies of one project by main git remote, first commit or matching files; metadata roots are listed only (no file opened, no git), cloud-only files are never opened, and results go to `working-copies.sqlite3` and `folder_copy` findings (`backend/services/working_copies.py`). Each group is then compared, by commits for git copies in full roots and by file listing otherwise, and given a verdict (`diverged`, `stale copies`, `in step`) stored in `copy_status` (`backend/services/working_copy_status.py`). The work each copy holds is attributed to commit authors, or matched by path and time to file edits in local agent session logs (paths, times, agent, session and model only), and stored in `copy_authors` (`backend/services/working_copy_authors.py`). `GET /api/working-copies` adds the owner's review and next steps for the Findings tab and the Command Center (`backend/services/working_copy_report.py`) |
| Business Document Listing | Python module | Local `documents scan`: every file in the `metadata` roots of `working-copy-roots.json` by path, size, time and cloud-only flag, opening no file (dot, hidden, lock, secret-named, generated and git folders skipped), into `business-documents.sqlite3` with a full-text table over name and folder words; `search` kind `business` answers from it on every lookup surface (`backend/services/business_documents.py`) |
| Lookup Query Core | Python module | Read-only `search`, `trace`, `impact` and `findings` over the index, with budgeted, freshness-stamped answers (`backend/services/lookup_query.py`) |
| Lookup Surfaces | FastAPI route, MCP server (stdio), command line | One request contract (`backend/services/lookup_tools.py`) served as `POST /api/graph/query`, the `graph-lookup` MCP server and `python -m backend.lookup`; the same question gets the same text on each |

## Data Flow

1. User loads cockpit → Command Center fetches current recommendations, actions, overlap status, and graph health signals
2. User asks a question (Ask tab) → backend sends the agents' lookup request (`search` for a question, `trace` both ways to explain a name, `trace` with a target for a path) to the lookup index in-process, returns the answer's status, notes and freshness, its `repo:path:line` evidence handles, and follow-ups
3. User inspects map → frontend renders Cytoscape.js at project/cluster level from `/graph/summary`; Evidence (file level) loads one scope at a time from `/graph/evidence` (the whole graph when it is small, one group, or a node's neighbourhood), search comes from `/graph/search`, and an opened node's excerpt and purpose from `/graph/node`; source chip shows active source count
4. Model generates recommendation → backend runs Ollama prompt against cluster-filtered graph context, writes structured card to `workspace/state/recommendations/`
5. User reviews decision packet → backend assembles recommendation, evidence-node provenance, overlap dossier, related decisions, queued action state, next approval gate, and Markdown export text without mutating state
6. User accepts recommendation → backend writes action record to `workspace/state/action-queue/`; no execution without explicit approval
7. User approves action → backend runs dry-run preview first, then executes on approval, writes result + rollback note to action record
8. User sends a chat message (AI assistant panel) → backend prepends cluster-filtered graph nodes as system context, streams SSE tokens from Ollama `/api/chat`; frontend displays tokens in real time via `ReadableStream`
9. User generates a workspace map → backend asks the local Ollama router for a quick local/elevated decision; local route runs `graphify update --no-cluster`, elevated route runs configured `graphify extract --backend ... --no-cluster`; both routes pass through the same scope filtering and activation path

10. A coding agent asks a code question → its MCP client (or an HTTP or command-line caller) sends one lookup request → the query core reads the lookup index read-only and returns `repo:path:line` handles with relation, confidence, a status (`ok`, `nothing_found`, `not_indexed`, `ambiguous`) and a freshness line, cut to a token budget. Source files are never read. The owner refreshes the index after graphs change with `python -m backend.lookup index refresh`

No sensitive data flows through the backend by default. Graph files remain on local disk. Ollama is the default model call in the data path. If `GRAPH_ESCALATION_ENABLED=true`, selected graph extraction content may be sent to the configured Graphify backend during map generation.

## Boundaries and Non-Goals

- No autonomous commits, pushes, or deletes
- No editing source files from the UI
- No whole-workspace semantic re-extraction from the UI
- File mutations limited to `workspace/state/` except for explicitly approved and dry-run-verified actions
- AI assistant is read-only — it cannot trigger actions, decisions, or mutations

## State File Layout

```
workspace/state/
  decisions.json
  recommendations/          (one JSON file per recommendation card)
  action-queue/             (one JSON file per queued action)
  sessions/                 (Ask session transcripts — pruned to 50)
  chat-sessions/            (AI chat session records — pruned to 50)
  chat-config.json          (system prompt + model for AI assistant)
  cluster-selection.json    (active source + cluster toggles from Chunk 16)
  overlap-status.json       (overlap review states, keyed by finding fingerprint)
  settings.json
  graph-rebuild-status.json (background rebuild job state)
  lookup-index.sqlite3      (derived lookup index; delete and rebuild with `python -m backend.lookup index`)
```

## Data Contracts

**Decision record:** id, target_type, target_id, classification, rationale, evidence, created_at, created_by, status

**Recommendation record:** id, mode, title, summary, evidence, confidence, risk, effort, proposed_action, optional action_plan, optional overlap metadata/dossier, status, created_at

**Action queue record:** id, source_recommendation_id, action_type, description, dry_run_command, approval_required, approved_at, executed_at, result, rollback_note

**Decision packet:** schema_version, recommendation, evidence nodes/provenance, optional overlap dossier, judgement, recommendation_plan, related decisions, queued action state, operator choices, markdown

**Chat config:** system_prompt, model

**Cluster selection:** sources (array of {id, name, enabled}), clusters (array of {id, name, enabled})

**Lookup request:** `tool` (search / trace / impact / findings) plus that tool's fields; see `backend/services/lookup_tools.py`. Unknown fields and out-of-range values are rejected (HTTP 422)

**Lookup answer:** tool, query, status (ok / nothing_found / not_indexed / ambiguous), items (handle, symbol, kind, relation, direction, confidence, score, depth, note), total, truncated, freshness, notes, budget, tokens, text

**Overlap status record:** pair_key (the finding's fingerprint; records from before Chunk 10 are keyed by cluster pair and no longer shown), status (untriaged / triaged / task-created / dismissed), optional triage_result and recommendation_id, timestamps. Triage (`POST /overlap/triage`) and `POST /recommendations/from-overlap` take a fingerprint and read the finding from the lookup index

## Dependencies

| Dependency | Purpose | Required |
|------------|---------|----------|
| Graphify CLI | Graph query/path/explain | Yes |
| Python 3.11+ | Backend runtime | Yes |
| FastAPI + Uvicorn | HTTP server | Yes |
| slowapi | Rate limiting | Yes |
| Node 20+ / npm | Frontend build | Yes |
| React 18 + Vite | Frontend framework | Yes |
| Cytoscape.js | Graph visualization | Yes |
| Ollama | Local model synthesis for Recommendations, Chat and overlap triage | Optional — degrades gracefully |

## Environment Variables

All hardcoded paths and service URLs are configurable via environment variables. See `backend/.env.example` and `frontend/.env.example`.

| Variable | Where | Default | Purpose |
|----------|-------|---------|---------|
| `GRAPH_PATH` | backend | unset | Optional path to graph.json; blank means no active graph yet |
| `STATE_DIR` | backend | `workspace/state` | Persistent state root |
| `CORS_ORIGINS` | backend | `http://localhost:5173` | Allowed frontend origins; include each exact localhost or LAN origin used by browsers |
| `OLLAMA_URL` | backend | `http://localhost:11434` | Ollama server base URL |
| `GRAPH_ESCALATION_ENABLED` | backend | `false` | Enables automatic local/elevated graph generation routing |
| `GRAPH_ESCALATION_BACKEND` | backend | unset | Graphify `extract` backend for elevated map generation |
| `API_KEY` | backend | (unset) | Bearer token for network-facing deployments |
| `VITE_API_URL` | frontend | `http://localhost:8000` | Backend URL for browser requests |

## Authentication

Set `API_KEY` in the backend environment to require `Authorization: Bearer <key>` or `X-API-Key: <key>` on all non-health endpoints. Without `API_KEY`, the backend is open — safe for `localhost` use, not safe for network exposure. See `docs/2026-06-24 - deployment-guide.md` for setup.

## Key Decisions

- ADR-001: Standalone repo rather than Graphify subfolder (GitHub-ready scope, cleaner install path)
- ADR-002: FastAPI over Flask (async, typed, auto-generated OpenAPI docs)
- ADR-003: Cytoscape.js over Sigma.js or D3 (interactive graph workflows, good click/expand model)
- ADR-004: JSON files over SQLite for MVP state (minimal setup, inspectable, Git-friendly; Supabase backend added in Chunk Eleven)
- ADR-005: Env-var configuration over config files (Docker-friendly, no private paths in committed files)
- ADR-006 (Chunk 17): AI assistant as floating overlay panel, not a tab — available in every tab without navigation, draggable and resizable by the user
- ADR-007 (Chunks 20–26): Decision-flow polish stays inside the existing surfaces; Command Center is an attention layer, not a replacement for detailed tabs
- ADR-008 (Chunks 27–30): Ground-level decision evidence should aggregate in read-only packets before mutating workflows; approval and execution remain in existing recommendation and Work Queue controls
- ADR-009: Automatic graph escalation is env-gated and routes through Graphify CLI extraction rather than app-native hosted model adapters
