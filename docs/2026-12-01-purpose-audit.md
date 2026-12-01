# Purpose Audit: Does the Cockpit Do What It Was Built For?

Created: 2026-12-01
Last updated: 2026-12-01T11:18:07-06:00
Status: audit complete for the areas listed under Coverage; no code changed
Audience: the owner and any agent continuing `docs/2026-12-01-agent-lookup-engine-plan.md`

## Question

The tool was meant to (1) save AI-agent tokens on lookups and show
(2) interconnections, (3) gaps and (4) overlaps, quickly. This audit checks
each against the code and against real usage on the Windows machine.

## Verdict

The cockpit is a human decision dashboard layered on the upstream Graphify
CLI. It does not itself save agent tokens, and agents cannot call it. Token
savings happen only when an agent runs `graphify query` against a per-repo
graph, which agents rarely do.

| Goal | Verdict | Main evidence |
|---|---|---|
| Save tokens on lookups | Not measured; not delivered by the cockpit | Dashboard figure is a formula (`backend/main.py:2915-2926`) |
| Interconnections | Good inside a file, weak across repos | Cross-project links are few and mostly name matches |
| Gaps | Weakest | Only a dashed border on an Overview node; no list or count |
| Overlaps | Best interface, weakest data | 4,570 of 4,645 stored links join nodes in the same file |
| Speed | Fine per repo, broken at workspace scale | Workspace-level graph exceeds the load cap |

## Coverage

- **Audited in depth:** upstream Graphify 0.8.44 (extraction, build, update,
  analysis) and the frontend. Fourteen findings each.
- **Checked first-hand by the main agent:** lookup path, real usage, overlap
  data, graph caching, upstream version and advisories.
- **Not audited in depth:** rebuild and scope logic, action queue and
  connectors, security, test quality. 115 test functions exist in 15 files;
  they were not run.
- **Research:** six of eight topics completed. Graph visualization and index
  freshness did not. An independent fact-check of the research did not
  complete, so research claims are unverified unless marked verified.

## Verified facts (checked directly on 2026-12-01)

1. **No agent interface exists.** `AGENTS.md` lists `POST /api/graph/query`;
   no such route exists in `backend/`. `POST /ask` starts one Graphify process
   per question (`backend/services/graphify_service.py:120-138`) and parses
   its text with regular expressions (`backend/routes/ask.py:56-109`).
2. **Token savings shown in the UI are not measured.** The figure is
   `node count x 80 - 1,600` (`backend/main.py:2915-2926`).
3. **The workspace-level graph cannot be queried.** It is 601,291,206 bytes
   against a 536,870,912-byte cap; `graphify query` exits with the cap error.
   Any instruction that tells agents to query it first fails there.
4. **Two Graphify versions are installed:** 0.8.44 in `backend/.venv` and
   0.9.6 system-wide. Current release is 0.9.124 (2026-11-30), Apache-2.0,
   Python >=3.11.5,<3.15, 130 releases after 0.8.44 (PyPI).
5. **Security advisories (GitHub):** GHSA-pcc4-rvhr-2pr8 (high; file read
   when indexing an untrusted repo through the Fortran extractor) affects
   every version below 0.9.70, so both installed copies. GHSA-g6c9-j4vm-mwq4
   (high; forced SMB authentication on Windows) affects 0.9.50 to 0.9.114, so
   neither installed copy. Both are fixed from 0.9.115.
6. **Overlap data is mostly noise.** Of 4,645 stored semantic links
   (threshold 0.86, `nomic-embed-text`), 4,570 join nodes in the same file,
   75 cross files and 1 crosses a top-level folder.
7. **Per-repo lookups are fast enough.** End to end, 0.5 to 0.75 s on 0.8.44
   and 0.7 to 1.8 s on 0.9.6 for graphs of 1.6 MB and 7.2 MB.
8. **A lookup can be cheap and wrong.** "What calls `run_graphify_ask`"
   returned about 560 tokens but missed the real caller (the injected
   dependency in `backend/routes/ask.py`) and showed one link reversed.
9. **The loaded graph is cached in process** (`backend/main.py:363-375`).
10. **Governance preflight passes** with 0 warnings. No governance-alignment
    review is recorded for this repo.

## Real usage baseline (Windows machine)

Graphify query log, June to December 2026: 517 lookups, all against per-repo
graphs and none against the cockpit's workspace graph. Monthly counts: 27,
106, 211, 106, 33, 27, then 7 so far in December. Median answer about 1,600
tokens, 90th percentile about 2,800. No lookup ever returned zero nodes, which
for a word-matching search means weak matches are returned rather than
"not found".

Agent session transcripts, about one month, this audit excluded:

| Measure | Claude Code (43 sessions) | Codex (66 sessions) |
|---|---|---|
| File reads and searches | 3,604 calls | about 2,700 calls |
| Graph lookups | 6 calls in 4 sessions | 19 calls in 7 sessions |
| Text returned by reads and searches | about 4.1M tokens (53% of tool output) | not measured reliably |
| Text returned by graph lookups | about 6,750 tokens | not measured reliably |

- Of 8 Claude Code sessions started in a folder that has a graph, 2 used it.
- All 6 lookups were followed by file reads (about 4 reads and 6,400 tokens
  each), 5 by another search, 2 by a read of a file the answer cited.
- `graphify update` ran 19 times against 6 queries.
- Several of the heaviest exploration sessions were in business-document
  folders, not code repositories.
- Limits: small sample, one machine, observation only. It is a baseline, not
  a with-and-without comparison.

## Auditor findings: upstream Graphify 0.8.44

All verified by the auditor through code reading and throwaway experiments;
the main agent did not re-run them.

| ID | Severity | Finding |
|---|---|---|
| upstream-01 | critical | `update` never removes a link once both endpoints still exist, so removed calls and imports persist as facts |
| upstream-02 | high | `extract --no-cluster` in incremental mode overwrites `graph.json` with only the changed files (applies only if the elevated route is enabled) |
| upstream-03 | high | Node-count shrink guard makes `update` fail after ordinary deletions; the cockpit never passes `--force` |
| upstream-04 | high | Update cost is proportional to the whole corpus every run: 10 to 20 s for a no-op on this repo |
| upstream-05 | high | React and TSX call links are largely missing or dangling (wrong grammar; closures not modelled) |
| upstream-06 | medium | Two incompatible `graph.json` shapes depending on the command used |
| upstream-07 | high | Cross-file and cross-repo links are name matches, not references; repo merging creates no cross-repo links |
| upstream-08 | high | Node IDs change when an unrelated same-named file is added; nodes have no kind, end line or signature |
| upstream-09 | high | One JSON file loaded whole into NetworkX; the workspace graph is past the cap |
| upstream-10 | high | Few gap signals, almost no overlap signals, and `--no-cluster` skips all of them |
| upstream-11 | medium | Clustering is pure-Python NetworkX: about 70 s at 41k nodes; Leiden is not installed |
| upstream-12 | medium | On Windows: no rebuild lock, non-atomic raw writes |
| upstream-13 | medium | Two versions and missing extras change what the graph contains |
| upstream-14 | low | Shipped features are unused or re-implemented (MCP server, `affected`, manifest ingest) |

Auditor measurements worth keeping: 8.9% of this repo's links are dangling;
in the workspace-level graph (263,830 nodes, 698,271 links) 2.8% of links
cross projects and 87% of cross-project call links are name guesses; a SQLite
probe on a synthetic 41k-node graph answered node-plus-neighbour lookups in
0.11 ms median against 4 to 5 s of graph loading per CLI query.

## Auditor findings: frontend

| ID | Severity | Finding |
|---|---|---|
| evidence-scope-dead-end | high | `/graph/full` takes no scope, so the 15,000-node cap makes Evidence unreachable on a large workspace |
| full-payload-eager | high | Every node ships excerpt, purpose and overlay up front: about 27 MB at the cap |
| canvas-rebuild | high | Any filter change rebuilds the whole Cytoscape instance; fCoSE layout blocks the main thread |
| semantic-edges-overfetch | high | Full semantic-edge list downloaded repeatedly, then cut to 80 drawn links in the browser |
| overlap-rules-in-browser | high | Four different overlap rule sets across browser and server; the noise filter exists only in the browser |
| overlap-pair-identity | high | Three incompatible pair-key schemes; keys containing `/` fail to save with an ignored 404 |
| evidence-deeplink | medium | Click-through matches nodes by label and fetches the full graph twice |
| gaps-undersurfaced | medium | Gaps appear only as a dashed border |
| map-monolith | medium | `Map.tsx` is 5,889 lines with one 3,377-line component |
| no-shared-state | medium | Tabs unmount on switch; nothing is cached; polling is uncoordinated |
| token-savings-display | medium | Savings shown as a constant formula; nothing is agent-consumable |
| map-ux-surface | medium | No node search; several controls are inert |
| tests-build | medium | No frontend tests or lint; 82 invalid style lines never render |
| renderer-options | info | WebGL alone would not remove the cap; scoped server queries are the fix |

Strengths to keep: server-side aggregation for Overview, the deterministic
folder layout, the overlap review workflow shape, the gap triage content,
ETag polling, strict TypeScript and a small dependency set.

## Research conclusions (unverified unless stated)

1. Hold the graph in one long-running query process, not one process per
   question.
2. Build a SQLite index with full-text search from `graph.json` and keep
   multi-hop traversal in memory. No graph or vector database is justified at
   40k to 400k nodes.
3. Give agents three to five small read-only tools with answers of about 1k
   to 2k tokens, a freshness line and explicit truncation.
4. Detect overlaps in tiers: exact hashes, token clones, near-duplicates, then
   embeddings on a short list.
5. Define a gap as a failed check against a stated expectation.
6. Independent studies reportedly find graph-first lookups cost more tokens on
   small repositories and pay off on large or cross-repository questions.
   Upstream's "71.5x" figure compares against reading the whole corpus.
7. Upstream confirmed from its changelog: 0.9.120 added an `affected` tool to
   its MCP server; 0.9.118 broke graph commands on a core install and 0.9.119
   fixed it (verified).

## Raw evidence

Full auditor and research outputs, with file and line evidence, are kept
locally and are not committed because they contain machine-specific paths:
`workspace/state/audit-2026-12-01/`.
