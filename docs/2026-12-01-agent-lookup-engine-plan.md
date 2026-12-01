# Agent Lookup Engine Plan

Created: 2026-12-01
Last updated: 2026-12-01T11:27:20-06:00
Status: active plan; owner approved the direction on 2026-12-01; Chunk 0 task complete; Chunk 1 is next
Evidence: `docs/2026-12-01-purpose-audit.md`

## Goal

Make graph lookups something AI agents choose because they are cheaper and
more reliable than reading and searching files, and prove it with a
measurement. Agents are the primary user. The cockpit UI becomes a client of
the same lookup service.

## Owner decisions (2026-12-01)

- Do the tune-up and build the lookup engine (audit options 1 and 2).
- Agents are the main user.
- This is internal infrastructure published as open source. The build-to-sale
  lifecycle standard does not apply.
- Targets: Windows, Linux, Mac, and SharePoint content. Build and test on
  Windows first; the Linux machine was offline on 2026-12-01.
- File this plan in the repo and run a bounded governance alignment review
  first.
- Graphify version: pin the newest release that passes the Chunk 1 trial on
  the owner's repos. No minimum release age is required.

## Non-goals

- No graph database, no vector database, no approximate-nearest-neighbour
  index. Revisit only past roughly ten million links or if several users must
  write at once.
- No language model in the query path and no model-based graph indexing.
- No rewrite of the cockpit UI before the lookup service exists.
- No syncing of `graph.json` or the index through GitHub, and no index stored
  in OneDrive or SharePoint folders.

## Constraints

- `project-control.yaml`: at most 3 parallel reader agents, 1 editor.
- Usage limits were exhausted twice during the audit. Work in one main agent;
  use subagents sparingly.
- The repository is public. Do not commit machine paths, user names, private
  project names or anything from `workspace/state/`.
- Before the first test run, confirm test isolation: tests patch `main.*`
  path attributes one by one and `WORKSPACE_SCOPE_FILE` may be unpatched.
  Until checked, run pytest only with `STATE_DIR` pointing at a scratch
  folder.
- Small diffs; update docs in the same task as behavior changes.

## Chunks

Each chunk has one objective and ends with its validation recorded here.

### Chunk 0: Governance alignment review

- Objective: compare this repo's governance package with the governance
  source, per the governance source alignment standard.
- Done when: `project-control.yaml` has a `governance_alignment` record
  (review date, source revision, controls reviewed, adopted, deferred,
  rejected, next review date). Review before applying; preserve local risk
  tier and governance level.
- Also record: `AGENTS.md` is 8.7 KB and `START_HERE.md` 25 KB against 6 KB
  always-loaded targets.
- Target label: Task complete.
- Result (2026-12-01): Task complete. Record is in `project-control.yaml`
  under `governance_alignment`. The owner approved all three recommended
  adoptions the same day (complexity and alignment standards with advisory
  complexity control; governance docs synced to the source project
  templates; agent build playbook). They were applied after that approval
  and committed with the record.
  Instruction-file size limits and portable Graphify text moved to Chunk 3.
  Risk tier to be reassessed at Chunk 7, data classification before Chunk 11.

### Chunk 1: Graphify version trial and pin

- Objective: choose one Graphify version for every machine by testing it.
- Method: in a scratch virtual environment outside the repo, install the
  candidate (newest release at or above 0.9.115). Rebuild this repo's graph
  and one larger repo's graph in scratch copies. Run the backend tests against
  it, run ten real lookups, and start the upstream MCP server once.
- Check specifically: whether node IDs differ from 0.8.44 for the same files
  (saved decisions and overlap statuses are keyed by node ID); whether a
  removed call disappears after `update`; whether `update` still fails when
  nodes are removed; Windows behavior.
- Fallback: the previous release that passes.
- Done when: `backend/requirements.txt` pins `graphifyy==<version>`, the
  version and trial results are recorded here, and the upgrade steps for the
  other machines are written down.
- Stop condition: two candidates fail; report instead of trying more.
- Target label: Task complete.

### Chunk 2: Clean per-repo graphs; retire the oversized workspace graph

- Objective: every active repo has a graph built from empty on the pinned
  version, and no instruction sends agents to a graph that cannot load.
- Owner approval needed before: moving or deleting the 601 MB workspace-level
  graph (outside this repo), and editing the workspace-level instruction file
  (outside this repo).
- Done when: a lookup works in each active repo and the workspace instruction
  no longer points at the oversized graph.
- Target label: Task complete.

### Chunk 3: Portable agent instructions

- Objective: remove Linux-only absolute paths from `CLAUDE.md`, `AGENTS.md`
  and `AGENT_QUICKSTART.md`, and bring `AGENTS.md` under its 6 KB target.
- Done when: the three files work unchanged on Windows, Linux and Mac.
- Target label: Task complete.

### Chunk 4: Overlap hygiene

- Objective: stop storing same-file semantic pairs so the link budget goes to
  cross-file and cross-repo candidates.
- Where: semantic pass in `backend/main.py` (`_semantic_edges_from_embeddings`).
- Done when: a test proves same-file pairs are excluded and a rerun on this
  repo stores mostly cross-file links.
- Target label: Task complete.

### Chunk 5: SQLite index

- Objective: a derived index built from per-repo `graph.json` files.
- Shape: tables for repos, nodes, links (indexed in both directions),
  unresolved references, and a full-text table over labels, paths and text;
  a meta table recording commit, Graphify version and build time per repo.
  Node IDs minted from repo, relative path and symbol.
- Location: under the state directory, never in a synced folder.
- Done when: the index builds from two repos, a rebuild of one repo replaces
  only that repo's rows in one transaction, and tests cover both.
- Target label: Task complete.

### Chunk 6: Query core

- Objective: one typed, read-only query module over the index.
- Tools: `search` (name, path or concept to ranked handles), `trace` (callers,
  callees, imports, path between two handles), `impact` (what depends on a
  symbol or changed files), `findings` (overlaps and gaps).
- Every answer: handles as `repo:path:line`, relation and confidence, a token
  budget (default about 1,000), explicit truncation, a freshness line, and a
  clear difference between "not indexed" and "nothing found". Never source
  bodies.
- Done when: unit tests cover each tool, including the not-indexed case.
- Target label: Task complete.

### Chunk 7: Agent surfaces

- Objective: expose the query core three ways over the same code.
- Surfaces: `POST /api/graph/query` on the existing FastAPI app (the contract
  `AGENTS.md` already promises), a local MCP server for Claude Code and Codex,
  and a command line.
- Risk note: this is a new interface for external callers. Keep it read-only,
  local by default, and behind the existing API key when exposed.
- First step: create `docs/harness/README.md` from the governance source
  harness template and answer the open questions in `docs/build-playbook.md`;
  reassess `risk_tier` (see `project-control.yaml` governance_alignment).
- Done when: each surface answers the same question identically and the tool
  permission matrix and architecture docs are updated.
- Target label: Integration complete.

### Chunk 8: Measurement gate

- Objective: decide by evidence whether the new lookup becomes the default.
- Method: about 25 real questions, one third cross-repo, one third
  single-repo structural, one third exact-string controls where plain search
  should win. Arms: native tools only; current Graphify CLI; new service;
  upstream MCP server. Fresh sessions, three repetitions, fixed pass
  threshold written down before running.
- Done when: results are recorded here with tokens, tool calls, time and
  correctness, and the owner has chosen the default.
- Target label: Task complete.

### Chunk 9: Findings pipeline for overlaps and gaps

- Objective: replace embedding-only overlap with tiers writing to one
  findings table: exact file and section hashes, token clones across repos,
  near-duplicate documents, then embeddings on what remains.
- Gaps: named checks against a small per-repo manifest, shown as a
  repo-by-check matrix.
- Each finding: stable fingerprint, both locations, method, score, suggested
  action, and a baseline so only new findings surface.
- Target label: Task complete.

### Chunk 10: Cockpit as a client

- Objective: the Map and Ask use the query service. Replace load-everything
  Evidence with search plus scoped neighbourhood requests; move overlap rules
  server-side; give overlap pairs one stable ID.
- Target label: Integration complete.

### Chunk 11: Business documents and other machines

- Objective: index business documents alongside code, and install on Linux
  and Mac.
- Owner approval needed before any SharePoint or Microsoft connector sync.
- Target label: Integration complete.

## Open questions

1. Does the upstream MCP server on the pinned version cover enough that the
   query core should wrap it rather than replace it? Chunk 8 measures this.
2. Which repos are "active" for Chunk 2?
3. What is the size and shape of the Linux workspace graph today?

## Validation log

- 2026-12-01T11:18:07-06:00: plan created. Governance preflight passed with 0
  warnings. Working tree had only the three new docs and pointer edits.
- 2026-12-01T11:27:20-06:00: Chunk 0. Source revision 9866848 (2026-11-26).
  Five shared docs differ from the source; the source `propose` manifest
  listed 3 missing files and 12 managed-block appends. Preflight passed with
  0 warnings before and after the record was added.
- 2026-12-01T11:30:08-06:00: Chunk 0 adoptions applied after owner approval.
  `project-control.yaml` parses; preflight passed with 0 warnings; no machine
  paths in the copied docs.
