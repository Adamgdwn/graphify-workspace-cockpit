# Architecture Map

Document type: concise source routing map
Status: current
Owner: Adam Goodwin

Use this file when you need the system shape without loading generated graphs or
large source files. For the fuller narrative, read `docs/2026-06-24 - architecture.md`.

## Runtime Components

| Area | Start Here | Notes |
|---|---|---|
| Backend API facade | `backend/main.py` | Import-compatible `app` facade plus remaining graph/settings/recommendation/action/mission/rebuild/overlap routes. Search route names before opening broad ranges. |
| Backend app/config/auth | `backend/app.py`, `backend/config.py`, `backend/auth.py` | FastAPI construction, runtime paths/env defaults, CORS/rate limits, and API-key middleware. |
| Backend route modules | `backend/routes/` | Extracted route groups for health/runtime, Ask, Decisions, cluster selection, connectors, chat, and graph lookup queries. |
| Graph schema | `backend/graph_schema.py` | Normalizes canonical `links` plus legacy/internal `edges`. |
| Atomic state writes | `backend/state_store.py` | Parent-safe JSON replacement helper used by persisted local state. |
| Storage readiness | `backend/storage_status.py` | File/Supabase readiness and schema-warning checks. |
| Graphify runtime | `backend/services/graphify_service.py` | CLI wrapper, readiness checks, structured Graphify errors. |
| Lookup engine | `backend/services/lookup_index.py`, `lookup_query.py`, `lookup_tools.py`, `findings.py`, `semantic_findings.py`, `working_copies.py`, `working_copy_status.py`, `working_copy_authors.py`, `working_copy_report.py`, `business_documents.py` | Derived SQLite index, read-only query core, the one request contract shared by every surface, the findings scan that fills the overlap and gap tables (with an optional local-embedding tier), and the copy scan that finds copies of a project across folders (`folder_copy` findings) and says which copy is current, how the others differ and who made the changes, with the Working copies view and its next steps; and the names-only business document listing searched with kind `business`. |
| Lookup surfaces | `backend/lookup.py`, `backend/routes/graph_query.py`, `backend/routes/findings.py` | Command line (including the only index writes), MCP server over stdio, `POST /api/graph/query`, and `GET /api/findings` for the cockpit. |
| Cloud connectors | `backend/connectors/` | SharePoint/OneNote auth, adapter node contracts, and graph merge helpers. |
| Frontend shell | `frontend/src/App.tsx` | Seven-tab shell and cross-tab state orchestration. |
| API client | `frontend/src/api/client.ts` | Shared backend requests, `VITE_API_URL`, API-key header, error normalization. |
| Command Center | `frontend/src/tabs/Dashboard.tsx` | Runtime readiness panel and attention cards. |
| Map | `frontend/src/tabs/Map.tsx`, `frontend/src/components/MapOverlapPanel.tsx`, `frontend/src/components/MapSearch.tsx`, `frontend/src/components/mapOverlay.ts`, `frontend/src/domain/evidence.ts` | Cytoscape graph view and drill-down behavior; Evidence reads scopes and search from `backend/services/evidence_graph.py` through `/graph/evidence`, `/graph/search` and `/graph/node`; Overlap mode shows findings and draws their size as lines, with the Overview overlap layer from `backend/services/overlap_layer.py` through `/graph/overlap-layer`; work not on the map is a dashed ghost. |
| Findings | `frontend/src/tabs/Findings.tsx`, `frontend/src/components/OverlapFindingCard.tsx`, `frontend/src/domain/findings.ts` | Gap check matrix and overlap list from the lookup index's findings scan, with review status by fingerprint. |
| Settings | `frontend/src/tabs/Settings.tsx` | Graph activation/upload, API key, Graphify/Ollama/readiness controls. |
| Assistant | `frontend/src/components/AICopilot.tsx` | Floating SSE chat overlay. |

## Data And State

| Data | Location | Commit Policy |
|---|---|---|
| Demo graph | `workspace/demo/graph.json` | Committed fixture. |
| Local user state | `workspace/state/` | Ignored; do not commit runtime state. |
| Lookup index | `workspace/state/lookup-index.sqlite3` (or under `STATE_DIR`) | Ignored derived data; rebuild with `python -m backend.lookup index refresh`. |
| Generated repo graph | `graphify-out/` | Ignored; rebuild locally when useful. |
| Backend env example | `backend/.env.example` | Committed template only. |
| Frontend env example | `frontend/.env.example` | Committed template only. |
| Real env files | `.env`, `backend/.env`, `frontend/.env` | Ignored; do not inspect or commit. |

## Primary Flows

| Flow | Files To Inspect |
|---|---|
| Ask | `backend/routes/ask.py`, `backend/services/lookup_tools.py`, `frontend/src/tabs/Ask.tsx` |
| Graph upload and activation | `backend/main.py`, `backend/graph_schema.py`, `frontend/src/tabs/Settings.tsx`, `tests/test_graph_upload.py`, `tests/test_graph_activation.py` |
| Runtime readiness | `backend/routes/runtime.py`, `backend/storage_status.py`, `backend/main.py`, `frontend/src/tabs/Dashboard.tsx`, `tests/test_runtime_status.py` |
| Recommendation to action | `backend/main.py`, `frontend/src/tabs/Recommendations.tsx`, `frontend/src/tabs/WorkQueue.tsx` |
| Connector ingest | `backend/routes/connectors.py`, `backend/connectors/`, `tests/test_connector_ingest.py` |
| Agent lookup | `backend/services/lookup_tools.py`, `backend/services/lookup_query.py`, `backend/lookup.py`, `tests/test_lookup_query.py`, `tests/test_lookup_surfaces.py`, `backend/services/findings.py`, `tests/test_findings.py` |
| Supabase readiness | `backend/storage_status.py`, `backend/main.py`, `db/migrations/`, `tests/test_supabase_schema_contract.py` |

## Reading Rules

- Search `backend/main.py` before loading large ranges.
- Prefer tests as executable contracts before editing routes.
- Keep `graphify-out/`, dependency folders, and local state out of active
  context unless a task explicitly concerns generated output.
