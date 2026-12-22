# Start Here

Last Updated: 2026-12-22
Status: The agent lookup engine plan is active. Plain search and reading are the default. New cockpit features are paused; the cockpit's look is being unified screen by screen under `docs/2026-12-07-cockpit-design-guide.md` (owner decision 2026-12-07). On 2026-12-08 the owner approved outside connections on the code map and turning the map into a 3D working tool for overlaps and waste (see "The map as a working tool" in the plan; slice M1, the 3D map, built 2026-12-08 and waiting for the owner's look).
Progress: Chunks 0 to 6 task complete, Chunk 7 integration complete (one repository rebuild deferred); Chunk 8 (measurement gate) task complete: no arm met the pre-recorded pass bar (the lookup service used 95% of native tokens, needing 75%; the Graphify CLI arm used 121%), so plain search stays the default, Graphify-first instructions are now optional, and the lookup service stays an optional tool (its `kind` defect fixed); Chunk 9 (findings pipeline for overlaps and gaps) task complete; Chunk 10 (cockpit as a client): slices 10a (Findings tab), 10b (embedding tier) and 10c (overlap review on findings; old semantic pass retired), 10d (Evidence as scoped requests and search), 10e (Ask through the lookup tools) and 10f (overlap size and lines to outside work on the Map) task complete, and Chunk 10 integration complete on 2026-12-03 with the real index built; Chunk 11 (working copies across folders) integration complete on 2026-12-03 with the first real copy scan (slices 11a copy inventory, 11b which copy is current, 11c who made the changes, 11d the Working copies view and Command Center card); Chunk 12 (business documents by name; Linux and Mac installs) integration complete on 2026-12-03; Chunk 13 (safe scans on Mac and Linux, documents in the cockpit) integration complete on 2026-12-03; Chunk 14 (retained, verified inventories) integration complete on 2026-12-03; Chunk 15 (Working Copies release comparisons) delivered from retained inventory; the CNS line from GitHub `main` (CNS API and store, Phase 2 complete 2026-06-28; architectural convergence 2026-07-08, Verandi build pending) merged in on 2026-12-02
Owner: Adam Goodwin

## Fast Startup

This file is the official repo-local place to begin after a restart, clear,
compaction, or day handoff. Use it as the lightweight router. Do not load the
historical build log by default.

1. Run `git status --short`.
2. Read `AGENTS.md`.
3. Read `docs/2026-12-11-session-handoff.md` for the latest shutdown note (the
   2026-12-09 and 2026-12-07 ones came before it). Work directly on `main` on every machine:
   pull before starting, push when a piece of work is done.
4. Read `docs/2026-12-01-agent-lookup-engine-plan.md` (the active plan). Its
   evidence is in `docs/2026-12-01-purpose-audit.md`.
5. Chunks 10, 11 and 12 of the active plan are integration complete: on
   2026-12-03 the real lookup index (13 repositories), its findings scan,
   the first `copies scan --verify` and the first `documents scan --verify`
   (business documents by name; `search --kind business`) were run in the
   owner's own state, and the engine was installed and tested on Linux and
   Mac. Each machine has its own clone, environment and state; see the Mac's
   [setup handoff](docs/2026-12-03-mac-setup-handoff.md). Chunk 13 (safe scans
   on Mac and Linux, documents in the cockpit) is integration complete.
   The Documents tab searches the local listing by name or folder. The
   approved document and copy scans on both machines passed verification
   against their respective metadata roots. The active plan records the
   initial Mac stop and the successful owner-authorized retry. Chunk 14 is
   integration complete. Both machines now serve one verified, retained
   document listing and copy inventory. Chunk 15 explains likely release
   packaging, source differences and outgoing Git work in Working Copies.
   It reads the existing inventories. Use scanner revision `51be090` or
   later for verified refreshes. For routine Windows refreshes, run
   `python -m backend.lookup index refresh`, `index scan`, `copies scan --verify` and
   `documents scan --verify` to bring the cockpit and agents up to date; recording a
   findings baseline (`index baseline`) is the owner's call. The owner's
   roots are in local state (`working-copy-roots.json`).
   `docs/relationship-map-plan.md` is paused; open it only for relationship-map
   history. `docs/session-handoff-2026-06-23.md` is the previous shutdown note.
6. For CNS API, store or speed work (`cns_api/`, `cns_store/`), read
   `docs/2026-06-29 - Graphify Quantum Speed Execution Plan.md`, and
   `docs/specs/2026-06-29 - Graphify Function Boundary And Speed Doctrine.md`
   before changing CNS boundaries, write lanes, context packets or latency
   guarantees. Phase 3 CNS substrate work is planned in
   `docs/2026-07-07 - Phase 3 Epistemic Infrastructure Plan.md`; GAIL OS
   status and Verandi are in `docs/2026-07-08 - Architectural Convergence Handover.md`.
7. Open `docs/workspace-scope-and-signal-plan.md` only for completed scope/signal evidence.
8. Open `docs/stabilization-plan.md` only for completed stabilization evidence.
9. Open `docs/current-build-pathway.md` only when investigating old chunk
   history, validation evidence, or regressions from the original 0-to-1 build.

## State at Pause

Handoff 2026-12-01T11:18:07-06:00: a purpose audit found that the cockpit does
not itself save agent tokens and has no agent-facing interface, that agents use
graph lookups for well under 1% of their file exploration, and that the
workspace-level graph is too large to load. The owner approved a tune-up plus
an agent lookup engine (SQLite index, one query service, agent tools). No code
changed in that session. Details: `docs/2026-12-01-session-handoff.md`.

Merge 2026-12-02: GitHub `main` had 30 commits of CNS work (June and July
2026, built on another machine) that this branch lacked. They were merged
into the lookup-engine work; the two lines share the repository but not
code paths. Their pause notes follow, newest first.

### CNS line: 2026-07-08 convergence

Architectural convergence session complete. No code was modified. Two firm
decisions were made by Adam; a new system was named. See
`docs/2026-07-08 - Architectural Convergence Handover.md` for full detail.

**Decision 1 — GAIL OS is eliminated (final):**
GAIL OS was a function (M365 integration, API gateway) masquerading as a system.
No governance logic was ever built into it. Its functions redistribute: M365
connectors and tool routing into Freedom; constitutional validation into CNS
policy entities applied by Freedom. The 20E spec is superseded — do not
implement. The 20D contract (CNS write lanes) is unaffected.

**Decision 2 — Verandi is the new tactile OS layer:**
Verandi is the name for the operating system / tactile portion now being designed
by a parallel agent in the Freedom workspace. It handles tool access, API
surface, connectors, and execution bridging. Hold this repo's architectural
decisions until Verandi's shape is ready.

**Architecture (converged):**
```
Graphify / CNS  ⟺  Freedom (near-borderless coupling — being designed)
                         ↓
                      Verandi (tactile OS — being built)
                         ↓
                    AG Operations (field execution)
```

**What can build now in parallel:**
- Phase 3 Cluster 1: Chunk B+C (Invariant Monitoring, no gate) — safest entry
- Phase 3 Cluster 1: Chunk D (Temporal Entity Memory) — time-sensitive, before M365 ingestion
- Phase 3 Cluster 1: Chunk A (Hebbian Weighting) — requires ADR-010 first

**Core principle to carry forward:** Functions are not systems. Before creating
any new named layer, verify it has an independent vantage point, authority, and
lifecycle. If not, it is a capability that belongs inside an existing system.

## State at Pause (2026-06-29)

2026-06-29 Graphify function reset:
- Graphify is the CNS relationship-transfer function: facts in, bounded
  relationship memory, context packets out.
- Graphify may write its own relationship memory through approved lanes, but it
  may not approve, authorize, or execute actions.
- Hot-path Graphify work must serve bounded packets, not full graphs,
  extraction jobs, or LLM calls.
- Active plan: `docs/2026-06-29 - Graphify Quantum Speed Execution Plan.md`.
- Boundary doctrine: `docs/specs/2026-06-29 - Graphify Function Boundary And Speed Doctrine.md`.

Next priority for this repo (as of 2026-06-29; see 2026-07-08 pause state above for current):
- GQ-0: land the planning reset and stale-doc routing cleanup.
- GQ-1: align implemented endpoint/write-lane docs with current code.
- GQ-2: design and implement the bounded hot context packet API for Freedom.

Governance note: since 2026-12-03 `bash scripts/governance-preflight.sh`
accepts a required doc under its date-prefixed name (`docs/YYYY-MM-DD -
name.md`, newest first), at the owner's choice, and passes with no errors or
warnings. Before that it failed on those names.

## State at Pause (2026-06-28)

Phase 2 CNS substrate is complete:
- `cns_store/` — SQLite store: entities, relationships, EvidencePackets, OKPs, CharterProfiles, StaleClaimCandidates, GAIL OS GraphFacts
- `cns_api/` — FastAPI HTTP API on port 8001: 6 read endpoints + 5 write lanes
- GraphFact extraction pipeline: `cns_store/gail_os_fact_importer.py` (20E spec)
- 331 tests passing. All p95 SLAs < 0.3ms (SLA: <100ms). CP-5 closed.
- 20D contract: five approved write lanes documented. Extraction-write / API-read boundary enforced.

CP-1 confirmed done (Freedom → GAIL OS POST /api/v1/actions). Next priority per wishlist:
- P1: AG Operations base-stable (2 chunks remaining; blocked on M365 sign-in/auth)
- P2: EvidencePacket and GraphFact feedback loop (now partially implemented;
  use the 2026-06-29 plan before adding or widening write lanes)
- P3: M365 entity ingestion into Graphify (after P1 stable)
- P4: CNS repo migration (tracked debt, not blocking)

Handoff 2026-06-23T09:57:48-06:00 (pre-Phase 2): automatic graph escalation is implemented
behind explicit environment configuration. Map generation now routes through a
local Ollama decision (`local` vs `elevated`) with heuristic fallback. The
cockpit Map/UI and relationship-map plan work from June 2026 is preserved below.

Night closeout 2026-06-20: Adam shot the video and likes the project direction.
The day focused on relationship-map polish, not a rebuild. Pushed commits on
`main` include physical connection brightness/render cleanup, semantic cache
freshness and save fixes, scoped map labels/source metadata, map-specific
recommendation context, workspace scope count summaries, and stricter semantic
actionability. The latest commit is `aa69140 Tighten semantic actionability
filter`. The key product learning is that semantic links must be decision-grade:
raw matches can exist, but bright Evidence links should earn a "so what" reason
and should not light up shared scaffolding, copied governance docs, generic
symbols, extractor vocabulary, or density-only similarity.

Follow-up 2026-06-21: Adam called the semantic-map polish "second video ready."
Map-local Semantic Analysis now starts/reruns directly from Map, polls status,
refreshes semantic edges and summary overlap on completion, and then acts as a
show/hide overlay once current usable semantic edges exist. Same-session polish
fixed Workspace Scope Profile estimates, raised the Evidence/full graph cap to
15,000 visible nodes with warnings, fixed explicit child-folder includes under
excluded parents, narrowed semantic overlap to an actionable queue, and made
clicked semantic links into scrollable decision briefs with signal-aware options.
The latest pass also added `Explain next steps with AI`, which hands the exact
selected semantic link, endpoints, repos, paths, scores, signals, and options to
the floating assistant so it can reason through merge/canonicalize,
bridge/reference, compare, keep separate, or dismiss. Next useful work is owner
review/recording or tiny copy tuning only if Adam spots it.

Owner sign-off 2026-06-19: Adam reviewed the multi-repo Evidence comparison map
and called it "freaking terrific … video ready." The relationship-map path is
owner-approved; future work is polish/tuning (labels, semantic-edge
explanations, map defaults, ignore tuning), not a rebuild or a new broad slice
unless Adam redirects. Two same-day items: (1) shipped clear-map tuning so
multi-repo region labels hold a constant ~18px on-screen size at any zoom
(commit `995adc3`, pushed); (2) refreshed the canonical cross-repo workspace
graph at `Tools/graphify/workspace/out` (was 7 days stale) with an AST-only
incremental `graphify update`, 35,637 → 41,881 nodes, 0 leakage, backup at
`out/graph.json.bak-2026-06-19`. The original Graphify token-saving workflow was
verified intact: the cockpit consumes the same CLI through a subprocess service
boundary and is additive, not a fork.

Shutdown handoff 2026-06-18T22:45:26-06:00: relationship-map Slices 1-5,
semantic/physical layer fixes, video intent recenter, multi-repo Evidence
layout, and inert repo labels are captured. Latest code is pushed through
`f85f43c Label multi-repo evidence regions`; this shutdown documentation is
the only new repo change in the current closeout. Adam liked the new
multi-repo comparison direction and wants to play with it next; the repo labels
still need visual confirmation after a hard refresh or dev-server restart.
Begin next work with owner review and clear-map tuning, not a broad new slice,
unless Adam redirects.

Continuation closeout 2026-06-18T17:37:36-06:00: today's relationship-map,
scope-focus, working-state polish, semantic-overlap copy fix, file-importance
classifier, `Importance Criteria Table` tab, workspace knowledge lens, decision
overlay, and active plan updates are captured here for restart. Do not treat
any validation repo path used during smoke passes as a hard-coded product
target; the fixes are path-generic.

The first 30 build chunks are complete. The cockpit is a working local-first
decision surface with seven tabs (`Command`, `Ask`, `Map`, `Decisions`,
`Recommendations`, `Work Queue`, `Settings`) plus a floating AI assistant
overlay. The prior decision-tool polish path is integration complete and now
archived in `docs/current-build-pathway.md`.

The controlled hosted beta stabilization path in `docs/stabilization-plan.md`
is complete. Chunk 1 is task complete: graph schema handling now
normalizes `links` and legacy/internal `edges`, Settings counts both shapes
correctly, connector ingest emits canonical `links`, and backend contract tests
exist for this slice. Chunk 2 is task complete: Settings now calls
`POST /graphs/{name}/activate`, backend activation tests cover demo/uploaded
graphs plus useful failures, and launcher-compatible smoke validation passed.
Chunk 3 is task complete: Ask/Rebuild now route through a Graphify service
wrapper, structured Graphify errors and readiness status are exposed in backend
and Settings, and Docker backend build installs `graphifyy`. Chunk 4 is task
complete: frontend backend calls now use a shared API client, Settings can save,
test, and clear the browser-local API key, protected-mode 401/403 copy is
normalized, and authenticated plus unauthenticated smoke validation passed.
Chunk 5 is task complete: graph upload now rejects unsafe names, oversized
files, invalid JSON, missing nodes, malformed links, and invalid activation
candidates; uploaded graphs are normalized and written atomically before
activation. Chunk 6 is task complete: local JSON state writes now use
parent-safe atomic replacement through `backend/state_store.py`, clean empty
state tests cover the main persisted file surfaces, and launcher-compatible
smoke validation passed. Chunk 7 is task complete: Caddy now routes `/api/*`
before the frontend catch-all, strips `/api` before proxying to the backend, and
hosted smoke instructions cover `GET /api/health` plus `GET /`. Chunk 8 is task
complete: backend contract coverage now includes API-key middleware behavior
alongside the graph schema, Settings counts, upload, activation, Graphify
service, connector ingest, and clean-state tests; CI now runs backend pytest,
backend compile checks, frontend typecheck, and frontend production build. Chunk
9 is task complete: Supabase schema alignment now has additive migration
`db/migrations/002_recommendation_action_plans.sql`, backend health/settings
surface `storage.ready` and the required migration when schema columns cannot
be verified, and operator docs document migration order plus live-migration
approval boundaries. Chunk 10 is task complete: Command Center now shows a
compact Workspace Readiness panel backed by `GET /runtime/status`, including
Ready/Partial/Not Ready state, backend, Graphify, Ollama, active graph, auth,
storage, connector status, warnings, and next best action. Chunk 11 is task
complete: SharePoint and OneNote graph nodes now use a shared connector contract
with Graphify-compatible grouping fields, connector ingest normalizes cloud
nodes before merge, and connector relationships are canonical `links` that
appear in graph counts and Map full-graph output. Chunk 12 is task complete:
generated Graphify output is ignored and removed from version control, and
short restart/source-routing docs now help future agents avoid generated output
and stale context. Chunk 13 is task complete: backend configuration, app
construction, API-key middleware, storage readiness, and bounded route groups
for health/runtime, Ask, Decisions, cluster selection, connectors, and chat now
live outside `backend/main.py`; `backend.main:app` remains import-compatible and
the backend contract plus live health/runtime smoke checks passed.

Post-plan owner-reported Map toolbar clarity polish is also task complete:
physical/structural, semantic, overlap, trace, view, type, source, and fit
controls are now visible together, while the top mode presets carry clearer
sublabels and hover/focus explanations. The UI polish commit is
`c27d433 Expose map connection controls`.

Scope-focus follow-up is task complete: if the saved scope and active generated
graph do not match, the `Map` empty state now offers a direct `Generate Map`
recovery action and refreshes after the scoped rebuild completes. `Scope` also
distinguishes saved profiles from unsaved draft selections, so changing folders
shows a `Draft` state with a generic derived profile name until saved.
Working-state polish is task complete: page-level loading, rebuild, generation,
and analysis states now use a shared color-matched spinning nuclear/radiation
indicator across Map, Scope, Ask, Dashboard, Decisions, Recommendations, Work
Queue, and Settings.

The June relationship-map plan (`docs/relationship-map-plan.md`) called for a
decision-grade relationship map that shows physical structure, meaningful
connections, overlaps, gaps, and decisions without requiring a full broad graph
payload in the browser. Relationship-map Slices 1-5 are task complete: the
broad Overview now exposes weighted group-to-group physical relationships,
selected groups show connected groups plus gap metadata, Overlap can open a
summary-level server-side overlap panel without loading capped Evidence/full
graph payloads, gap triage now distinguishes root docs, filter-hidden links,
missing extraction, and true isolation with Map inspector actions, and the Map
now has explicit file importance metadata plus a Workspace Knowledge lens and a
static `Importance Criteria Table` tab between Scope and Map. Summary groups
and drilldown/full nodes now carry a compact decision overlay derived from
active decisions, relevant recommendations, and queued actions; selected node
details show that context in the Map inspector.
Owner-reported scope focus fix is also task complete: generated graphs now
carry included/excluded scope metadata, Map blocks stale generated graphs, and
single-repo scopes under the Evidence cap open directly in expanded Evidence
mode. Scope and Map behavior is path-generic; validation examples should not be
treated as fixed repo targets. Owner review then identified a more immediate
workspace-scale map quality issue: file inclusion needs a clearer importance
model so broad maps show decision-grade knowledge and cross-project contracts
instead of dependency type files, generated shims, fixtures, lockfiles, and
ordinary leaf evidence.
`Slice 4 - File Importance And Workspace Knowledge Lens` and `Slice 5 -
Decision Overlay` are now task complete. A 2026-06-18 video intent recenter is
captured in `docs/relationship-map-plan.md`: keep the cockpit Graphify-first,
use the map as a clean concept/community/source-evidence orientation surface,
and keep richer decision features available without turning the default view
into a file dump or dense similarity cloud. Multi-repo Evidence now uses a
comparison layout and inert repo labels instead of a flat grid. At that point,
the next step was owner review of the map.

The completed scope/signal history is retained in
`docs/workspace-scope-and-signal-plan.md`: select a parent folder, represent
repos/projects as a tree, exclude noisy/generated/secret-like paths, hide
low-signal files by default, and keep the cockpit focused on token-saving build
intelligence.

Workspace scope Chunk 1 is task complete as of 2026-06-17T08:55:48-06:00:
`POST /workspace-scope/inspect` now returns a safe read-only tree summary,
applies default exclusion reasons for noisy/generated/state paths, reports
secret-like paths by presence only, and stops expansion at child repo/project
boundaries. Validation passed with backend tests, backend compile checks,
frontend typecheck, and frontend production build. Chunk 2 followed this
backend slice with the Settings Workspace Scope UI.

Workspace scope Chunk 2 is task complete as of 2026-06-17T09:08:55-06:00:
Settings now includes a Workspace Scope panel for parent-folder inspection,
bounded tree counts, include/exclude toggles, visible default-exclusion reasons,
and saved scope profiles through `GET/PUT /workspace-scope`. Validation passed
with governance preflight, backend tests, backend compile checks, frontend
typecheck/build, live workspace-scope API checks, and a Chromium Settings smoke.

Workspace scope Chunk 3 is task complete as of 2026-06-17T10:28:17-06:00:
`POST /graph/rebuild` now prefers a saved workspace scope profile, scans only
de-duplicated included roots, skips explicitly excluded roots, filters noisy,
generated, state, media, and secret-like graph nodes out of the activated
cockpit graph, annotates kept nodes with source-root/scope metadata, activates
the scoped merged graph, and clears stale semantic edges when graph identity
changes. With no saved scope, the existing local repo fallback remains in
place.

Workspace scope Chunk 4 is task complete as of 2026-06-17T10:42:36-06:00:
nodes now receive explicit signal tiers and reasons, default Map graph
responses hide low-signal evidence/hidden nodes, Map shows hidden/excluded
counts, and the operator can temporarily enable the Low Signal layer for
inspection. Post-Chunk 4 warning cleanup is task complete as of
2026-06-17T10:48:34-06:00: FastAPI lifespan, `httpx2` TestClient support, and
Vite manual chunks removed the previously noted backend deprecation and
frontend chunk-size warnings.

Workspace scope Chunk 5 is task complete as of 2026-06-17T11:04:05-06:00:
Map now opens in Overview mode by default, `/graph/summary` uses scoped
repo/project metadata for the parent-folder overview, selected repo/project
drilldown returns root/module summary groups instead of tiny file nodes, and
full graph clustering plus semantic overlap grouping use repo/project identity
for cross-repo readability.

Workspace scope Chunk 6 is task complete as of 2026-06-17T11:09:43-06:00:
Ask evidence is enriched and filtered against the active scoped/signal-aware
graph, chat and recommendation workflows receive compact scope context with
included groups plus hidden/excluded evidence, overlap analysis ignores
low-signal hidden nodes by default, and Recommendation cards show context and
rough token-saving evidence.

Workspace scope Chunk 7 is task complete as of 2026-06-17T11:35:38-06:00:
the video-readiness path was validated against `/home/adamgoodwin/code` with a
saved scoped profile, explicit noisy-folder exclusions, scoped rebuild,
workspace overview, repo/module drilldown, hidden low-signal counts, semantic
overlap groups, and a compact scoped Ask response. The smoke pass also fixed
duplicate raw Graphify node ids during scoped rebuild activation and made
single-repo semantic overlap group by meaningful module areas when community
metadata is absent.

Broad multi-root rebuild follow-up is task complete as of
2026-06-17T12:00:36-06:00: the profile `Adam Code Broad Smoke Scope` selected
`/home/adamgoodwin/code/agents`, `/home/adamgoodwin/code/Applications`,
`/home/adamgoodwin/code/Tools`, and `/home/adamgoodwin/code/Infrastructure`.
`POST /graph/rebuild` completed with four scanned roots after replacing the
brittle Graphify CLI merge step with cockpit-side normalized composition. The
activated graph had 40,835 raw nodes, 71,423 links, zero duplicate node ids,
zero missing link targets, 132 repaired cross-root duplicate ids, and a default
summary grouped into `agents`, `Applications`, `Tools`, and `Infrastructure`.

Browser-freeze follow-up is task complete as of 2026-06-17T12:22:03-06:00:
broad workspace testing showed that Evidence/full graph mode could still request
22,613 visible nodes and slow Zen before the operator could reach Workspace
Scope. `/graph/full` now rejects oversized default payloads with
`413 GRAPH_FULL_TOO_LARGE`, Map disables Evidence, Low Signal, and Overlap modes
when the visible graph is above the browser cap, and Settings shows Workspace
Scope as the first settings card.

Workspace scope Chunk 8 is task complete as of 2026-06-17T14:54:17-06:00:
Map now gates missing/unsafe-broad scopes behind a reusable Generate Workspace
Map picker instead of rendering the broad graph canvas. The same picker is used
from Settings, starts new inspections with no folders selected, offers useful
root suggestions plus exact path fallback, disables default-ignored/noisy rows,
and runs save + scoped rebuild behind a single Generate Map action. Backend
profile validation rejects empty selections, non-directory included paths, and
default-ignored included paths; lockfiles are treated as default low-signal
noise. Validation passed with backend tests, backend compile, frontend
typecheck/build, Graphify update, demo smoke, headless broad-graph Map gate
smoke, and a controlled scoped generate smoke that restored the prior broad
profile/active graph afterward.

Owner UX correction for Chunk 8 is task complete as of
2026-06-17T15:17:51-06:00: the Map startup gate now presents the directory
checkbox tree as the primary visible control, converts root suggestions from a
native dropdown into quick root buttons, keeps an always-present folder panel
while inspection loads, and de-duplicates development-mode inspection requests.
Headless browser verification confirmed the Map startup tree rendered with 60
checkboxes, 47 enabled selectable folder rows, and no startup root-select
dropdown.

Post-restart recovery audit on 2026-06-17T16:27:19-06:00 found the worktree
clean at `aa62169 Open scoped overview after map generation`. That final
follow-up lets the broad workspace Overview open with a browser-cap warning
instead of forcing the picker immediately; Evidence/full graph remains capped.
Local state points at `graphify-out/merged-graph.json`, which parsed cleanly
with 41,391 nodes, 72,717 links, zero duplicate node ids, and zero missing link
targets. Validation passed with backend tests, backend compile, frontend
typecheck/build, state JSON parsing, and `git diff --check`.

Workspace Scope dedicated-tab polish is task complete as of
2026-06-17T16:44:43-06:00: drive/folder/workspace selection and Generate Map now
live in their own top-level `Scope` tab. Generate Map returns to the Map tab
after the scoped rebuild completes. Map no longer embeds the scope picker; when
scope is missing it shows a compact action to open Workspace Scope. Settings
now links to Workspace Scope instead of duplicating the picker. Validation
passed with frontend typecheck/build, headless Chromium tab-flow smoke,
`git diff --check`, and `graphify update . --no-cluster`.

Relationship-map broad-root correction is task complete as of
2026-06-17T17:05:29-06:00: `/graph/summary` now detects when saved scope
metadata would collapse a broad selected folder such as `/home/adamgoodwin/code`
into one `code` node, then derives Overview groups from relative source paths
instead. The current active graph now opens as multiple decision groups
including `agents`, `Applications`, and `Tools`, with root-level files grouped
as `Workspace Docs`. Summary nodes also report visible physical connection
counts and mark zero-link groups as gaps so the map can show connected areas
and disconnected areas in the same view. Validation passed with focused graph
service tests, full backend tests, frontend typecheck/build, active graph
summary inspection, `git diff --check`, and `graphify update . --no-cluster`.

Documentation routing cleanup is task complete as of
2026-06-17T17:12:02-06:00: `AGENTS.md`, `README.md`,
`docs/current-build-pathway.md`, `docs/2026-06-24 - handover.md`, `docs/FILE_SUMMARIES.md`,
`docs/KNOWN_ISSUES.md`, `docs/2026-06-26 - vision.md`, and
`docs/standards/context-hygiene-standard.md` now point active continuation to
`docs/workspace-scope-and-signal-plan.md`. `docs/stabilization-plan.md` remains
completed stabilization evidence, and `docs/current-build-pathway.md` plus
`docs/2026-06-24 - handover.md` remain historical 0-to-1 build evidence unless Adam
explicitly reopens them.

Relationship-map plan split is task complete as of
2026-06-17T17:25:00-06:00. At the time, the next-work document became
`docs/relationship-map-plan.md`. The long
`docs/workspace-scope-and-signal-plan.md` is marked completed history and should
only be opened for scope/signal evidence or regressions.

Open owner-review flags before future implementation:
- Project is classified as `AI agent with tools` while selected governance is
  low / level 1; do not auto-change governance, but use stronger review for
  hosted beta auth, uploads, deployment, Graphify execution, and Supabase mode.
- Graphify runtime decision is resolved for this pass: Docker/runtime installs
  `graphifyy`, while missing custom runtimes report `GRAPHIFY_MISSING` without
  breaking the rest of the cockpit UI.
- Do not run live Supabase migrations without explicit owner approval; Chunk 9
  added the migration file only.
- API-key browser storage is implemented with localStorage for this beta pass;
  select a stronger hosted auth/session pattern before broader or untrusted
  production exposure.

## Where Things Live

| What | Where |
|------|-------|
| Architectural convergence decisions (2026-07-08) | `docs/2026-07-08 - Architectural Convergence Handover.md` |
| Active Graphify CNS speed/function plan | `docs/2026-06-29 - Graphify Quantum Speed Execution Plan.md` |
| Graphify CNS function boundary doctrine | `docs/specs/2026-06-29 - Graphify Function Boundary And Speed Doctrine.md` |
| Historical Phase 3 briefing | `docs/2026-06-27 - next-phase-builder-wishlist.md` |
| CNS API contract and approved write lanes | `docs/specs/2026-06-28 - Graphify CNS Connectome Contract.md` (20D) |
| GAIL OS GraphFact extraction boundary (SUPERSEDED — GAIL OS eliminated) | `docs/specs/2026-06-28 - GAIL Graph Fact Import Boundary.md` (20E) — do not implement |
| CNS endpoint family map | `docs/specs/2026-06-28 - Graphify Endpoint Family Map.md` |
| Active agent lookup engine plan | `docs/2026-12-01-agent-lookup-engine-plan.md` |
| Paused relationship-map plan (history) | `docs/relationship-map-plan.md` |
| Completed workspace scope + signal history | `docs/workspace-scope-and-signal-plan.md` |
| Completed stabilization plan | `docs/stabilization-plan.md` |
| Archived build history | `docs/current-build-pathway.md` — superseded for startup |
| Architecture + ADRs | `docs/2026-06-24 - architecture.md` |
| Roadmap and non-goals | `docs/2026-06-15 - roadmap.md` |
| Full 0→1 build record | `docs/2026-06-24 - handover.md` |
| Operator manual | `docs/2026-06-24 - manual.md` |
| Operational runbook | `docs/2026-06-26 - runbook.md` |
| Context routing map | `docs/context-map.md` |

## To Resume

1. `git status --short` — preserve unrelated work.
2. Read `AGENTS.md` for current integration contracts.
3. Resume from `docs/2026-12-01-agent-lookup-engine-plan.md`. Use plain search and reading by default. New cockpit features are paused.
4. For Graphify CNS/API/store/speed work: read `docs/2026-06-29 - Graphify Quantum Speed Execution Plan.md`.
5. For CNS boundary work: read `docs/specs/2026-06-29 - Graphify Function Boundary And Speed Doctrine.md`, then load the relevant 20D or 20E spec from `docs/specs/`.
6. Use `docs/context-map.md` if routing is still unclear.

## Work Patterns

**Ordinary scoped work:**
1. `git status --short`
2. Read repo-local agent instructions (`AGENTS.md`)
3. Use `docs/context-map.md` when context routing is unclear
4. Inspect only the specific files or errors needed
5. Run targeted validation after the change

**Material or risk-triggering changes:**
1. `bash scripts/governance-preflight.sh`
2. `docs/standards/README.md` → `docs/policy/durable-development-engineering-policy.md`
3. `docs/standards/ship-ready-engineering-standard.md` before declaring complete
4. `date -Iseconds` — timestamp the work
5. Work in the smallest complete chunk that can be reviewed safely

Risk-triggering work: production, deployment, auth, payments, secrets, database
migrations, external side effects, infrastructure, destructive actions, autonomous
tool use, governance changes, release readiness.

## Agent Handoff

Update this file only when the top-level plan or pause state changes. Record lookup progress and owner decisions
in `docs/2026-12-01-agent-lookup-engine-plan.md`. Treat `docs/relationship-map-plan.md`,
`docs/workspace-scope-and-signal-plan.md`, `docs/stabilization-plan.md`, and
`docs/current-build-pathway.md` as historical records unless Adam explicitly
asks to reopen them.
