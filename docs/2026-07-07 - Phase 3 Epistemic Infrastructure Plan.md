# Phase 3 — Epistemic Infrastructure Plan

**Date:** 2026-07-07
**Status:** Planning — owner approval needed before implementation begins
**Owner:** Adam Goodwin
**Budget class:** Strategic
**Plan type:** Multi-chunk implementation plan

---

## Framing

This is **not** a neurological system upgrade. This is an epistemic infrastructure hardening pass.

The CNS is an **epistemic institution**:

| Role | Repo | What it does |
|---|---|---|
| Citation library + provenance index | Graphify (this repo) | Knows everything, approves nothing |
| Judiciary | GAIL OS / executive layer | Issues authority, validates, governs |
| Executive office | Freedom / cognitive layer | Proposes missions from evidence |
| Field team | AG Operations | Executes in the real world |

The value of this system over any biological analogue is in the properties brains do not have: auditability, contractual authority, approved write lanes, and traceable belief updates. Design decisions must optimize for those properties, not for emergent holism.

**Engineering principle for this plan:** Minimum surface area, maximum depth. Each chunk adds one thing, fully. No chunk may leave the store, API, or test suite in a weaker state than it found it.

---

## What This Plan Does Not Change

Before reading the chunks, internalize these hard constraints. Any agent or session working from this plan must check this list before proposing changes.

- **No new HTTP write lanes** without a reviewed ADR and update to the 20D contract (`docs/specs/2026-06-28 - Graphify CNS Connectome Contract.md`). The five approved write lanes are the floor; they are not a checklist to add to without design review.
- **One partial exception — Chunk A:** Hebbian Weighting adds an internal side-effect write triggered by read queries. This is not a new external write endpoint, but it is a new write pattern. ADR-010 must be authored and approved before Chunk A ships.
- **No frontend UI changes** unless a chunk explicitly requires a new operator surface. The relationship map is video-ready (owner sign-off 2026-06-21). Leave it alone unless a regression appears.
- **No entity_embeddings activation.** The `entity_embeddings` table is reserved for Phase 3+ post-M365 stabilization. Do not populate it, do not add routes for it.
- **No modifications to existing tables** — only additive changes (new tables, new columns on new tables, new indexes). The existing schema shape is a production contract.
- **No CNS Sidecar** until AG Operations P1 gate (base stability) is confirmed.
- **Cross-repo topology is in flux.** Freedom and GAIL OS may merge or reorganize. All external contracts in this plan are published as **interface specifications** on the CNS side only. Do not assign implementation chunks to Freedom, GAIL OS, or AG Operations repos from this plan. The consuming side implements against the published contract when it is ready.

---

## Current Baseline (2026-07-07)

| Metric | Value |
|---|---|
| Entities | 12,687 |
| Relationships | 19,477 |
| Tests passing | 331 |
| p95 latency (all queries) | < 0.3ms |
| Approved write lanes | 5 (20D contract) |
| CP-1 (Freedom → GAIL OS call) | Pending — **not a gate for Cluster 1 or Cluster 2** |
| AG Operations base | 2 chunks from stable — **gate for Cluster 3 and Sidecar** |
| Relationship map UI | Video-ready (2026-06-21) |

The relationship map plan (`docs/relationship-map-plan.md`) is the active plan for visualization/UI work. This plan governs CNS substrate work only. They do not overlap.

---

## Priority Sequencing

```
Cluster 1 — Immediate (no CP-1 or AG Operations gate)
  A. Hebbian Weighting
  B+C. Invariant Monitoring
  D. Temporal Entity Memory   ← time-sensitive: cheapest before the store scales

Cluster 2 — Medium-Term (shape the Phase 3 API surface)
  E. Peripheral Event Push
  F. Connectome Query Language

Cluster 3 — Phase 3/4 Gated (requires other systems first)
  G. Living Concept Nodes
  H. Cross-Domain Entity Fusion
  I. Cloud Folders as Native Communities

Deferred
  CNS Sidecar — revisit after AG Operations P1 gate
```

---

## Cluster 1 — Immediate

These three chunks can ship in any order. None requires CP-1. None requires AG Operations base. All are additive and non-breaking.

---

### Chunk A: Hebbian Weighting

**Goal:** Relationship weights that strengthen from use and decay over time, making the graph self-organizing around actual query patterns rather than static extraction weights.

**Why this matters (epistemic framing):** A citation library where heavily cited relationships surface more prominently is strictly more useful than one where all citations carry equal weight. The `weight` column already exists on `relationships` — it is just never updated after extraction. This chunk makes it live.

**Current context:** `relationships.weight REAL NOT NULL DEFAULT 1.0` — set at extraction time by `cns_store/importer.py` and never modified. All six read query patterns in `cns_store/queries.py` return relationships without recording co-occurrence patterns.

**Design:**
- Add `co_query_count INTEGER NOT NULL DEFAULT 0` and `last_queried_at TEXT` to `relationships.metadata_json` (no schema migration — metadata_json absorbs this without a DDL change).
- Add a `cns_store/hebbian.py` module that records co-query events and recomputes weights using a decay function: `weight = base_weight * (1 + log(1 + co_query_count) * HEBBIAN_FACTOR) * decay(last_queried_at)`.
- Wire into `cns_api/` as a post-query hook — called after the six read endpoints return, not blocking the response. Failed weight updates must not fail the read.
- Decay schedule: configurable via `HEBBIAN_DECAY_DAYS` env var (default: 90 days). No decay for relationships queried within the last 7 days.
- **No new external HTTP endpoint.** This is an internal side-effect write from read operations.

**ADR required:** ADR-010 — "Internal side-effect writes from read query middleware." Must be authored and approved before this chunk ships. The 20D contract must be updated to note this pattern.

**Acceptance criteria:**
- [ ] `co_query_count` increments on each query that returns a relationship
- [ ] `weight` is recomputed after a configurable threshold of co-queries
- [ ] Decay function reduces weight for relationships not queried in `HEBBIAN_DECAY_DAYS`
- [ ] Failed weight update does not fail the read query (async or fire-and-forget)
- [ ] ADR-010 authored and linked from 20D contract
- [ ] `HEBBIAN_FACTOR` and `HEBBIAN_DECAY_DAYS` documented in deployment config table

**Files expected to change:**
- `cns_store/hebbian.py` (new)
- `cns_store/queries.py` (post-query hook injection points)
- `cns_api/routes/` (hook wiring)
- `docs/specs/2026-06-28 - Graphify CNS Connectome Contract.md` (ADR-010 reference)
- `docs/` (ADR-010 file)

**Risk:** Low. The write is internal and non-blocking. The read path is unchanged if the hook fails.

**Test expectations:** Unit tests for co-query increment, weight recomputation, and decay function. Integration test: query entity A repeatedly; verify `weight` on returned relationships increases; verify weight decays after simulated stale time.

**Stop condition:** ADR-010 rejected → redesign the hook approach before proceeding.

---

### Chunk B+C: Invariant Monitoring

**Goal:** Proactive structural health signals on the health endpoint plus automated `StaleClaimCandidate` creation when invariants break.

**Why this matters (epistemic framing):** A citation library with broken provenance chains (references that lead nowhere, authorities with no jurisdiction) silently produces wrong answers. These faults must surface as first-class signals, not remain hidden until a query hits them.

**Current context:** `cns_store/stale_claim_executor.py` exists but has no systematic detection feeding it. `GET /api/cns/health` returns only liveness. `StaleClaimCandidate` entities exist in the schema but are created manually.

**Design:**
- Add `cns_store/invariant_checker.py` with five structural checks:
  1. **Orphaned EvidencePackets** — EvidencePacket entities whose source_id foreign key resolves to a non-existent entity
  2. **Broken authority chains** — entities with `kind=connector` that have no outgoing `GOVERNS` relationship
  3. **Domain-less entities** — entities with `kind=connector` that `domain_mapping` cannot resolve to a domain entity
  4. **Disconnected clusters** — clusters with zero inter-cluster relationship edges (gap triage complement)
  5. **Stale extraction** — last `admin/ingest` run is older than `INVARIANT_STALE_DAYS` (default: 7)
- Each check produces a `InvariantViolation(check_name, entity_ids, severity, detail)` object
- Critical and warning violations are written as `StaleClaimCandidate` entities via the existing `cns_store/stale_claim_executor.py` write path
- Expand `GET /api/cns/health` to include an `invariants` section: `{last_checked, violation_counts_by_severity, checks_passing}`
- Run checks lazily on health endpoint OR via optional background scheduler (configurable via `INVARIANT_CHECK_ON_HEALTH=true`)

**No new write lane required.** `StaleClaimCandidate` creation uses the existing `stale_claim_executor.py` store path, not a new HTTP endpoint.

**Acceptance criteria:**
- [ ] All five checks implemented in `invariant_checker.py`
- [ ] Critical/warning violations produce `StaleClaimCandidate` entities in the store
- [ ] `GET /api/cns/health` returns invariant summary (counts by severity, last_checked timestamp)
- [ ] `INVARIANT_CHECK_ON_HEALTH` env var documented
- [ ] Checks are idempotent — running twice does not double-create StaleClaimCandidates
- [ ] Invariant check failures do not fail the health endpoint (graceful degradation)

**Files expected to change:**
- `cns_store/invariant_checker.py` (new)
- `cns_api/routes/health.py`
- `cns_store/stale_claim_executor.py` (may need a public `create_candidate()` method)
- `cns_store/queries.py` (helper queries for the five checks)

**Risk:** Low. All reads + writes through existing approved store path. Health endpoint already exists.

**Test expectations:** Unit tests for each of the five checks against a small fixture store. Integration test: health endpoint with a store that has known broken authority chains returns expected violation counts.

---

### Chunk D: Temporal Entity Memory

**Time-sensitive: this chunk must be implemented before M365 entity ingestion begins (P3 gate). Schema migrations are additive now, expensive later.**

**Goal:** Entity change history, enabling point-in-time queries and graph evolution analysis.

**Why this matters (epistemic framing):** An epistemic institution that can only answer "what is true now?" is weaker than one that can answer "what was true when this decision was made?" and "what changed between these two extractions?" Chain of custody requires temporal provenance.

**Current context:** No history table exists. Every write overwrites the entity's `updated_at` and `metadata_json`. Graph diffs are not captured.

**Design:**
- Add `entity_states` table (additive migration):
  ```sql
  CREATE TABLE IF NOT EXISTS entity_states (
      id           TEXT NOT NULL PRIMARY KEY,
      entity_id    TEXT NOT NULL REFERENCES entities(id),
      snapshot_json TEXT NOT NULL,
      changed_by   TEXT NOT NULL DEFAULT '',
      changed_at   TEXT NOT NULL
  );
  CREATE INDEX idx_estate_entity ON entity_states(entity_id, changed_at);
  ```
- On every approved write to `entities` (via `importer.py`, `evidence_writer.py`, `operating_knowledge_writer.py`, `gail_os_fact_importer.py`), capture a snapshot of the entity row as JSON into `entity_states`.
- Snapshot capture is synchronous but lightweight (the row is already in memory). Do not snapshot on read-only queries.
- Add `cns_store/temporal.py` with `record_entity_snapshot(entity_id, row, changed_by, db_path)` — called by each writer.
- Add **one new read endpoint** (not a write lane): `GET /api/cns/entity/{id}/history?limit=20` — returns list of `{snapshot_json, changed_by, changed_at}` ordered by changed_at DESC.
- On `admin/ingest` completion, capture a **graph diff summary** in the response: `{new_entities, removed_entities, changed_entities, new_relationships, removed_relationships}`. Store the summary as an `EvidencePacket` entity via the existing evidence write lane.

**Schema migration note:** Apply via `cns_store/schema.py` — add `entity_states` DDL to the existing `SCHEMA_DDL` list so it runs on next `db.init_store()` call.

**Acceptance criteria:**
- [ ] `entity_states` table created on `init_store()`
- [ ] Snapshot captured on every entity write through each writer module
- [ ] `GET /api/cns/entity/{id}/history` returns snapshots ordered by changed_at DESC
- [ ] `admin/ingest` response includes graph diff summary
- [ ] Graph diff summary stored as `EvidencePacket` entity
- [ ] History endpoint paginated with `limit` param
- [ ] Snapshot capture does not slow entity writes by more than 1ms p95 (measure in tests)

**Files expected to change:**
- `cns_store/schema.py` (new table DDL)
- `cns_store/temporal.py` (new)
- `cns_store/importer.py`
- `cns_store/evidence_writer.py`
- `cns_store/operating_knowledge_writer.py`
- `cns_store/gail_os_fact_importer.py`
- `cns_api/routes/admin.py` (diff summary on ingest response)
- `cns_api/routes/` (new `temporal.py` route for history endpoint)

**Risk:** Medium. Schema migration must apply cleanly to existing stores. Existing `db.init_store()` must be idempotent for existing stores (use `CREATE TABLE IF NOT EXISTS`). Snapshot capture adds writes to every entity update — measure write latency before shipping.

**Test expectations:** Unit tests for snapshot capture, history retrieval, and graph diff computation. Integration test: run ingest twice with one changed entity; verify history table has two entries for that entity; verify diff summary reflects the change.

---

## Cluster 2 — Medium-Term

These chunks shape the Phase 3 API surface. Implement after Cluster 1 is stable. Chunk E in particular defines a contract that the executive/governance layer will eventually consume — define it before that layer's repo topology resolves.

---

### Chunk E: Peripheral Event Push

**Goal:** SSE stream that notifies registered consumers when specific entities change, so connected systems can react immediately rather than polling.

**Why this matters (epistemic framing):** A citation library where external systems must poll for new citations is slow. One where citations push notifications to registered readers is fast. The difference between polling and push is the difference between a library you visit and one that calls you when a relevant paper lands.

**Current context:** All CNS consumers poll via HTTP. No subscription or notification mechanism exists. FastAPI supports SSE natively via `StreamingResponse` and async generators.

**Design:**
- Add `cns_store/event_bus.py`: a process-local in-memory event bus. `subscribe(entity_id, queue)` / `publish(entity_id, event)` / `unsubscribe(entity_id, queue)`. Uses `asyncio.Queue` per subscriber.
- Register `event_bus.publish()` calls at each approved write lane's post-write point (similar to Chunk A's hook pattern).
- Add `GET /api/cns/events` SSE endpoint: accepts `entity_ids` (comma-separated) and `event_types` (change, create, delete). Returns SSE stream. Events are JSON: `{entity_id, event_type, changed_at, kind, label}`.
- Connection lifecycle: client connects → subscriber registered → events stream → client disconnects → subscriber cleaned up. Handle disconnects without leaking queue resources.
- Add `POST /api/cns/events/ping` for consumer healthcheck (non-SSE, just returns `{status: "ok"}`).
- No persistence. Event bus is process-local and session-scoped. Missed events are not replayed.

**Published consumer contract (cross-repo interface spec):**

Any consumer (regardless of which repo implements it) must:

```
1. Connect to: GET /api/cns/events?entity_ids=<id1>,<id2>&event_types=change,create,delete
   Authorization: Bearer <CNS_API_KEY> (if key is configured)

2. Receive SSE events:
   data: {"entity_id": "...", "event_type": "change", "changed_at": "ISO8601", "kind": "...", "label": "..."}

3. Handle reconnect: if connection drops, re-register watch from the last received changed_at.

4. Gracefully ignore unknown event_types (forward compatibility).
```

The consumer implementation is out of scope for this plan. The contract is published here. Implement in the executive/governance layer when that repo's topology resolves.

**Acceptance criteria:**
- [ ] `GET /api/cns/events` returns valid SSE stream
- [ ] Events fire within 50ms of entity write (measure in integration test)
- [ ] Disconnected consumers do not cause memory leaks or queue buildup
- [ ] `POST /api/cns/events/ping` returns 200
- [ ] Published consumer contract documented above and in `docs/specs/`
- [ ] SSE endpoint requires `CNS_API_KEY` when key is configured
- [ ] No events are persisted — clearly documented as session-scoped

**Files expected to change:**
- `cns_store/event_bus.py` (new)
- `cns_api/routes/events.py` (new)
- `cns_store/evidence_writer.py`, `operating_knowledge_writer.py`, `gail_os_fact_importer.py` (publish to bus on write)
- `docs/specs/` (new consumer contract spec doc)

**Risk:** Medium. SSE connection management and back-pressure require care. Start with a 100-connection cap (`MAX_EVENT_SUBSCRIBERS` env var). Graceful degradation: if bus publish fails, log and continue — never fail the write for an event.

**Test expectations:** Unit tests for event bus subscribe/publish/unsubscribe. Integration test: write an entity, verify SSE consumer receives the event within timeout. Test disconnection cleanup.

---

### Chunk F: Connectome Query Language (CQL)

**Goal:** A minimal, composable query DSL that formalizes the six existing query patterns, makes queries cacheable by graph fingerprint, and allows named queries to be stored and referenced by OKPs.

**Why this matters (epistemic framing):** The six hard-coded query patterns in `cns_store/queries.py` are CQL written in Python. They cannot be composed, cached, named, or referenced by external records. Formalizing them into a DSL makes queries first-class epistemic artifacts — the citation library can describe its own lookup procedures, and a reasoning layer can reference those procedures by name in its evidence trail.

**Current context:** Six standalone functions in `cns_store/queries.py`. Each accepts specific parameters and returns specific shapes. No shared traversal logic. No caching beyond what SQLite provides. Queries cannot be composed or stored.

**Design (minimal first — do not over-engineer):**

Phase F1 (this chunk): Formalize existing patterns into a named query registry.
- Add `cns_store/cql.py` with a `QueryRegistry` that maps string names to the six existing query functions.
- Add `GET /api/cns/query?name=entity_context&entity_id=X` endpoint. Dispatches to the registered function. Returns the same shape as the direct endpoint.
- Add graph-fingerprint-keyed cache in `cql.py`: `{(name, param_hash, graph_fingerprint): result}`. Invalidate on `admin/ingest` (which changes the graph fingerprint). Cache TTL: 60 seconds or next ingest, whichever comes first.
- Named queries: `entity_context`, `domain_mapping`, `recent_mission_context`, `authority_chain`, `entity_neighborhood`, `validate_connector` — the six existing patterns.

Phase F2 (future, not this chunk): Composable DSL syntax with a simple parser. Deferred — do not build until Phase F1 is stable and a second use case demands composition.

**Acceptance criteria (F1 only):**
- [ ] All six query patterns registered in `QueryRegistry`
- [ ] `GET /api/cns/query?name=X&...params` dispatches correctly to all six
- [ ] Cache hits return within 0.1ms for repeated identical queries
- [ ] Cache invalidates on `admin/ingest` completion
- [ ] Named query results are identical to direct endpoint results (regression test for all six)
- [ ] `GET /api/cns/query/list` returns the registered query names and their parameter schemas

**Files expected to change:**
- `cns_store/cql.py` (new)
- `cns_api/routes/query.py` (new)
- `cns_api/routes/admin.py` (cache invalidation on ingest)
- `cns_store/queries.py` (minor: expose parameter schemas for registry)

**Risk:** Low for F1. The existing functions are not changed — only wrapped. Cache invalidation is the main risk (stale results if ingest notification fails). Use conservative TTL (60s) as fallback.

**Test expectations:** Regression tests: all six query patterns return identical results via `/api/cns/query` and via the direct endpoints. Cache test: second call is faster. Invalidation test: run ingest, verify cache cleared.

---

## Cluster 3 — Phase 3/4 Gated

These chunks cannot start until specific gate conditions are met. They are documented here for planning continuity — read them when the gate opens, not before.

---

### Chunk G: Living Concept Nodes

**Gate:** Stable extraction pipeline + LLM inference at ingest is cost-acceptable.

**Goal:** LLM-synthesized abstract concept entities created at extraction time from patterns in the raw graph. Example: if 40 entities across 3 repos all use `retry_with_backoff`, a `RetryPattern` concept node is synthesized and those entities become its children.

**Why:** The graph currently knows files and relationships. Concept nodes would let it know *ideas* — patterns, principles, design decisions — and trace which entities instantiate them. The highest-value epistemic addition after temporal memory.

**Gate conditions:**
- GAIL OS GraphFact extraction pipeline is stable and well-tested
- LLM inference cost per extraction run is acceptable (measure before committing)
- Concept node kind does not collide with any existing entity kind

**Design note when gate opens:** New `kind=concept` entity type. Extraction step (not API write lane). Concept nodes carry `evidence_ids` pointing to the entities that contributed to their synthesis. `cns_store/gail_os_fact_importer.py` is the right extension point — not a new HTTP endpoint.

---

### Chunk H: Cross-Domain Entity Fusion

**Gate:** AG Operations P1 (base stability) — must know what M365 produces before writing entity resolution logic.

**Goal:** Detect when the same real-world entity appears in multiple domains (GitHub `user:alice`, M365 `contact:alice@company.com`, Graphify `entity:alice`) and create a canonical fusion entity that links all of them.

**Why:** Without entity fusion, M365 ingestion (P3) creates a parallel entity graph that shares no nodes with the code graph. Freedom and GAIL OS would see two Alices: a code committer and an M365 contact. Fusion makes them one. This is the prerequisite for the graph to reason across domains.

**Gate conditions:**
- AG Operations P1 complete
- M365 entity schema understood (what fields arrive from contacts, calendar, files)
- Identity resolution strategy chosen (email match? name similarity? explicit linking?)

**Design note when gate opens:** New entity kind `fusion`. New relationship kind `SAME_AS`. Matching is probabilistic — confidence score required. Conflict resolution policy needed (what wins when sources disagree?). No HTTP write lane — fusion runs as part of extraction.

---

### Chunk I: Cloud Folders as Native Graph Communities

**Gate:** Cloud auth model chosen (read-only Microsoft Graph OAuth? Google Drive service account?).

**Goal:** Cloud folders (SharePoint drives, Google Drive folders, OneDrive) as first-class `cluster` labels on entities. Folder permission structures mapped as `GOVERNS` relationships.

**Why:** The graph currently only knows code repos. Cloud folders are where the organization's knowledge lives. Making them native graph clusters means the relationship map can show code AND documents as a unified graph, with permission structures as authority chains.

**Gate conditions:**
- Cloud connector auth model decided (OAuth token, service account, read-only scope)
- Connector read/write boundary defined (read-only only — no write to cloud storage)
- Privacy/sensitivity classification for cloud entity kinds

**Design note when gate opens:** Extend `backend/connectors/` (OneNote connector exists as a pattern). New entity kinds: `cloud_folder`, `cloud_file`, `cloud_permission`. Cluster label = folder hierarchy path. Use existing `ConnectorBase` pattern.

---

## Deferred Items

### CNS Sidecar

**Deferred until:** AG Operations P1 gate is confirmed stable.

**What it is:** A read-only clone of `cns_api/` + `cns_store/` deployed as a Windows-local binary for AG Operations. Zero network latency for local queries. Synced over the direct cable link when connected.

**Why deferred:** AG Operations base is not yet stable. The interface it needs from the sidecar (which query patterns, what latency profile) is not yet defined. Building the sidecar now would create a dependency on an unstable consumer.

**When the gate opens:** Implementation is `write_lanes_enabled=false` config flag + a sync script. Minimal new code. Revisit when AG Operations 2 remaining chunks are complete.

---

## Invariants — Do Not Violate

These are the guardrails this plan operates within. Any chunk that appears to require violating an invariant must stop and seek design review before proceeding.

| Invariant | Source |
|---|---|
| Graphify provides context only. It has no approval authority. | 20D contract |
| Five approved write lanes. No new lane without ADR + 20D update. | 20D contract |
| Extraction pipeline writes. HTTP API reads (+ 5 approved lanes). | 20D contract |
| No raw GraphFact payloads via HTTP. | 20D contract / AGENTS.md |
| Authority chain traceability must be preserved on every entity write. | AGENTS.md |
| Entity embeddings table is reserved — do not populate. | Phase 2 decision |
| Relationship map UI is video-ready — no frontend changes without explicit reason. | Owner sign-off 2026-06-21 |
| Freedom/GAIL OS topology is in flux — define contracts, not repo assignments. | 2026-07-07 planning session |

---

## Cross-Repo Contract Summary

Published interfaces this plan adds to the CNS side. Consuming repos implement when ready.

| Contract | Endpoint | Direction | Consumer side |
|---|---|---|---|
| Entity change events | `GET /api/cns/events` (SSE) | CNS → consumer | Executive/governance layer registers watches |
| Named query dispatch | `GET /api/cns/query?name=X` | consumer → CNS | Any layer that wants composable, cached queries |
| Entity history | `GET /api/cns/entity/{id}/history` | consumer → CNS | Governance/audit surface |
| Invariant health | `GET /api/cns/health` (expanded) | consumer → CNS | Monitoring, runbook tooling |

---

## Startup Instructions for This Plan

For any session picking up this plan:

1. `git status --short`
2. Read `AGENTS.md`
3. Read `START_HERE.md`
4. Read this file
5. Read `docs/specs/2026-06-28 - Graphify CNS Connectome Contract.md` (20D) before touching write lanes
6. Run `bash scripts/governance-preflight.sh`
7. Pick the next incomplete chunk and open only the files listed in that chunk's "Files expected to change"
8. Do not load the relationship map plan or UI docs unless a UI regression is reported

Work in small vertical slices. Run `backend/.venv/bin/python -m pytest tests -q` after each chunk. Run `npm --prefix frontend run typecheck && npm --prefix frontend run build` before declaring any chunk complete (confirms no frontend regressions from backend changes).

---

## Completion Targets

| Chunk | Target state | Gate |
|---|---|---|
| A — Hebbian Weighting | Task complete | ADR-010 authored |
| B+C — Invariant Monitoring | Task complete | None |
| D — Temporal Entity Memory | Task complete | Before P3 M365 ingestion |
| E — Event Push | Integration complete | Consumer contract published |
| F — CQL F1 | Task complete | None |
| G — Concept Nodes | Draft complete | After extraction pipeline stable |
| H — Entity Fusion | Draft complete | After AG Operations P1 |
| I — Cloud Folders | Draft complete | After cloud auth model chosen |
| Sidecar | Not started | After AG Operations P1 |

Project completion is a human decision.
