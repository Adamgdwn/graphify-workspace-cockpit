# Agent Lookup Engine Plan

Created: 2026-12-01
Last updated: 2026-12-22
Status: Active. Plain search and reading remain the agent default. New cockpit features are paused by owner decision on 2026-12-03. The cockpit's look and feel is being unified (owner decision 2026-12-07; see "Cockpit look and feel"), and the code map is gaining outside connections (owner decision 2026-12-08; see "Outside connections on the code map"). On 2026-12-08 the owner also approved turning the map into a working tool for overlaps and waste, built in 3D (see "The map as a working tool"; slice M1 built 2026-12-08, waiting for the owner's look). On 2026-12-11 an alignment audit and owner interview set the map's main purpose as merging or retiring projects and proposed slices R1 to R5; see `docs/2026-12-11-map-alignment-audit.md`. The owner approved R1 on 2026-12-22; it is built and has run on the owner's real folders, and is waiting for the owner's look.
Progress: Chunks 0 to 6, 8 and 9 task complete and Chunk 7 integration complete (one repository rebuild deferred); plain search stays the agent default (Chunk 8); Chunk 10 (slices 10a to 10f) and Chunk 11 (working copies across folders, slices 11a to 11d) integration complete on 2026-12-03, with the real index built and the first copy scan run in the owner's state; Chunk 12 (business documents by name; Linux and Mac installs) integration complete on 2026-12-03; Chunk 13 (safe scans on Mac and Linux, documents in the cockpit) integration complete on 2026-12-03; Chunk 14 (retained, verified inventories) integration complete on 2026-12-03; Chunk 15 (Working Copies release comparisons) delivered from retained inventory
Evidence: `docs/2026-12-01-purpose-audit.md`

## Goal

Make graph lookups something AI agents choose because they are cheaper and
more reliable than reading and searching files, and prove it with a
measurement. Agents are the primary user. The cockpit UI becomes a client of
the same lookup service.

## Purpose and scope (owner, 2026-12-09)

Enhanced Graphify is a knowledge tool with two functions:

1. Quick lookups for agents, so they spend fewer tokens finding things
   across the owner's projects (the lookup service, `python -m
   backend.lookup`, and its MCP server).
2. For the owner: where projects and folders overlap, where the gaps are,
   and what is stale (map slices M1 to M8, the Working Copies stale-copy
   check, and the Overlaps and gaps screen).

Scope: work in this plan changes only this repository. The tool reads
other projects and never changes, commits to or merges anything in them.
Acting on what it shows (bringing a feature across, retiring a project,
cleaning a folder) is content work in that project, done separately and
only when the owner asks for it there.

Where each function stands on 2026-12-09:

- Function 1 is built but not yet proven. The Chunk 8 measurement found
  the service as accurate as plain search at 95% of its tokens, short of
  the 75% target, so plain search stays the agent default. Its own limits
  note that deeper questions (impact across many files, large unfamiliar
  projects) were not tested. Chunk 8b then measured 10 two-level impact
  questions: both arms were fully correct and the service used 96% of
  native's tokens (about 30% faster, fewer calls), so it failed the same
  target and plain search stays the default.
- Function 2: overlaps and gaps between projects (M5), stale copies
  (Chunk 16) and the clean-up list of waste (M6: committed build output,
  copies and worktrees, orphan documents and code files, functions nothing
  calls), suggestions with cost and benefit (M7) and the progress check,
  what is new and what is gone since the last check (M8), are built. Folders that are not git projects (M2) and similar items in the
  folders not chosen (M4) are built.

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
  The suggestions approved on 2026-12-08 ("The map as a working tool") are
  a separate step on the owner's own login; lookup answers stay model-free.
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
  Risk tier to be reassessed at Chunk 7, data classification before Chunk 11
  (renumbered 2026-12-02: the business-documents chunk is now Chunk 12, and
  the classification also applies to Chunk 11's read-only folder scan).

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
- Result (2026-12-01): Task complete. 0.9.124 passed; no fallback was
  needed. Pinned `graphifyy[mcp,sql]==0.9.124` in `backend/requirements.txt`
  and installed it in this machine's backend environment.

#### Chunk 1 trial results (Windows, 2026-12-01)

Method: scratch virtual environment outside the repo, Python 3.12.10.
Scratch copies of this repo and of one larger private web repo were taken
from committed files only (`git archive HEAD`), with committed
`graphify-out/` removed, and built from empty with 0.8.44 and 0.9.124.

| Check | 0.8.44 | 0.9.124 |
|---|---|---|
| Build from empty, this repo | 1,920 nodes, 3,223 links, ~10 s | 2,286 nodes, 4,160 links, ~10 s |
| Build from empty, larger repo | 6,815 nodes, 11,928 links, ~36 s | 7,621 nodes, 14,493 links, ~21 s (8,432 nodes with the `sql` extra) |
| Node IDs kept from 0.8.44 | n/a | 64% this repo, 30% larger repo |
| Removed call disappears after `update` | call was never extracted | yes, exactly one link removed |
| `update` after deleting a file, no `--force` | succeeded | succeeded |
| Backend tests (isolated copy) | 121 passed | 121 passed |
| Ten lookups, this repo | all exit 0, 0.5-0.6 s | all exit 0, 0.6-0.7 s |
| Lookups, larger repo | 0.7 s | 1.1-1.3 s |
| "What calls `run_graphify_ask`" finds real caller | no | yes (`answer_question`, `_ask_deps`) |
| Upstream MCP server (stdio) | not installed | starts in 1.6 s; 13 tools, ~2,300 tokens of tool definitions; `query_graph` works |
| Build under a folder name with spaces and parentheses | not tested | passed |

Findings to carry forward:

- Node IDs changed. 0.9.124 prefixes IDs with the full relative path
  (`backend_services_graphify_service_run_graphify_ask`); 0.8.44 used a
  shortened path. The new form is stable when an unrelated same-named file
  is added. This Windows machine has no saved decisions or overlap statuses;
  `semantic-edges.json` and the embedding cache are derived and rebuild. The
  Linux machine may hold decisions keyed by old IDs: check before upgrading
  it (open question 4).
- Incremental drift. A plain `update` after edits differed from a fresh
  build of the same files: about 30 links in an unchanged file pointed at
  shared stub nodes (`request`, `basemodel`) instead of per-file ones, and
  about 10 inferred cross-file links were missing. `update --force` matched
  a fresh build exactly. Chunk 5 should build the index from `--force`
  updates or fresh builds.
- Extras change content. The `sql` extra added about 800 nodes to the larger
  repo. Every machine must install the same extras.
- `/ask` path parsing was already broken on 0.8.44 (the whole line is one
  hop) and still is. Query and explain parsing work on 0.9.124. Fix with the
  query service (Chunk 6 or 10), not the regex parser.
- `graphify path` on 0.9.124 returned a 2-hop route through the file node
  where a direct 1-hop call link exists. Treat its paths as "a" path, not
  "the most direct relation".
- Adding the `mcp` extra raised `anyio`; pytest now shows one deprecation
  warning from Starlette's test client. Harmless.
- Test isolation: `backend/config.py` derives every state path, including
  `WORKSPACE_SCOPE_FILE`, from `STATE_DIR` at import. The suite ran from
  scratch copies with `STATE_DIR` in scratch, so the real repo and state
  were never touched. In-repo runs are still unaudited per test.
- The `graphify-out/` git hooks in this repo call the system-wide Python,
  which has 0.9.6. The local graph stays on 0.9.6 until that install is
  upgraded.

#### Upgrade steps for each machine

1. Check saved state first: if `workspace/state/decisions.json` or
   `overlap-status.json` exists, back them up; their node IDs will not match
   graphs from 0.9.124.
2. Backend environment (Python 3.11.5 or newer):
   `pip install -r backend/requirements.txt`, then `pip check` and
   `graphify --version` (expect 0.9.124).
3. Any system-wide or tool install used by git hooks or agents:
   `pip install "graphifyy[mcp,sql]==0.9.124"` in that interpreter. On
   Windows this machine's hooks use the user-level Python 3.12 install.
   Owner decision: this rebuilds every hooked repo's graph with new IDs on
   its next commit.
4. Rebuild each active repo's graph from empty (`graphify update . --force`
   after removing `graphify-out/`), not incrementally (Chunk 2).
5. Re-run `graphify hook install` in repos that use hooks, so the hook text
   matches the new version.

### Chunk 2: Clean per-repo graphs; retire the oversized workspace graph

- Objective: every active repo has a graph built from empty on the pinned
  version, and no instruction sends agents to a graph that cannot load.
- Owner approval needed before: moving or deleting the 601 MB workspace-level
  graph (outside this repo), and editing the workspace-level instruction file
  (outside this repo).
- Done when: a lookup works in each active repo and the workspace instruction
  no longer points at the oversized graph.
- Target label: Task complete.
- Progress (2026-12-01, owner decisions the same day):
  - Deleted the workspace-level `graphify-out/` (1.29 GB of generated
    output: the 601 MB graph, a 569 MB backup copy, a 134 MB extraction
    cache and 8 Markdown conversions of documents kept elsewhere).
  - Replaced the first Graphify line of the workspace-level `CLAUDE.md` and
    `AGENTS.md` so they point agents at per-repo graphs and state that there
    is no workspace graph.
  - Upgrade the system-wide Graphify used by git hooks in this chunk.
  - Rewrite the dormant workspace refresh scripts for the active repos (last
    ran 2026-06-26; as written they update every top-level folder, including
    agent configuration folders, grouping folders and a junction that
    duplicates a repository).
  - Found: 0.9.124 still queries graphs built by older versions (it prints
    a note about the old ID scheme). Of the 15 recently committed folders, 5
    are one repository (main checkout, three worktrees and a junction), and
    that repository tracks about 730 `graphify-out/` files in git.
  - Owner chose the active list: the 11 repositories committed since
    2026-11-01 plus the 3 dormant repositories with Graphify git hooks (14).
  - Upgraded the system-wide Graphify used by git hooks to
    `graphifyy[mcp,sql]==0.9.124`; `pip check` clean.
  - Rebuilt 13 of the 14 from empty on 0.9.124 (about 2.5 minutes in all;
    1.6 to 38 s each). Old `graphify-out/` folders were moved to
    `%LOCALAPPDATA%\graphify-backups\2026-12-01\` (291 MB with hook backups)
    for rollback. All old graphs were AST-only, so nothing LLM-derived was
    lost.
  - Reinstalled git hooks in the 5 hooked repositories. `hook install` also
    wrote a `graphify-out/graph.json merge=graphify` line to `.gitattributes`
    (four new files, one tracked file modified); removed or restored all
    five because none of those repositories commits `graph.json`. The local
    merge-driver setting in each `.git/config` remains.
  - A lookup ran in each of the 13: all answered in 0.5 to 1.4 s; one small
    repository returned exit code 4 ("No matching nodes found") for a
    question with no match and answered a matching one. 0.9.124 can report
    "nothing found", which 0.8.44 never did (useful for Chunk 6).
  - Rewrote the workspace refresh script: listed active repositories only,
    junctions skipped, `update --force`, rebuild only when the commit or
    Graphify version changed (stamp in `graphify-out/.refresh-stamp`),
    refuses to run unless `graphify` is the pinned version, no global graph,
    failures reported in the exit code. First run 107 s; second run skipped
    all 13 in 1 s. The loop script now logs the exit code; it is still not
    started at logon.
  - Correction to Chunk 1: repeated `update --force` rebuilds were identical,
    but in two repositories a build into an empty folder differed from a
    forced rebuild (8 and 19 nodes). Cause not investigated; Chunk 5 should
    not assume a forced rebuild equals a build from empty.
  - Not changed, for the owner: two hooked repositories leave `graphify-out/`
    untracked but not ignored. The global graph in the user's `.graphify`
    folder (89 MB, June 2026) is stale and no longer refreshed.
  - The website platform repository (main checkout, three worktrees and a
    junction) commits graph output deliberately: a packing script, a
    compressed graph and four dated graph snapshots cited as evidence in its
    docs. It also tracked about 716 cache files and `graph.html`. Owner
    decision: untrack only the cache and `graph.html` on `main`. Done in a
    local commit on that repository's `main` (fast-forwarded to its remote
    first, changed in a temporary worktree so no checkout was touched); not
    pushed. The compressed graph, snapshots and report stay tracked.
  - Deferred: rebuilding that repository's graph on 0.9.124. Its checked-out
    feature branch still tracks the cache, so a rebuild now would change
    about 716 tracked files there. Rebuild it, and add it to the refresh
    script, once `main` is pushed and merged into the checked-out branch.
    Merging will also delete the cache files from the working folder; they
    regenerate. Its current graph answers lookups on 0.9.124 meanwhile.
- Result (2026-12-01): Task complete for 13 of the 14 active repositories,
  with the website repository's rebuild deferred as above. The workspace
  instructions no longer point at an oversized graph.

### Chunk 3: Portable agent instructions

- Objective: remove Linux-only absolute paths from `CLAUDE.md`, `AGENTS.md`
  and `AGENT_QUICKSTART.md`, and bring `AGENTS.md` under its 6 KB target.
- Done when: the three files work unchanged on Windows, Linux and Mac.
- Target label: Task complete.
- Result (2026-12-01): Task complete.
  - No absolute machine paths remain in `AGENTS.md`, `CLAUDE.md`,
    `AGENT_QUICKSTART.md` or `AI_BOOTSTRAP.md`, which carried the same
    Graphify block. The integration guide's graph upload example now uses
    repo-relative paths.
  - The Graphify policy in all four files follows the governance source's
    portable block, with two local changes from Chunk 2. Cross-repo questions
    go to each repository's graph in turn; the source block uses a global
    graph instead. New repositories are set up with `graphify update .` and
    `graphify hook install`, because `graphify-setup-project` exists only on
    Linux. The Linux-only canonical governance file reference was dropped:
    there is no copy on Windows.
  - `AGENTS.md` is 5,935 bytes as stored (8,799 before); the Windows checkout
    with CRLF line endings is 6,008. The "CNS role" section moved verbatim to
    `docs/2026-12-01-cns-role.md` with a note that the active plan wins on
    conflict (it says `graph.json` is synced through GitHub, a non-goal here).
    `AGENTS.md` keeps a short role and authority boundary. Duplicate working
    rules were merged without dropping a rule. The timestamp and preflight
    steps now name bash and PowerShell forms.
  - `AI_BOOTSTRAP.md` pointed at the archived build pathway; it now points at
    the active plan.
  - Not done, for an owner decision: the source's 4 KB `AGENTS.md` limit and
    reducing `CLAUDE.md` to an `@AGENTS.md` import. Machine paths remain in
    historical docs (session handoffs, archived plans, `START_HERE.md`
    evidence notes, `INITIAL_SCOPE.md`, `docs/2026-06-24 - handover.md`). They are records
    rather than instructions, and git history keeps them regardless.

### Chunk 4: Overlap hygiene

- Objective: stop storing same-file semantic pairs so the link budget goes to
  cross-file and cross-repo candidates.
- Where: semantic pass in `backend/main.py` (`_semantic_edges_from_embeddings`).
- Done when: a test proves same-file pairs are excluded and a rerun on this
  repo stores mostly cross-file links.
- Target label: Task complete.
- Result (2026-12-01): Task complete.
  - Cause: each node is embedded with its label plus its whole file's source
    window, so nodes from one file look alike for a trivial reason.
  - Change: `_semantic_edges_from_embeddings` takes one file key per
    embedding (`_semantic_file_key`: source root plus normalized source
    file; unknown files never match). Same-file pairs are excluded before
    ranking, so each node's neighbour slots go to other files. The numpy and
    pure-Python paths both do this. The stored-edge policy version is now 3,
    so version 2 edge sets show as stale until the pass is rerun.
  - Tests: 8 new (both ranking paths, unknown files, key normalization,
    mismatched input, and a full `_run_semantic_pass`); 129 pass.
  - Rerun on this repo (Graphify 0.9.124 graph, default scope of 1,659
    nodes, `nomic-embed-text`, threshold 0.86, mutual top 12). The same
    embeddings were scored under both rules:

    | Rule | Stored links | Same-file | Cross-file | Files linked |
    | --- | ---: | ---: | ---: | ---: |
    | Old (policy 2) | 5,466 | 5,344 (97.8%) | 122 | 113 |
    | New (policy 3) | 496 | 0 | 496 | 50 |

    All 122 old cross-file links are kept, and 374 new ones are found. Fewer
    files are linked because 63 files only ever matched themselves. The
    embedding run took about 18 minutes on CPU (1,625 of 1,659 texts
    embedded).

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
- Result (2026-12-01): Task complete.
  - Module: `backend/services/lookup_index.py`. Public API: `connect`,
    `build_repo`, `remove_repo`, `mint_uid` and `synced_root`. The index path
    is `LOOKUP_INDEX_FILE` in `backend/config.py`
    (`<state>/lookup-index.sqlite3`).
  - Tables:
    - `repos` and `repo_meta`: commit, Graphify version, graph file hash,
      build time and counts.
    - `nodes`: carries the stable `uid`.
    - `links`: indexed on `(src, relation)` and `(dst, relation)`.
    - `unresolved`: references from an indexed node to a name the repo does
      not define, such as external modules or framework base classes, with a
      direction.
    - `node_fts`: FTS5 over the label, the path, and the label split into
      words (`runGraphifyAsk` becomes run, graphify, ask).
    - Links whose ends are both undefined, or that point at missing IDs, are
      counted in `repo_meta` and not stored.
  - Stable IDs: `<repo>:<relative path>#<symbol>`. The symbol is the label.
    When a label repeats within one file, it is qualified with the label of
    its container (`Store.__init__()`, `Guide > Steps`). Remaining ties get
    `~2`, `~3` in line order. Graphify's own ID is kept as `graph_id`.
    These IDs do not depend on Graphify's ID scheme. They do change if a
    symbol is renamed or moved, or if a repeated name gains or loses a
    sibling.
  - Rebuild: the graph is parsed and checked before writing, then one
    `BEGIN IMMEDIATE` transaction deletes and reinserts that repo's rows.
    Any failure rolls back to the previous rows. A schema version change
    drops and recreates the index, because it is derived data.
  - Location rule: `connect` refuses paths under the OneDrive folders named
    by the `OneDrive*` environment variables, folders named like OneDrive,
    Dropbox, Google Drive or iCloud Drive, and macOS `CloudStorage`. A
    SharePoint library synced under an organization-named folder is not
    detected; the default state directory is unaffected.
  - Tests: `tests/test_lookup_index.py` (13). They cover a two-repo build,
    both link directions (with the index in the query plan), qualified
    symbols, full-text search, a one-repo rebuild leaving the other repo's
    rows identical, rollback on a failed write, rejection of a bad graph
    before writing, removal, absolute source paths, schema reset, the
    synced-folder guard, and inbound and malformed links.
  - Complexity: `_split_links` scores 11 (review band) after one helper was
    extracted. Every branch is tested. All other functions score 10 or below.
  - Real build (scratch index, 14 repositories: 13 graphs on 0.9.124 and one
    on the 0.8 scheme): 35,600 nodes, 66,503 links and 6,162 unresolved
    references in 3.0 s. The index is 35 MB. Rebuilding one repository took
    0.45 s and changed no other repository's rows. There were no duplicate
    IDs; 1,069 symbols were qualified and 6 suffixed. A full-text query
    returned in under 1 ms. The 0.8-scheme graph loads, with no Graphify
    version recorded and no unresolved references, since 0.8 did not emit
    placeholders.
  - Not in this chunk: there is no command line or API yet (Chunk 7), and
    cross-repo resolution of unresolved names is not done. Names such as
    `pathlib` already show up in 8 repositories.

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
- Result (2026-12-01): Task complete.
  - Module: `backend/services/lookup_query.py`. Public API: `open_index`
    (read-only), `search`, `trace`, `impact`, `findings`, and the `Answer` and
    `Item` types. Each answer has `text()` for agents and `as_dict()` for the
    later surfaces.
  - Statuses:
    - `ok`.
    - `nothing_found`: the index covers the question and the answer is empty.
    - `not_indexed`: the index has no data, so an empty answer means nothing.
      This covers no index, an empty or old-schema index, an unknown
      repository, and a file that exists on disk but is not in the graph.
    - `ambiguous`: a name matches several symbols; the answer lists the
      candidates with their uids.
  - Inputs:
    - `repo:path:line`, `repo:path` (the file), the uid `repo:path#symbol`,
      or a bare name, with or without `()`.
    - A line inside a function resolves to the nearest symbol above it,
      skipping docstring (rationale) nodes, and the answer says so.
    - `impact` also takes absolute file paths inside an indexed repository.
  - Tools:
    - `search`: exact name or path matches first, then full-text matches with
      every word, then matches with any word (the answer says when it falls
      back). Full-text search now uses the Porter stemmer, so "queries"
      matches "query"; this is index schema 2, and older indexes rebuild
      automatically.
    - `trace`: links out, in or both, up to depth 3. Containment and
      rationale links are left out unless named. Names the repository does
      not define are listed as "not indexed". `to=` gives the shortest path
      (up to 6 links): forwards first, then in either direction, with a note
      saying so. Paths stay within one repository.
    - `impact`: what depends on a symbol (and its members) or on changed
      files, up to depth 4 (default 2). References from other repositories
      that match a defined name are added with the confidence `NAME_MATCH`.
    - `findings`:
      - `overlap`: groups of files with identical symbol names (at least 3),
        one line per group. Contents are not compared.
      - `gap`: repositories whose index or graph is not current.
      - Chunk 9 replaces both with the findings pipeline.
  - Freshness:
    - Each answer reports the commit, Graphify version and index time for
      the repositories it touches. With more than 3, it gives a summary and
      lists only those not current.
    - "Not current" means one of: the graph changed after indexing, HEAD
      moved since the graph was built, the graph or repository is missing,
      or the graph has no Graphify version.
    - HEAD is read from `.git` without running git (packed refs and
      worktrees work).
  - Budget: 1,000 estimated tokens by default (four characters per token),
    clamped to 200 to 8,000. Items are cut to fit, and the status line says
    how many are shown. Source files are never read.
  - Tests: `tests/test_lookup_query.py` (17). They cover each tool, every
    status, budget truncation, the read-only connection, and HEAD reading.
  - Complexity: the estimator counts comprehension filters and boolean
    operators, so it scores higher than mccabe.
    - Review band, with every branch tested: `_nodes_at_line` 18,
      `impact` 15, `trace` 12, `search` 11.
    - All other functions score 10 or below.
    - The module is about 1,050 lines behind one small interface. If it
      grows, the freshness and git reading can move out.
  - Real run on the scratch index (14 repositories, rebuilt in 3.2 s), 13
    questions across the four tools:
    - Speed: answers took 1 to 30 ms, except overlap findings at about
      190 ms (it scans every node).
    - Size: default-budget answers were 46 to 999 estimated tokens.
      - Three broad questions hit the budget. Impact of a widely used
        helper found 87 dependents and showed 34.
    - Findings:
      - Overlap found 39 groups, mostly governance documents copied between
        repositories.
      - Gap found exactly the repository whose rebuild was deferred in
        Chunk 2.
  - Not in this chunk:
    - There is no command line, API or MCP server yet; those come in
      Chunk 7.
    - Token counts are estimates, not tokenizer counts.
    - Every handle repeats the repository name; Chunk 8 can measure whether
      compressing that matters.
    - Links do not cross repositories, apart from `NAME_MATCH` in `impact`.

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
- Result (2026-12-01): Integration complete. Two setup steps for real use
  wait for the owner (see the end of this result).
  - Governance first step:
    - Created `docs/harness/README.md` from the source harness template
      (revision 9866848) and answered its open questions.
    - Profile `single-agent`: it describes the cockpit's own Ollama
      features. The lookup engine has no model; it serves tools to coding
      agents that run in their own harness.
    - Risk reassessment (agent assessment; the owner may override): keep
      `risk_tier` low and `governance_level` 1. The tools are read-only,
      local by default and take no external action. Recorded in
      `project-control.yaml` with the conditions for revisiting it.
  - One contract: `backend/services/lookup_tools.py` holds a strict request
    model per tool, the tool descriptions and `run_query`.
    - Unknown fields and out-of-range values are rejected with a message,
      not clamped.
    - Caps: text 500 characters; 50 files or relations per request; the
      budget, depth and limit caps from Chunk 6.
  - Surfaces:
    - HTTP: `POST /api/graph/query` (`backend/routes/graph_query.py`), behind
      the API key and rate limit. Every answer is HTTP 200, including
      `not_indexed`; invalid requests are 422. It also works when the backend
      is launched from inside `backend/` (the local launchers).
    - MCP: `python -m backend.lookup mcp` (`graph-lookup`, stdio), with four
      tools annotated read-only.
      - Validation errors reach the agent as tool errors; the SDK hides
        other exception text.
      - The server instructions tell callers that `not_indexed` proves
        nothing and that indexed text is data, not instructions.
      - It uses the mcp 2.x `MCPServer` API; `mcp==2.3.0` is pinned directly.
    - Command line: `python -m backend.lookup search|trace|impact|findings`,
      plus `index add|refresh|remove|list`. That command is the only way to
      write the index, and it is not reachable from HTTP or MCP. Output is
      written with LF line endings, so the bytes match the other surfaces on
      Windows.
  - Tests:
    - `tests/test_lookup_surfaces.py` (14). It asks 6 questions on all three
      surfaces and checks the texts are identical. It also covers API
      validation, the API key, the missing-index case, the MCP tool list and
      errors, a real stdio MCP session, a CLI subprocess compared byte for
      byte, and the index commands.
    - The shared graph fixtures moved to `tests/lookup_fixtures.py`.
  - Complexity: every new function scores 10 or below.
  - Real run (the Chunk 6 scratch index, 14 repositories): 8 real questions
    through the API, the MCP server over stdio, and the CLI as a subprocess.
    - All 8 were identical on all three surfaces, after the CLI line-ending
      fix. That fix came from this run: the first run matched 0 of 8, because
      the Windows console wrote CRLF.
    - Time per answer: API and MCP 5 to 40 ms; overlap findings 200 to
      330 ms. The CLI took about 350 ms, mostly interpreter start-up.
    - Run from an unrelated folder with `PYTHONPATH` set, the CLI uses this
      repository's state folder.
  - Docs updated:
    - Tool permission matrix: lookup tools and lookup index build.
    - Agent inventory (AG-007), architecture overview (components, flow,
      state layout, contracts) and the architecture map.
    - Integration guide: index build, Claude Code and Codex MCP setup, HTTP
      and command line.
    - README, changelog, file summaries and the build playbook's local note.
  - Waiting for the owner:
    - Building the real index under `workspace/state/` from the active
      repositories.
    - Registering the MCP server in Claude Code and Codex. This changes the
      owner's agent configuration (user scope), so it is not done
      automatically.
    - Chunk 8 needs both.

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
- Protocol (recorded 2026-12-01, before any scored run):
  - Harness: `scripts/lookup_benchmark.py`, unit tested in
    `tests/test_lookup_benchmark.py`. Each run is a fresh headless Claude Code
    session (`claude -p`). It loads no user, project or local settings and no
    other MCP servers, starts in an empty folder, and can read the
    repositories.
  - Arms. Every arm has Read, Grep and Glob, and adds:
    - native: nothing.
    - cli: Bash, limited to `graphify`.
    - service: the `graph-lookup` MCP server.
    - upstream: Graphify's own MCP server (`graphify.serve`).
    - Each tool arm gets the same one-line hint to try its tool first. No arm
      can edit files.
  - Questions: 24 real questions over 14 repositories. 8 are cross-repo, 8
    are single-repo structural (callers, callees, dependents, a call chain),
    and 8 are exact-string controls where plain search should win.
    - Ground truth comes from `git grep` over the source, not from the
      index.
    - The question file names private repositories, so it stays outside this
      repository, as do the raw transcripts. Only aggregates are recorded
      here.
  - Scoring:
    - Correctness: each question has a rubric of required items (files,
      repositories or values). An answer scores the share it names, and a
      run passes at 0.8 or above. Wrong extra items are not penalised
      automatically; failures are spot-checked by hand.
    - Tokens: every input token (including cached) plus output tokens.
    - Also recorded: cost, tool calls, turns and time.
    - Repetitions are averaged per question first. Arms are then compared
      on the mean score and the median tokens across questions.
  - Model: the owner's default (Opus, high effort). There are three
    repetitions, shuffled within each repetition, and a scratch index
    rebuilt from the current graphs.
  - Pass threshold. An arm becomes the default only if all four hold:
    1. On cross-repo and structural questions, its mean score is no more
       than 0.05 below native.
    2. On those questions, its median tokens are at most 75% of native.
    3. On the exact-string controls, its mean score is no more than 0.05
       below native.
    4. On the controls, its median tokens are at most 110% of native.
  - Open question 1: if upstream passes and comes within 10% of the service
    on tokens and 0.05 on score, wrapping upstream is preferred, because it
    is less code to own. Otherwise the service stays.
- Pilot (2026-12-01, not scored): 2 questions (one cross-repo, one call
  chain), 4 arms, 1 repetition, Opus at high effort.
  - Harness fixes found by the pilot:
    - On Windows, npm's `claude.cmd` wrapper mangles empty arguments, so the
      harness now calls the real `claude.exe`.
    - A session that fails to start now stops the run instead of being
      recorded as a zero.
  - All 8 answers were correct, with no permission denials. Each arm used
    its own tool.
  - Sessions used 43k to 97k tokens, $0.21 to $0.32 (as reported by the
    CLI), 26 to 62 s and 6 to 28 tool calls. Most input tokens are the
    cached system prompt and tool definitions.
  - Observation: on the cross-repo question, one `search` call returned
    every definition (14 across the 5 right repositories). The agent then
    ran 27 greps to confirm it, because nothing in the answer says what the
    index covers, and inline scripts in HTML files are not indexed. The
    service was not changed before the scored run. If the run shows this
    pattern, a coverage line in answers is the first fix to try.
  - Complexity: in the harness, `verdict` scores 13 and `arm_stats` 11
    (review band, both unit tested). Everything else is 8 or below.
  - Full run: 24 questions × 4 arms × 3 repetitions = 288 sessions, about
    3.5 hours sequentially.
    - Owner decision (2026-12-01): measurement always runs on the owner's
      subscription logins (Claude Code or Codex), never on the API. The
      harness refuses to start if `ANTHROPIC_API_KEY` or
      `ANTHROPIC_AUTH_TOKEN` is set.
    - The CLI's cost figure (about $70 at pilot rates) is an API-equivalent
      number only. The real cost is subscription usage.
    - The run resumes where it stopped if a usage limit interrupts it.
  - Correction before scoring:
    - The first full run was stopped after 24 sessions, and its rows were
      discarded.
    - The sessions could read each repository but not their common parent
      folder, so a search across every repository was denied. The native
      arm then had to search one repository at a time, which biased tool
      calls against it.
    - Sessions now read the common parent, as they would in normal use. The
      run restarted from zero.
- Result (2026-12-01, decided 2026-12-02): Task complete.
  - The run: 288 of 288 sessions, no errors. About 2.5 hours of session
    time, about $34 as API-equivalent figures (subscription usage, not
    billed).
  - Results. "Lookup" means the 16 cross-repo and structural questions;
    "controls" means the 8 exact-string questions. Tokens are medians
    across questions, each averaged over 3 repetitions:

    | Arm | Lookup score | Lookup tokens | vs native | Controls tokens | vs native | Median calls (lookup) |
    |---|---|---|---|---|---|---|
    | native | 1.00 | 32.2k | 100% | 27.1k | 100% | 3.7 |
    | cli | 1.00 | 38.9k | 121% | 33.3k | 123% | 4.0 |
    | service | 0.99 | 30.7k | 95% | 29.2k | 108% | 4.5 |
    | upstream | 0.99 | 33.5k | 104% | 31.8k | 118% | 2.8 |

  - Verdict against the threshold recorded before the run: no arm passes.
    - Every arm was as accurate as native.
    - None reached 75% of native's tokens. The service came closest, at
      95%.
    - The service stayed within 110% on the controls; upstream and cli did
      not.
    - Open question 1 is moot, because neither MCP server passes.
  - Why:
    - Correctness: all arms scored 0.99 to 1.00. Two answers scored below
      0.8 (one service, one upstream), and both missed one repository.
      These questions can't separate the arms on accuracy.
    - Fixed overhead: each tool arm starts higher than native. The
      smallest sessions were 14.6k tokens (native), 17.3k (cli), 17.9k
      (service) and 21.5k (upstream). Plain search answered most questions
      in about 3 calls, which left little to save.
    - Verification: the service was used in 65 of 72 runs, and every one
      of those also searched or read files. Agents confirm the index rather
      than trust it.
    - Upstream: its tools were used in only 21 of 72 runs.
    - Per question: the service was cheaper than native on 7 of 24. Best
      0.48× (a shell function copied across repositories); worst 2.04× (a
      key in a YAML file).
  - Service defect found:
    - `search` accepts any `kind`. Agents passed `kind: "function"` in 11 of
      74 searches; it is not a valid kind, and the service answered
      "nothing found (the index covers this)". That is a false negative
      stated with confidence, which sent agents back to grep.
    - Smallest fix: accept only the real kinds and reject anything else
      with a message listing them.
    - Not fixed during the run, because it would have changed the service
      under test. Fixed after the owner's decision (below).
  - Current instructions: the cli arm follows the workspace instructions
    ("first run `graphify query`"). It used 21% more tokens than native on
    lookup questions and 23% more on controls, with no gain in accuracy.
  - Limits of this measurement:
    - One model and one machine.
    - The questions were answerable by search in a few calls.
    - Deeper questions (transitive impact across many files, or large
      unfamiliar repositories) were not tested. Those are where an index
      should help most.
  - Owner decision (2026-12-02):
    - The default stays plain search and reading. No arm becomes the
      default, and the real index is not built or registered for agents.
    - Graphify-first instructions become optional. The "first run
      `graphify query`" rule was replaced in the two workspace instruction
      files (outside any repository). This repository's `AGENTS.md`,
      `CLAUDE.md` and `AI_BOOTSTRAP.md` now say to default to plain search
      and treat `graphify query`, `path` and `explain` as optional.
      `graphify update` after code changes is unchanged, because the graphs
      still feed the index.
    - Not changed: some other repositories carry their own copy of the
      Graphify-first rule in their `CLAUDE.md` or `AGENTS.md`. Those are
      separate repositories and are left for the owner.
    - The lookup service stays as an optional tool, and the index remains
      the base for Chunks 9 and 10. `kind` now accepts only `code`,
      `document`, `heading`, `page`, `rationale`, `concept`, `paper` or
      `image`. Any other value is rejected on every surface with that list,
      and the MCP schema shows the list up front.
    - No re-measurement for now. Harder questions (transitive impact, large
      unfamiliar repositories) would be the reason to run one.

### Chunk 8b: Deeper questions (owner decision 2026-12-09)

- Objective: measure function 1 on the questions Chunk 8 left out, where an
  index should help most, before more owner-side slices.
- Protocol (recorded 2026-12-09, before any scored run):
  - Harness and isolation unchanged from Chunk 8 (`scripts/lookup_benchmark.py`,
    fresh headless sessions, subscription login only, no settings, the
    repositories' common parent readable). The verdict now treats every
    category except `exact_string` as a lookup question, and judges a run
    with no controls on the lookup checks alone.
  - Arms: native and service only. The cli and upstream arms failed Chunk 8
    on tokens and are not candidates.
  - Questions: 10 two-level impact questions ("which non-test files would be
    affected if X changed: direct callers, and callers of those callers")
    over 5 of the owner's repositories, 4 of them about the largest
    repository (11,500 indexed items). Each lists 4 to 12 files (80 in all).
  - Ground truth: `git grep` over the source with a small helper that finds
    each use's enclosing function, then the uses of that function; every
    line checked by hand. Generic names (`main`, `run`, `load`) were avoided
    because text search cannot tell them apart. Each answer key was checked
    to score a correct answer at 1.0 in either slash style. The question
    file names private repositories and stays in git-ignored local state.
  - Index: a copy of the owner's current index (built 2026-12-09 morning),
    unchanged, so the service answers as it would today.
  - Scoring as Chunk 8: share of the listed files named; repetitions averaged
    per question, then mean score and median tokens across questions.
  - Model: Opus at high effort; 3 repetitions; 60 sessions.
  - Pass threshold, unchanged from Chunk 8: the service's mean score no more
    than 0.05 below native, and its median tokens at most 75% of native's.
  - If it passes, the owner decides whether to make the service the agent
    default for impact questions; plain search stays the default for exact
    strings either way.
- Result (run 2026-12-09, 60 sessions, 0 errors, 0 permission denials):

  | Arm | Mean score | Median tokens | Mean tool calls | Mean seconds | Cost, API equivalent |
  |---|---|---|---|---|---|
  | native | 1.00 | 73,012 | 9.3 | 40 | $7.73 |
  | service | 1.00 | 70,228 (96%) | 6.8 | 28 | $6.52 |

- Verdict: **service FAIL** (correctness yes; tokens 96% of native, target
  75%). Plain search stays the agent default for impact questions too.
- Why: every one of the 60 answers named every listed file, so the index
  bought no accuracy. Per question the service used 83% to 110% of native's
  tokens (cheaper on 6 of 10, none at or under 75%). Most of a session's
  tokens are the fixed context every session carries (median input about
  67,000 tokens in both arms), so saving a few searches moves the total
  little. The service did need fewer calls and finished about 30% faster,
  and its tool results were about 13% shorter. It leaned on `trace` (102
  calls) and still used Grep (65) and Read (19) to confirm.
- Limits: scores do not penalise extra files; a hand check of three
  questions found the extra names were files the answers correctly listed as
  excluded (tests, re-export lists, docs). Questions were chosen to be
  answerable by text search (generic names avoided), which favours native;
  impact on generic names, dynamic calls or projects the agent has never seen
  is still untested. One model (Opus, high effort) only.
- Owner decision needed: none from this run. Function 1 stays unproven on
  tokens; speed (fewer calls, shorter runs) is the only measured gain.

### Chunk 9: Findings pipeline for overlaps and gaps

- Objective: replace embedding-only overlap with tiers writing to one
  findings table: exact file and section hashes, token clones across repos,
  near-duplicate documents, then embeddings on what remains.
- Gaps: named checks against a small per-repo manifest, shown as a
  repo-by-check matrix.
- Each finding: stable fingerprint, both locations, method, score, suggested
  action, and a baseline so only new findings surface.
- Target label: Task complete.
- Result (2026-12-02): Task complete. The embedding tier moved to Chunk 10
  (reason below).
  - Module: `backend/services/findings.py`. Public API:
    - `scan(conn, manifest)`.
    - `find_overlaps`, `clone_classes` and `winnow`.
    - `run_checks`, `load_manifest` and `CHECKS`.
    - `write_findings`, `record_baseline` and `load_baseline`.
  - Commands, local only: `python -m backend.lookup index scan` and
    `index baseline`. `findings` now answers from the stored scan, with
    `--all` (`include_known`) to show known findings.
  - What the scan reads:
    - Each indexed repository's tracked files (`git ls-files`), limited to
      known code, document and config types.
    - It skips generated folders, lock files, minified files, binary files
      and files over 1 MB.
    - Names that look like secrets are never opened.
    - Only hashes, locations and scores are stored. The permission matrix
      has a new row for the scan.
  - Overlap tiers, each skipping what an earlier tier explains:
    1. `exact_file`: identical files after normalising line endings and
       trailing spaces, at least 200 characters.
    2. `exact_section`: identical Markdown sections of at least 400
       characters, unless the files are already exact or near copies.
    3. `token_clone`: winnowed fingerprints of 40-token windows, with
       strings and numbers normalised.
    4. `near_duplicate`: 12-word windows, at least 50% of the smallest
       document.
    - In tiers 3 and 4, fingerprints are grouped by the exact set of files
      that hold them (clone classes). A block pasted into eight files is one
      finding, not 28 pairs.
    - A code block needs at least 15 fingerprints, roughly 100 tokens, which
      is the usual copy-paste detector default.
    - A fingerprint in more than 50 files counts as boilerplate.
  - Findings:
    - Every finding has a fingerprint (method plus the files involved, or
      `gap:<repo>:<check>`), its locations with line spans, the method, a
      score, a suggested action and a detail line.
    - They are stored in new index tables (`findings`, `finding_locations`,
      `finding_checks`, `findings_scan`; schema 3), replaced in one
      transaction.
  - Gap checks, as a repository-by-check matrix (`finding_checks`: pass,
    fail, skip or unknown):
    - On by default: `graph_current`, `readme`, `agent_instructions`,
      `tests` and `graph_not_committed`.
    - Opt-in: `graph_hook` (hooks are optional by repository policy, and only
      5 of 14 repositories use them), `ci` and `license`.
    - The optional manifest `findings-manifest.json` beside the index skips
      or adds checks per repository. Unknown names are rejected.
  - Baseline: `findings-baseline.json` beside the index. It lives outside
    the index because the index is derived data that a schema change drops.
  - Embedding tier moved to Chunk 10:
    - The existing semantic links are keyed by the cockpit's own graph IDs
      and need a running Ollama.
    - Joining them to index locations belongs with moving the overlap rules
      server-side.
  - Freshness fix found while testing:
    - "Graph changed after indexing" compared the graph file's modification
      time with the index's clock, which ticks more coarsely on Windows.
      About 1 in 3 fresh builds was wrongly flagged.
    - The index now records the graph's exact modification time and
      compares that. 0 of 100 rebuilds are flagged now.
  - Real scan (scratch index rebuilt from 14 repositories; 2.9 s to build):
    - 3,954 files compared and 1,316 skipped.
    - 10 s once files are cached. The first, cold run took about 70 s.
    - Overlaps:

      | Method | Findings | Across repositories |
      |---|---:|---:|
      | exact_file | 47 | 27 |
      | exact_section | 28 | 17 |
      | near_duplicate | 33 | 19 |
      | token_clone | 205 | 1 |

    - Tuning on this data, from the first design (pairs, cut-off of 10 files,
      5 fingerprints):
      - Token clones went from 1,229 pairs to 205 classes. The small matches
        were boilerplate: page headers, report lines and imports.
      - Near duplicates went from 164 pairs to 33 groups.
      - The 10-file cut-off would have hidden governance documents copied
        into every repository.
    - Gaps: 11 failed checks in 7 repositories.
      - 5 have no agent instructions, and 4 have no tests.
      - The website repository with the deferred rebuild (Chunk 2) fails
        `graph_current`. It also fails `graph_not_committed`, because it
        commits its graph on purpose: a manifest skip for the owner to
        decide.
    - Most cross-repository exact copies are governance templates and a
      vendored Graphify skill: intended copies, which the baseline is for.
  - Complexity: `clone_classes` 13, `winnow` 12 and `lookup_query.findings`
    12 are in the review band, and all are unit tested. Everything else is
    10 or below.
  - Not done here: the cockpit does not show findings yet (Chunk 10), and no
    baseline or manifest has been written for the real index, which is not
    built.

### Chunk 10: Cockpit as a client

- Objective: the Map and Ask use the query service. Replace load-everything
  Evidence with search plus scoped neighbourhood requests; move overlap rules
  server-side; give overlap pairs one stable ID.
- Also from Chunk 9: the embedding tier. Run embeddings only on candidates
  the hash and clone tiers left unexplained, and store them as findings, so
  overlap review uses the findings fingerprint as its one stable ID.
- Target label: Integration complete.
- Slices (2026-12-02). `Map.tsx` is 5,889 lines with no frontend tests, and
  its overlap mode is built on the full-graph payload (group maps, physical
  link keys and browser scoring all read it). So the chunk lands in slices,
  each usable on its own:
  1. 10a: findings in the cockpit. A read endpoint and a Findings tab; review
     status keyed by fingerprint.
  2. 10b: embedding tier. Semantic links joined to index locations, dropped
     when a hash or clone tier already explains the files or both ends are in
     one file, and stored as findings.
  3. 10c: the Map's overlap mode and the Command Center read findings. This
     removes the browser rule sets, `/graph/overlap-summary` and
     `/graph/overlap-report`.
  4. 10d: Evidence becomes search plus scoped neighbourhood requests instead
     of `/graph/full`.
  5. 10e: Ask answers through the query service instead of one Graphify
     process per question.
  6. 10f (added 2026-12-02 at the owner's request): overlap size drawn on
     the Map, and a line to work that is not on the map.
- Slice 10a result (2026-12-02): Task complete.
  - `lookup_query.findings_report`: every stored finding with structured
    locations and a `known` (baseline) flag, the check matrix and freshness
    problems per repository. It is not budgeted and hides nothing; the page
    filters. Overlaps use the same ranking as the `findings` tool.
  - `GET /api/findings` (`backend/routes/findings.py`, read-only) adds the
    check descriptions.
  - Findings tab (`frontend/src/tabs/Findings.tsx`):
    - A repository-by-check table, with status shown as text and colour and
      stale repositories marked "not current".
    - The fix for each failing check.
    - Overlaps filtered by method and repository, with known and dismissed
      findings hidden until asked for, 100 at a time.
    - "Dismiss as intended" and "Reopen" save through `/overlap/status` with
      the fingerprint as the key. This closes the audit's
      `gaps-undersurfaced` finding, and the fingerprint is now the one ID for
      findings.
  - Fixed the audit's `overlap-pair-identity` 404: `PATCH /overlap/status`
    took a plain path segment, so the old cluster keys containing `/` never
    saved. It now takes the full path.
  - Tests: 2 new (the report; the endpoint and status keys containing `/`).
    200 pass. Typecheck and production build clean. New functions score 10
    or below.
  - Real run: the backend served a copy of the Chunk 9 scratch index (313
    overlaps, 11 failed checks, 14 repositories) to the Vite dev server.
    - The tab rendered the matrix and the list.
    - A dismissal saved under its fingerprint and hid the card (312 of 313
      shown).
    - The only console error was the existing missing favicon.
  - Not done here: the Map and Command Center still use the semantic-link
    overlap views (10c), and the real index is still not built.
- Slice 10b result (2026-12-02): Task complete.
  - Module `backend/services/semantic_findings.py`. `findings.scan` takes
    it as an optional tier, and `index scan --semantic [--model NAME]`
    turns it on.
  - Method:
    - Documents only, each split into paragraph chunks of up to 2,000
      characters, at most 4 per document.
    - Chunks are embedded by `nomic-embed-text` with its `clustering:`
      prefix. A document's vector is the normalised mean of its chunks.
    - A pair is reported when the documents are in different repositories,
      no earlier tier lists both, each is among the other's 3 most similar,
      and the cosine similarity is at least 0.92.
    - Fingerprint: `semantic:` plus a hash of both file keys.
  - Safety: document text goes only to an Ollama at a loopback address;
    other addresses are refused. Vectors are cached by model and chunk hash
    in `embedding-cache.sqlite3` beside the index. No text is stored.
  - An unreachable Ollama does not fail the scan. The scan record (and the
    `findings` notes and the Findings tab) say why the tier did not run.
  - Calibration on the 14 repositories:
    - 1,308 documents and 4,027 chunks; the cold run took 41.5 minutes on a
      CPU-only machine.
    - The first cap of 16 chunks per document would have meant 6,568 chunks
      (about 1.8 hours), so the cap is 4.
    - Cross-repository mutual pairs by threshold: 332 in all, 258 at 0.90,
      121 at 0.92 and 50 at 0.94.
    - A sample by score band:
      - At 0.92 and above, every pair was a real overlap: governance and
        bootstrap documents edited per repository, templates beside their
        filled-in copies, and duplicated session logs.
      - Between 0.90 and 0.92, about half were.
      - Below 0.90, mostly unrelated documents with similar vocabulary.
    - Pairs within one repository added 636 at 0.92, mostly dated session
      notes, so cross-repository is the default.
  - Real CLI scan with the cache warm: 74 s, with 121 semantic findings
    added to the other tiers' 312.
  - Tests: `tests/test_semantic_findings.py` (5, with a fake embedder). 205
    pass. Every new function scores 10 or below.
  - Not done here: the cockpit's older semantic pass and its Overlap views
    still exist; slice 10c moves them onto findings.
- Slice 10c result (2026-12-02): Task complete.
  - Owner decision (2026-12-02): retire the old semantic pass entirely in
    this slice, not only its overlap views.
  - Removed, backend:
    - The semantic pass and its endpoints (`/graph/semantic-pass`, its status,
      `/graph/semantic-edges`), `semantic-edges.json` handling and the
      embedding cache.
    - `/graph/overlap-summary` and `/graph/overlap-report`.
    - 34 tests that covered the removed code: two whole test files and 17
      test functions in three others.
  - Removed, frontend:
    - The browser's overlap grouping and scoring rules.
    - The Semantic overlay, semantic tracing and the semantic-link inspector.
    - The Settings run control and 120 unused CSS rules.
    - `Map.tsx` went from 5,889 to 3,247 lines.
  - One ID: overlap triage, recommendations and review status take the
    finding's fingerprint; the server reads the finding from the index.
    The browser no longer builds overlap payloads. This closes the audit's
    `overlap-rules-in-browser` and `overlap-pair-identity` findings.
  - One review workflow:
    - `OverlapFindingCard` (triage, create task, dismiss or reopen) is
      shared by the Findings tab and the Map's new Overlap panel.
    - `Show on map` outlines a finding's repository groups (Overview) or
      file nodes (Evidence). Matching uses the map's workspace scope, so
      another repository's file with the same path is not lit.
  - Command Center:
    - Counts untriaged findings and shows the findings scan's freshness.
    - Opens the Map focused on the top finding.
  - The assistant's overlap context is now the agents' budgeted `findings`
    answer.
  - Settings explains the semantic tier (a command-line scan, since it writes
    the index) and whether the embedding model is installed.
  - Tests: 176 pass; 5 new in `tests/test_findings_review.py`. Typecheck and
    production build clean, with no new unused names.
  - New functions score 7 or below, except `create_overlap_recommendation`
    (13, review band, covered by two tests). The dossier and action-plan
    helpers kept their old scores (25 each).
  - Real run against the scratch index and this repository's graph:
    - The Command Center showed 432 untriaged findings and opened the Map on
      the top one.
    - `Show on map` lit the `docs` group in Overview and 8 file nodes in
      Evidence.
    - `Create task` made a recommendation keyed by the fingerprint.
    - A real triage through `local-balanced` took 57 s.
    - No console errors. The existing invalid Cytoscape shadow styles still
      warn (audit `tests-build`).
  - Two fixes found in the run:
    - On a one-repository graph, the node field `repo` holds the top folder,
      so matching uses `source_root_name`.
    - The highlight now waits for the canvas render to finish.
  - Not changed: `overlap-status.json` keeps any records keyed by the old
    cluster pairs. They are no longer shown and can be deleted by hand.
- Slice 10d result (2026-12-02): Task complete.
  - Owner decision (2026-12-02): Evidence keeps reading the cockpit's
    workspace graph (the one Overview shows), not the lookup index, so node
    IDs, signal tiers, the Knowledge lens and decision badges stay
    consistent. The lookup index stays the agents' engine and the Findings
    source.
  - Backend (`backend/services/evidence_graph.py` plus routes in
    `backend/main.py`), built once per loaded graph:
    - `GET /graph/evidence`: one scope per request. Scopes:
      - the whole graph, still capped at 15,000 nodes;
      - one Overview group, grouped exactly as `/graph/summary` groups;
      - a node's neighbourhood, one or two steps, nearest first, at most
        300 nodes.
    - `GET /graph/search`: labels, IDs and paths, ranked exact, then label
      prefix, then label, then path. Searches stay within the selected
      sources and repositories, and never return excluded nodes.
    - `GET /graph/node`: excerpt, purpose and the full decision overlay for
      one node.
    - `GET /graph/full` is removed. Evidence nodes no longer carry
      excerpts, purposes or the overlay object.
  - Map:
    - A search box opens a result's neighbourhood with the node selected.
    - `Open in Evidence` on an Overview group.
    - `Show neighbourhood` and `Expand to two steps` in the node inspector.
    - A scope pill with `Whole scope`.
    - Evidence for the whole scope is the only scope the cap blocks. This
      closes the audit's `evidence-scope-dead-end` and `map-ux-surface`
      (node search) findings and the eager part of `full-payload-eager`.
  - Cross-tab evidence: the old code matched labels against the full
    payload. Now:
    - the server resolves the name;
    - a finding handle (`repo:path`) opens that file;
    - a file in a repository that is not on the map gets a notice saying
      so. This closes `evidence-deeplink`.
  - Decision packets read detail only for the up to 8 nodes they name,
    instead of building the whole payload.
  - Measured on this repository's graph (1,971 visible nodes, in-process):
    - The old `/graph/full` returned 4.04 MB in 5.6 s (cold).
    - Whole-scope Evidence: 1.67 MB in 0.34 s (cold).
    - One group: 0.5 to 0.6 MB in 0.11 s.
    - A neighbourhood of 272 nodes: 0.23 MB in 0.05 s.
    - Search: about 1 KB in 0.01 s. Node detail: about 1 KB.
  - Tests: 182 pass. 6 are new in `tests/test_evidence_graph.py`, and the 8
    tests that used `/graph/full` now use the new routes. Typecheck (only the
    two existing unused-name errors) and production build are clean.
  - Complexity: `graph_evidence` scores 11, `_packet_evidence_nodes` 11 and
    `EvidenceGraph.__init__` 12, all in the review band and all tested.
    Everything else new is 10 or below.
  - Real run against the scratch graph and state:
    - Opening the docs group in Evidence drew 682 nodes.
    - Searching `graph_summary` opened its neighbourhood (30 nodes) with
      the node selected and its excerpt loaded on demand.
    - `Expand to two steps` reached the 300-node limit, and the scope pill
      said so.
    - `Whole scope` drew all 1,971 nodes.
    - Recommendation evidence:
      - this repository's file handle opened that file's node;
      - another repository's handle showed the "not on this map" notice.
    - No console errors beyond the hot-reload artifact. The existing
      invalid Cytoscape shadow styles still warn.
  - Two fixes found in the run:
    - The cross-tab lookup now waits for Overview, which used to reset the
      notice and scope after the lookup finished.
    - Finding handles are resolved by path.
  - Not changed: Trace still runs in the browser over the loaded scope, so a
    file-level path is found only within that scope.
- Slice 10e result (2026-12-02): Task complete.
  - Owner decision (2026-12-02): Ask answers from the lookup index, through
    the agents' own tools. The Map stays on the workspace graph (10d).
  - `backend/routes/ask.py` maps each mode to one lookup request, run
    in-process:
    - query becomes `search`;
    - explain becomes `trace` in both directions;
    - path becomes `trace` with a target.
    - The budget is 3,000 tokens, more than an agent's default, because a
      person reads the answer.
  - Removed:
    - the Graphify output parsers;
    - Ask's evidence filtering against the workspace graph;
    - `run_graphify_ask`.
    - No Graphify process starts per question.
  - The response gains a `status`. The answer text is the lookup answer
    without its item lines: status, notes and freshness.
  - Evidence rows carry the `repo:path:line` handle, repository, path, line,
    kind, and the relation with its direction.
  - Follow-ups are structured Explain requests on a handle (candidates when
    a name is ambiguous), not search text.
  - With no index, Ask returns 503 `LOOKUP_INDEX_MISSING` with the
    `index add` command.
  - The Map opens an Ask evidence handle as the named symbol within that
    file, falling back to the file. A handle from a repository that is not
    on the map gives a notice and is not matched by name elsewhere.
  - Measured against the scratch copy of the 14-repository index (first
    calls, over HTTP):
    - query: 0.18 s;
    - explain: 0.02 s;
    - path: 0.03 s.
    - The old `graphify query` and `graphify path` took 0.7 s each on the
      2,870-node graph. The audit measured 4 to 5 s per CLI query on a
      41,000-node graph.
  - Tests: 182 pass. Removed:
    - the 2 Graphify-output parser tests;
    - 2 Ask tests that used the Graphify process.
    - 4 are new in `tests/test_ask_lookup.py`: the three modes, ambiguous
      names, no index, and bad input. The clean-state test now asks a
      fixture index. Typecheck (the two existing errors only) and build
      clean. Every new function scores 8 or below.
  - Real run (scratch index and graph):
    - A query showed 8 results with freshness lines.
    - `Explain graph_summary()` switched to Explain and listed 28 neighbours
      with directions.
    - Clicking a neighbour opened it on the Map with that symbol selected.
    - A result from another repository gave the "not on this map" notice.
    - No console errors.
  - The scratch index says this repository's graph changed after
    indexing. That is true: the index is a copy from earlier today. Ask
    shows that freshness line as the agents would see it.
- Slice 10f result (2026-12-02): Task complete.
  - Owner requests (2026-12-02):
    - When evidence is not on the map, still draw a line to it.
    - Show how big an overlap is.
  - Scores already mean "how much":
    - 1 for exact copies;
    - the share of the smaller file for clones and near duplicates;
    - cosine similarity for similar meaning.
    - Lines use them for thickness and strength, labelled per method
      ("exact copy", "60% shared", "0.93 similar meaning").
  - Overview overlap layer, shown in Overlap mode:
    - `GET /graph/overlap-layer` (`backend/services/overlap_layer.py` plus
      `_location_grouper` in `backend/main.py`) groups each finding's
      locations exactly as `/graph/summary` does. A one-repository graph
      without root metadata takes its name from the generated scope.
    - One line per pair of groups, as heavy as their summed scores, and a
      ghost for each repository not on the map.
    - Overlap inside one group shows as an amber ring.
    - Known and dismissed findings are left out. Findings with no location
      on the map are skipped.
    - Tapping a line lists the findings behind it in the Overlap panel.
  - One finding (`Show on map`):
    - Its groups (Overview) or file nodes (Evidence) are outlined, and
      joined by lines sized by its score.
    - A file outside the map or outside the loaded view becomes a dashed
      ghost beside the matched node.
    - Tapping a ghost in a repository on the map opens that file.
  - Outside evidence:
    - Ask and Recommendations pass related handles: an Explain subject, a
      path's neighbouring steps, or a recommendation's other evidence.
    - When the clicked item's repository is not on the map, the Map opens
      the first related item that is, with a dashed line to a ghost for the
      outside item.
    - Ask's response gains `subject`, the traced node's handle.
  - Ghosts and lines are never part of Trace, the Physical toggle or node
    taps.
  - Tests: 185 pass. 3 are new in `tests/test_overlap_layer.py`:
    aggregation, the route against a fixture index with a dismissed
    finding, and the rootless grouping. One Ask assertion covers `subject`.
    Typecheck (the two existing errors) and build clean.
  - Complexity: `overlap_layer` 12 and `_location_grouper` 13, in the
    review band and tested. Everything else new is 5 or below.
  - Real run (scratch index and this repository's graph):
    - The layer showed 48 findings as 20 lines and 6 outside-repository
      ghosts, and took 0.26 s.
    - The docs group's heaviest line, to an outside repository, listed its
      16 findings by method when tapped.
    - `Show on map` on a 4-repository copy drew dashed lines to 3 ghosts,
      in Overview and in Evidence.
    - A Recommendations chip for another repository's copy opened this
      repository's copy with a dashed line to it, and the notice said why.
    - No console errors.
  - Fixes found in the run:
    - Fit to the canvas after a side panel opens.
    - Place ghosts beside the nodes they join, not at the edge of a wide
      Evidence view.
    - Keep the outside notice when the start node is selected.
  - Not run in the browser: an Ask Explain whose neighbour is in another
    repository. The scratch index has no such cross-repository link to
    click. It uses the same code path as the Recommendations case.
- Chunk 10 result: all six slices task complete. Integration complete waits
  on building the real index (an open owner item). Until then, Ask and
  Findings answer only from scratch copies, or say the index is missing.
  - 2026-12-03: Integration complete. The real index was built in the
    owner's state from 13 repository graphs in 9 s (the 14th repository's
    folder no longer exists). Its findings scan compared 4,075 files in 44 s:
    322 overlaps and 11 failed checks. No baseline was recorded (the owner's
    call). `GET /api/findings` answers from it.

### Chunk 11: Working copies across folders

- Objective: find every copy of a project across the owner's folders, even
  when the names differ. For each copy, show which is current, how the
  copies differ, and who made the changes (an agent or the owner). Nudge
  the owner with recommendations.
- Why: the findings scan compares only manifest repositories that have a
  graph. A stray copy (for example, one in a OneDrive folder) is invisible
  to it today.
- Owner decisions (2026-12-02):
  - Build this after slice 10e, before business documents.
  - OneDrive and business folders are read without opening any file, so
    nothing is downloaded and nothing in them is touched.
  - Scope: which copy is current, and how the copies differ. A history of
    folder snapshots over time is out of scope; git and OneDrive version
    history already keep that.
  - Show which agent or person made the changes, and recommend next steps.
- Roots (owner decision, 2026-12-02; the exact paths are kept in local
  state, not in this repository):
  - the owner's user profile folder, read in full, except its OneDrive and
    SharePoint-synced folders;
  - the organization's OneDrive folder, metadata only;
  - the other OneDrive and synced folders are not scanned at all.
- Scan cadence (owner decision, 2026-12-02), three levels:
  1. Tune-up: a full scan, once and then weekly or on request. It stores a
     fingerprint per folder: git identity, and a file listing with sizes
     and dates. Contents are hashed only for folders that already look
     alike. 11a measures how long it takes.
  2. Refresh: incremental, any time (for example when the cockpit opens).
     It rescans only folders whose listing or git state changed.
  3. Light check: "I'm starting work here, find my duplicates". It looks
     the folder up in the stored fingerprints, then checks only its
     copies. It is a cockpit button and a command for agents.
  - Running the light check automatically when an agent session starts
    would change agent configuration, so it waits for separate owner
    approval.
- Read-only rules (each is tested):
  - Roots are marked `full` (local code folders) or `metadata` (OneDrive and
    business folders).
  - A `metadata` root is listed only: names, sizes, modified times and file
    attributes. No file in it is opened, hashed or executed. No git
    command runs there, because `git status` can rewrite the index.
  - In any root, a file Windows marks as cloud-only or recall-on-access is
    never opened. Opening it would download it.
  - Nothing is written under any scanned root: no cache, no graph output,
    no lock files. Results go only to local state, never to the
    repository, which is public.
  - Environment and secret files are matched by name only. Their contents
    are never read.
  - Git commands in `full` roots run read-only, with optional locks off.
- Validation must show:
  - A metadata snapshot (names, sizes, modified times, attributes) of each
    `metadata` root is identical before and after a scan.
  - The count of cloud-only files does not change.
- Slices:
  1. 11a: copy inventory.
     - Find project folders under the listed roots.
     - Group copies by git identity (shared first commit or remote) when it
       can be read.
     - Otherwise group by file-set overlap: relative path plus size, with
       content hashes only in `full` roots. Name similarity only breaks
       ties, so a rename does not hide a copy.
     - Each group becomes a `folder_copy` overlap finding, with its own
       fingerprint, in the findings store.
  2. 11b: which copy is current, and how copies differ.
     - Git copies: ahead, behind or diverged by N commits, and any
       uncommitted changes.
     - Other copies: the newest change, files only in one copy, and files
       newer in each copy.
     - Diverged copies (each has work the other lacks) are flagged first.
  3. 11c: who made the changes.
     - Commits: the author and any co-author trailers.
     - Uncommitted or non-git changes: matched to agent session logs on this
       machine (Claude Code and others found) by file path and time. Only
       paths and times are read from those logs; their text is never
       stored.
     - Each change is labelled `commit record`, `agent session log` or
       `no record`. A change with no record is never assumed to be the
       owner's.
  4. 11d: cockpit and nudges.
     - A "Working copies" section in the Findings tab, and a Command Center
       card for diverged or stale copies.
     - The owner marks a copy as current or dismisses a stale one, using
       review status by fingerprint.
     - `Create task` makes a recommendation (for example, "fold the 3 newer
       files from the OneDrive copy into the C: copy, then archive it").
     - The cockpit only reports. Moving, merging or deleting copies stays
       the owner's.
- Slice 11a result (2026-12-02): Task complete.
  - `backend/services/working_copies.py` and `python -m backend.lookup copies
    scan [--verify]` (the tune-up) and `copies roots`.
  - Roots: `working-copy-roots.json` beside the lookup index lists each root's
    label, path, mode and excluded folders. The owner's roots are in local
    state only. One extra exclusion, the Go module cache (third-party
    downloads), was added by the agent.
  - Projects:
    - A folder with `.git` (the walk stops there), or the top-most folder with
      a build marker (`package.json`, `pyproject.toml`, `go.mod` and similar).
    - A marker folder that holds a git folder is a container, not a project.
    - `START_HERE.md` is not a marker. The first real run showed that
      business folders use it too: it turned a whole business folder into
      one project.
  - The walk does not enter dot folders, hidden or system folders, junctions,
    generated folders (`node_modules` and similar) or other roots. A full root
    also does not enter reparse-point folders, which is how it skips the
    OneDrive and SharePoint sync roots.
  - Git folders in full roots are listed with `git ls-files --cached --others
    --exclude-standard`, so ignored output and local state do not count. Git
    runs with optional locks and the file-system monitor off.
  - Grouping:
    - First, the same main remote (`origin`, or the only remote; credentials
      dropped).
    - Then the same first commit.
    - Then files: relative path plus size shared by at least 5 files and half
      of the smaller folder (30% when the folder names match). Paths in more
      than 8 folders are ignored as boilerplate.
    - Between two full-root folders, up to 12 shared files are hashed. The
      match is dropped when fewer than half are identical.
    - Two folders with different main remotes, or different first commits,
      are never joined. The first real run showed why: one folder with a
      second remote joined two separate projects.
  - Each group is a `folder_copy` finding.
    - The file scan keeps these findings, and the copy scan replaces only
      them.
    - `GET /api/findings` lists them apart, as `working_copies`. The Overlap
      list and the Map overlap layer do not show them.
    - Triage and `Create task` refuse them (409), because their locations are
      whole folders, some metadata-only.
    - The listing (names, sizes, times, attributes and git identity) goes to
      `working-copies.sqlite3` beside the index, for 11b.
  - Tests: 192 pass. 6 are new in `tests/test_working_copies.py`, one in
    `tests/test_findings_review.py`.
    - The planted test has a repository, its clone with a scp-style remote, a
      fork with its own origin, a renamed non-git copy with changes,
      unrelated projects that share template files, a container, a hidden
      folder, and a metadata root holding a copy with a `.git` folder, a
      secret file and a file marked offline (cloud-only).
    - It checks the grouping, that no git command ran and no file was opened
      in the metadata root, that no secret or offline file was hashed, and
      that the metadata root's snapshot and cloud-only count are unchanged.
  - Complexity: `copy_finding` and `_projects` 14, `group_copies` and
    `discover` 12, `confirm` and `_root` 11, in the review band and tested.
    Everything else is 10 or below.
  - Real run of the owner's two roots (scratch index; aggregates only):
    - 3,744 folders walked, 4 synced folders not entered, 0 unreadable.
    - 66 projects (50 git, 16 other), 50,612 files listed, 883
      secret-looking names skipped.
    - 8 copy groups holding 21 folders.
    - 22 s the first time, 8 s warm (listing 6 s, grouping under 1 s).
    - Metadata root: 5,719 entries and 913 cloud-only files, identical before
      and after, 0 changed.
    - It held no code project folders, so no copy was found there.
- Slice 11b result (2026-12-02): Task complete.
  - `backend/services/working_copy_status.py`, run by `copies scan` after
    grouping. Each group gets a verdict, `diverged`, `stale copies` or
    `in step`; the command prints diverged groups first.
  - Git copies in full roots are compared by commits.
    - A copy's own work is every commit on `HEAD` or a local branch.
    - The other copy has that work when it holds the commit on any branch,
      remote-tracking branches included: a commit it has only fetched is
      still safe there.
    - Uncommitted changes come from `git status` with optional locks off.
    - Nothing is fetched.
  - Other pairs are compared by file listing: files only in one copy, and
    files that differ, with the newer side by modified time.
    - A file differs when its size differs or, in two full roots, its hash
      does (up to 500 files hashed per pair).
    - In a metadata root a same-size file with another time is counted as
      unconfirmed, because nothing there is opened.
    - A path only in one copy does not count when the other copy's git
      ignore rules exclude it (`git check-ignore`, full roots only).
  - Linked worktrees of one repository share its commits. One copy stands
    for each repository, its main checkout or else its newest worktree. The
    other worktrees are listed with their branch and uncommitted changes,
    and left out of the verdict.
  - The current copy is the one no other copy has work over. Ties prefer a
    git copy, then a full root, then the newest change. When none qualifies
    the group is diverged.
  - The verdict is prefixed to each `folder_copy` finding's detail. The full
    comparison (copies, branches, uncommitted paths, and per-pair commits
    and files) is stored in the `copy_status` table of
    `working-copies.sqlite3`, for 11c and 11d.
  - `run_git` now passes standard input (for `check-ignore`) and treats exit
    status 1 as "nothing matched". The listing no longer includes a
    worktree's `.git` pointer file.
  - The first real run corrected the model three times:
    - Comparing only the checked-out branches left a main checkout on a
      feature branch uncompared with a clone on `main`. All local branches
      are compared now.
    - Linked worktrees were judged as competing copies, so a worktree with
      uncommitted edits made its group diverged. One copy now stands for
      each repository.
    - Counting remote-tracking branches as a copy's own work reported
      commits already on the server as work another copy lacked. They now
      count only on the receiving side.
  - Tests: 197 pass. `tests/test_working_copy_status.py` is new, with 4
    tests:
    - A repository, a clone one commit behind, a linked worktree on a
      feature branch, and a non-git backup holding ignored build output give
      `stale copies`, with the right counts.
    - Uncommitted work in the behind clone makes the group diverged. A file
      with the same contents and a new time is not a change. The whole root,
      git directories included, is unchanged after the scan; plain
      `git status` would have rewritten that clone's index.
    - A commit the other copy has fetched is not work it lacks.
    - Status parsing skips a rename's original path and secret names.
  - The planted 11a test now checks the comparison under the same
    read-only spies, and that the metadata-root copy's same-size files are
    unconfirmed. A new test covers an orphaned worktree's `.git` file.
  - Complexity: `git_state` 15 (guards on each git answer) and `_changed` 12,
    in the review band and tested.
  - Real run of the owner's roots (scratch index; aggregates only):
    - 8 copy groups: 3 diverged, 5 with stale copies, 0 in step.
    - The comparison took 4.8 s, and the whole tune-up 17 s warm.
    - The git directories of the 20 grouped git folders (5,797 entries)
      were unchanged after the scan.
    - Metadata root: 5,719 entries and 913 cloud-only files, identical
      before and after, 0 changed.
- Slice 11c result (2026-12-02): Task complete.
  - `backend/services/working_copy_authors.py`, run by `copies scan` after
    the comparison. It attributes the work each copy in the verdict holds.
  - Commits a copy has that another git copy lacks: the author and the names
    in `Co-authored-by` trailers, from `git log --no-walk --stdin` in the
    full-root copy. E-mail addresses and messages are not kept, and a
    co-author equal to the author is dropped. Up to 500 per copy, newest
    first; the rest are counted.
  - Uncommitted changes of a git copy, and the files a copy compared by
    listing has that another lacks, are matched to file edits in the agent
    session logs on this machine:
    - Claude Code (`~/.claude/projects`): Edit, Write, MultiEdit and
      NotebookEdit calls, with their file path, session and model.
    - Codex (`~/.codex/sessions`): successfully applied patches, with their
      paths (relative ones joined to the session's folder) and model.
    - A change matches an edit of the same path made from 30 minutes before
      (a permission wait) to 1 minute after the file's modified time. The
      latest such edit wins.
  - Each change is labelled `commit record`, `agent session log` or
    `no record`. A change with no record is never assumed to be the
    owner's.
  - Only paths, times, the agent, the session id and the model are stored.
    Session text, file contents and tool output are parsed in memory to find
    those fields and never kept; a test checks the stored rows.
  - The logs are large, so the edits found are cached per log in
    `agent_edits` and `agent_logs` in `working-copies.sqlite3`. A log is read
    again only when its size or modified time changes, and a log that is gone
    is forgotten. Only lines that can hold an edit are parsed.
  - `working-copy-roots.json` may list `agent_logs` (agent, format, folder).
    Without the key, the Claude Code and Codex folders are used; an empty
    list reads none. `copies roots` prints them.
  - The command prints a `who` line per copy with work. The attribution is
    stored in `copy_authors`, keyed by finding fingerprint and copy, for 11d.
  - `git log --no-walk` with `--max-count` walks history again (git
    behaviour found by the first test), so the newest 500 are kept in memory
    instead.
  - Tests: 200 pass. `tests/test_working_copy_authors.py` is new, with 3
    tests:
    - Diverged clones and a non-git backup, with a Claude Code log and a
      Codex log holding text that must never be stored. The changes are
      labelled by Claude Code, by Codex, and `no record` (a failed patch,
      and an edit two hours too early). A co-authored commit gives the
      co-author's name without the e-mail. Nothing but paths, times, agents,
      sessions, models and names is stored.
    - Logs are read again only when they change, and forgotten when gone.
    - `agent_logs` validation and defaults.
  - Complexity: `codex_edits` 14 and `load_sources` 12, in the review band
    and tested.
  - Real run of the owner's roots (scratch index; aggregates only):
    - 196 session logs (3.3 GB) gave 3,599 file edits. The first read took
      7.3 s; later scans read only changed logs (under 1 s).
    - 11 copies hold work: 647 commits attributed, 220 of them with a
      co-author trailer, 11 by bots.
    - 257 changed files: 1 matched an agent session log, 256 have no record.
      Of those, 102 are deletions (no time to match). 153 paths never appear
      in any logged edit, and 6 of the 8 copies with changes have no logged
      edit anywhere in their folder: those changes came through shell
      commands, other tools, by hand, or before the logs kept. Matching by
      time was not the limit (1 change had a logged edit outside the
      window).
    - Grouped git folders' git directories and the metadata root were
      unchanged.
- Slice 11d result (2026-12-02): Task complete.
  - `backend/services/working_copy_report.py` reads `copy_status` and
    `copy_authors` from the copy inventory, read-only (opening it creates
    nothing), and adds the owner's review and the next steps.
  - Endpoints:
    - `GET /api/working-copies`: every group with its verdict, copies, roles,
      comparison with the kept copy, attribution, review and next steps.
      Groups that need the owner come first. Before the first copy scan it
      answers `not_scanned` with the command to run.
    - `PATCH /api/working-copies/{fingerprint}`: `current_copy` (null
      clears it), `dismissed_copies` (copies kept on purpose), `status` and
      `recommendation_id`. Handles are checked against the group (422), and
      an unknown group is 404. The review is stored by fingerprint with the
      overlap review statuses.
    - `POST /recommendations/from-working-copy`: a `duplicates`
      recommendation whose action plan is the group's next steps, with the
      kept copy as the target and `working_copy` carrying the fingerprint.
  - Next steps are worded against the kept copy: the owner's choice, else the
    scan's current copy, else a suggestion (a full root, then a git copy,
    then the newest change), with a first step to choose one.
    - A copy with work: fold that work into the kept copy, then archive it.
    - A copy without: archive it, after comparing any same-size files a
      metadata root could not open.
    - Unpushed commits in the kept copy: push them.
    - Dismissed copies and linked worktrees get no step. A dismissed group,
      or one with a task, no longer needs attention.
  - Cockpit:
    - The Findings tab has a Working copies section: one card per group, with
      the verdict, a table of copies (role, state, comparison with the kept
      copy, who), the next steps, and the actions Mark current, Clear my
      choice, Keep on purpose (or Restore), Create task and Dismiss group.
      It also shows when the file findings are unavailable.
    - The Command Center has a Working Copies card: groups needing a
      decision, red when any is diverged. The card grid now fits five cards.
  - The cockpit only reports. Nothing moves, merges or deletes a copy.
  - The CLI and the API share one wording: `work_text` and `who_text` read
    the stored forms.
  - Tests: 204 pass. `tests/test_working_copy_report.py` is new, with 4
    tests: the planted diverged group's suggestion, roles and next steps;
    marking a copy current, dismissing a copy and the group, and the 422 and
    404 answers; Create task; and the view before any copy scan.
  - Checked in the running cockpit (backend and Vite on spare ports, state in
    a scratch copy of the real run): the card and section showed the 8 real
    groups; Mark current and Create task worked, and every write went to the
    scratch state. The only console error was the missing favicon.
  - Complexity: `copy_task` 15 and `group_view` 12, in the review band and
    tested. `next_steps` was split to 13.
- Chunk 11 result (2026-12-02): Task complete. The planted pair is found,
  ranked (diverged first) and attributed, and the real scan is recorded as
  aggregates with the metadata root unchanged. Integration in the owner's own
  state waits on the first `copies scan` there, which also creates the
  lookup index file (an open owner item).
  - 2026-12-03: Integration complete. The first `copies scan --verify` in
    the owner's state took 30 s. It walked 3,744 folders, found 66 projects
    and 8 copy groups (21 folders): 3 diverged and 5 with stale copies. It
    read 196 agent session logs (3,644 file edits). The metadata root showed
    0 changes and the same cloud-only count before and after.
    `GET /api/working-copies` answers with the 8 groups.
- Done when: a planted test pair is detected and ranked correctly with the
  right attribution. A planted pair means a scratch copy of a repository,
  plus a non-git copy with a renamed folder, each with diverging changes.
  A real scan of the approved roots records only aggregates here, and the
  `metadata` root snapshots are unchanged.
- Target label: Integration complete.

### Chunk 12: Business documents and other machines

- Objective: index business documents alongside code, and install on Linux
  and Mac.
- Owner approval needed before any SharePoint or Microsoft connector sync.
- Owner decisions (2026-12-03):
  - Business documents are indexed by name first: names, folders, types,
    sizes and dates from the `metadata` roots. No file is opened, so the
    Chunk 11 read-only rules stand. Reading document text is a later slice,
    once names prove useful; it would change that rule and the data
    classification.
  - Linux: a fresh clone beside the existing one, with its own virtual
    environment and Graphify 0.9.124 inside it. The existing clone (a July
    commit with uncommitted doc edits) and its saved records stay untouched.
    Those are 1 decision and 2 overlap statuses keyed by 0.8 node IDs (open
    question 4); the owner re-reviews them rather than having IDs mapped. The
    system Graphify used by git hooks there stays on 0.8.x.
  - Linux's old workspace-level graph (140 MB, June) is deleted, matching
    Chunk 2 on Windows.
  - Mac: the owner installs this repository and a newer Python first (only
    Python 3.9 is there); the agent then verifies.
- Slices:
  1. 12a: business documents by name.
     - `python -m backend.lookup documents scan [--verify]` lists every
       `metadata` root in `working-copy-roots.json`: path, name, type, size,
       modified time, and whether the file is cloud-only. The walk follows
       the Chunk 11 rules: no file is opened; dot, hidden and system entries,
       links, excluded folders, generated folders, git folders and
       secret-looking names are skipped.
     - The listing goes to `business-documents.sqlite3` beside the index,
       with a full-text table over name and folder words.
     - `search` with kind `business` answers from it, with handles
       `root:folder/file.ext`. `repo` names a root. A search without a kind
       also says how many business documents match, so agents learn they
       exist without their ranking being mixed with code.
     - Done when: a planted metadata root is listed with no file opened (a
       spy on file opening) and its snapshot unchanged, cloud-only and
       secret-named files are handled, and the search answers the same on
       the CLI, the API and MCP. A real scan records aggregates only.
  2. 12b: Linux install. Done when the backend tests pass there from the
     fresh clone with state in a scratch folder, and its lookup index
     answers a search.
  3. 12c: Mac install, as 12b, once the owner has installed the repository
     and Python.
- Slice 12a result (2026-12-03): Task complete.
  - `backend/services/business_documents.py` and `python -m backend.lookup
    documents scan [--verify]`, as planned. The listing is replaced by each
    scan; a code project inside a metadata root (a folder holding `.git`) is
    skipped, and so are Office lock files (`~$...`).
  - `search` kind `business` is handled in `run_query`, so the CLI, the API
    and MCP give the same answer. The search tool's description and the MCP
    instructions name the kind. Before the first scan the answer is
    `not_indexed` with the command to run, and asking creates nothing.
  - `lookup_query.fit` and `clamp_budget` now hold the token-budget rule,
    shared by the graph and document searches.
  - Tests: 428 pass on Windows (6 new in `tests/test_business_documents.py`).
    A spy on Python's file opening records nothing under the planted
    metadata root, and its snapshot is unchanged.
  - Complexity: `list_root` 8; everything else lower.
  - Real scan of the owner's metadata root (owner's state; aggregates only):
    4,540 documents in 853 folders, listed in 0.2 s; 761 of them cloud-only,
    never opened; 11 secret-like names and 16 hidden or lock files skipped;
    0 unreadable. The snapshot showed 0 changes and 913 cloud-only entries
    before and after. Searches for common words (proposal, invoice, start
    here) matched 36 to 67 documents each; an answer with 20 of them was
    about 870 tokens.
- Slice 12b result (2026-12-03): Task complete.
  - Linux (Pop!_OS 24.04, Python 3.12): a fresh clone at 9ea8a16 in its own
    folder, with `backend/.venv` and Graphify 0.9.124 inside it. 422 tests
    passed and 2 skipped, with state and pytest's temporary folder in
    `/tmp`. The clone's graph and index were built and `search` and `trace`
    answer; the clone's working tree stayed clean.
  - The old workspace-level graph (140 MB) was deleted after checking that
    no crontab, user service, script or instruction file named it. The Linux
    agent instructions point at another workspace graph, inside the
    Graphify tool's own folder; it was left alone (an open owner item).
  - Found: a first build with `graphify update . --no-cluster` writes the
    raw extraction, without `built_at_commit` or the Graphify version, so
    the index cannot show freshness. A plain `graphify update .` writes
    both, and later `--no-cluster` updates keep them. The instructions
    already say to build a new repository with plain `update`.
- Slice 12c result (2026-12-03): Task complete.
  - The owner had the Mac's own agent install it: a clone on a local task
    branch, `backend/.venv` on Python 3.15.2 (CI stays on 3.12), Graphify
    0.9.124, the frontend built, and the clone's graph and index. Its setup
    notes are uncommitted on that branch.
  - Verified from Windows over the tailnet, read-only: 422 tests passed and
    2 skipped there, and the lookup answers with a current graph. The Mac's
    working tree was the same before and after.
  - Found: one findings test failed on the Mac because its global git
    ignore file lists `.env`, so git did not track the planted secret files.
    `tests/conftest.py` now gives every test git an empty global config.
    With this repository's uncommitted changes copied to a temporary folder
    on the Mac, 428 tests passed and 2 skipped there without any override.
- Chunk 12 result (2026-12-03): Integration complete for the scope the
  owner chose: business documents by name in the owner's state, and the
  lookup engine installed and tested on Windows, Linux and Mac. Reading
  document text, the cockpit view of documents, and SharePoint or Microsoft
  connector sync are not started.
- Target label: Integration complete.

### Chunk 13: Safe scans on every machine, and documents in the cockpit

- Objective: make the copy and document scans keep their read-only rules on
  Mac and Linux, and show business documents in the cockpit.
- Why: the scans recognise only Windows cloud and sync markers. On Linux the
  OneDrive folders are network (FUSE) mounts, where opening a file downloads
  it; on Mac, OneDrive files can be dataless placeholders under a hidden
  `Library` folder. A full-root copy scan there would walk into OneDrive and
  hash files.
- Owner direction (2026-12-03): the Windows and Mac agents keep building
  together, coordinating through the owner's private cross-machine record; a Linux agent
  pulls requests from it when the owner starts one.
- Working rules between machines: one editor per file; each agent works on
  its own task branch and pushes only that branch; the Windows session
  reviews and merges into `main` after CI passes; this plan, `START_HERE.md`
  and `docs/CHANGELOG.md` are edited only on Windows, from the notes each
  branch carries.
- Slices:
  1. 13a (Windows): portable cloud and sync detection in
     `working_copies.py`, used by both scans.
     - macOS: the hidden flag counts as hidden; a dataless file or folder
       counts as cloud-only, so it is never opened or hashed; a full root does
       not enter `Library/CloudStorage` or `Library/Mobile Documents`.
     - Linux: a full root does not enter a network or FUSE mount point (from
       `/proc/self/mountinfo`); a metadata root may list it.
     - Done when tests with planted flags and mounts pass on Windows, Linux
       and Mac, and CI passes.
  2. 13b (Mac agent): business documents in the cockpit: a search panel that
     asks `POST /api/graph/query` with kind `business` and shows each
     document's handle, size, date and cloud-only flag, with the
     before-the-first-scan answer shown as such. Frontend files only, plus
     notes in the branch for Windows to fold into the docs. Done when the
     typecheck and build pass and the panel is checked in a browser against
     a planted listing.
  3. 13c (Mac and Linux agents, after 13a is merged): a real `documents scan
     --verify` and `copies scan --verify` on each machine, in scratch state,
     recording aggregates only. Waits on the owner's choice of roots for
     each machine.
- Slice 13a result (2026-12-03): Task complete.
  - `working_copies.stat_attrs` maps macOS's hidden and dataless flags onto
    the Windows attribute bits, so the copy scan, the comparison, the
    snapshot and the document scan all apply one rule. `remote_mounts`
    reads `/proc/self/mountinfo` once (FUSE, NFS, CIFS, SSHFS and similar),
    and a full root treats those mount points like Windows sync roots. A full
    root also skips cloud-only folders and `Library/CloudStorage` and
    `Library/Mobile Documents`.
  - Tests: 431 pass on Windows (3 new: planted mount and file-provider
    folders skipped by a full root but listed by a metadata root; macOS flag
    mapping; mountinfo parsing with an escaped space). The same files passed
    on the Mac (431) and on Linux (425; its copy predates Chunk 12's tests),
    each in a temporary copy.
  - Real checks, read-only and aggregates only: Linux's mount table gave 5
    remote mounts, including both OneDrive mounts (the others are system
    FUSE mounts, harmless to skip). On the Mac, `Library` carries the hidden
    flag, and in the first ~3,000 files of each OneDrive account 2,261 of
    3,010 and 3,001 of 3,002 were dataless: before this slice the scans
    would have counted them as local files.
- Slice 13b result (2026-12-03): Integration complete.
  - The Documents tab queries the existing business search by name or folder,
    with an optional exact root label. It shows handles, size, date, cloud
    status and freshness, including guidance before the first listing.
  - Windows integrated the three frontend files onto the current main line.
    The Mac branch passed CI. Windows typecheck and production build passed,
    with 431 backend tests passing and 2 skipped. Edge, the real query route
    and a disposable two-root listing verified first use, matching results,
    root filtering, the cloud-only badge and an empty result.
- Slice 13c result (2026-12-03): Integration complete on Linux and Mac.
  - The owner approved each machine's roots privately. Both machines used
    disposable state and explicitly disabled agent session-log sources.
    The before/after check covers each machine's metadata root.
  - Linux: Windows ran the approved checks over the private connection from
    a temporary copy of the backend at `cf25bb3`. The document scan listed
    4,543 documents in 853 folders (200.5 s including verification). The
    copy scan walked 1,375 folders, found 60 projects and identified two
    groups of two copies each. Both groups were in step (12.8 s total).
    Both commands exited 0. Each verified 5,721 entries and saw zero changes.
    The temporary Linux code and state were removed.
  - First Mac attempt: the document scan listed 4,543 documents in 853 folders (2.749 s).
    One of 5,729 snapshot entries changed. The cloud-only count fell from
    3,607 to 3,606. Verification exited 1 and the agent stopped before the
    copy scan. The Mac setup handoff records that attempt. Its cause remains
    unknown.
  - The owner authorized one Mac retry on the same roots and exclusions.
    Windows ran the checks on the Mac from backend revision `6da4b4d` in
    disposable state. Each command compared 5,730 metadata entries and
    reported zero changes. The cloud-only count held at 3,607 throughout
    each comparison. These checks cover the metadata root.
    - Documents: 4,544 listed across 853 folders, 3,330 marked cloud-only,
      zero unreadable. Exit 0 in 0.50 s.
    - Copies: 1,133 folders walked, 12 Git projects and 6 other projects,
      5,531 files listed. Three groups spanned 13 folders. Two groups had
      diverged and one was in step. Zero unreadable, zero session logs read.
      Exit 0 in 3.00 s.
- Target label: Integration complete.

### Chunk 14: Keep verified inventories available for daily use

- 14a, Windows: a synthetic metadata change reproduced both commands replacing
  their saved results before reporting failed verification. Document scans now
  verify before saving. Copy scans stage the inventory in local state, including
  comparisons and attribution, then publish after verification succeeds. Allow
  temporary disk space for a second copy inventory during a verified refresh.
  Regression cases cover first use, a previous inventory, a stable retry and
  a state directory inside a metadata root.
- 14a validation: 437 backend tests passed on Windows, with two skipped.
  Changed Python files passed lint. Target label: Task complete.
- Windows acceptance: a read-only business search returned 20 results from the
  existing listing and the working-copy report loaded eight groups.
- 14b: the owner approved one retained document and copy refresh per remote
  machine, with the same roots, exclusions and disabled session logs as 13c.
  The owner also approved fast-forwarding the fresh Linux clone. Windows
  integrated the tested scanner at `51be090` and used that revision for both
  machines. Each inventory lives in the machine's ignored local state.
- Mac: the document scan listed 4,544 documents, and the copy scan found 18
  projects in total and three groups of copies. Each verified 5,730 metadata
  entries with zero changes. The installed checkout's document search returned
  20 results and its working-copy report loaded three groups through the API.
  The two diverged groups were reviewed privately. Use the integrated scanner
  for a future verified refresh from the Mac.
- Linux: the fresh clone fast-forwarded to `51be090`. The retained scans
  listed 4,544 documents and 60 projects. Both copy groups were in step.
  Each scan verified 5,722 metadata entries with zero changes. The installed
  checkout's document search returned 20 results and the working-copy report
  loaded both groups through the API.
- Both machines read zero agent session logs. Each retained its existing
  graph and other finding counts. The roots configuration and both new
  inventories are readable and writable only by the local owner.
- Chunk 14 result: Integration complete. The next proposed coding slice is to
  show which differences come from release packaging and which need a source
  review. Test with synthetic release outputs, a changed source file and a
  Git checkout ahead of its recorded upstream.

### Chunk 15: Explain release packaging in Working Copies

- The report reads the retained inventory. A plain, version-named folder
  with a top-level `PKG-INFO` is evidence of an unpacked Python source
  distribution. In this context, a distribution-only `setup.cfg` is likely
  packaging. A changed shared configuration, locally edited source, and
  unconfirmed comparisons remain visible. Files present only in the source
  tree are listed as absent from the distribution.
- Each row compares with the selected reference. Source and Git differences
  lead to specific review steps. Longer source difference lists expand to
  show the saved paths in each direction. A commit ahead of the recorded
  upstream is reported for any checkout involved. A release comparison produces a review
  recommendation. Packaging differences alone do not prompt merging or archiving.
- Windows exercised the report in Edge, including reversing the reference
  copy. Synthetic tests cover both release group shapes, mixed files,
  unconfirmed comparisons and an ambiguous packaging filename. The candidate
  cockpit API served the two saved Mac examples and the two Linux groups.
  Both machines' local inventory hashes matched before and after. Windows
  backend tests passed (442 passed, two skipped), along with changed-file
  lint, the frontend typecheck and the production build.
- Target label: Integration complete.

### Chunk 16: Stale files in overlapping copies

- The owner requested relative stale flags in the Working Copies table. The
  wider cockpit feature pause and the plain-search default continue.
- File comparisons flag differing shared files by recorded modification time.
  A folder needs multiple older files and no competing evidence in its
  subtree. Packaging and uncertain comparisons remain visible separately.
- Edge verification covered a whole copy, a nested folder, individual files
  and switching the reference. All three retained machine reports loaded.

### GraphFact import verification

- The owner requested separate counts for skipped relationships. The batch
  result now distinguishes applied, skipped and rejected records and gives
  the number of skipped relationship facts.
- Three schema-validated producer fixtures exercised the importer and
  neighborhood read API in a disposable store. Entities first yielded three
  applied facts and one edge. Relationship first yielded two applied facts,
  one skipped relationship and zero edges. Explicit replay created the edge.

### Local development branch — document evidence navigation

The owner approved a local branch for one workflow on 4 December 2026.
Documents keeps using the existing name and folder search. Selecting a
result loads a 3D view of its privately recorded connections. A listed
document can open in the owner's existing signed-in business library.
Separate source links identify release records or earlier revisions.
The supported catalog format and setup are in the README under
“Document evidence maps”. Broader cockpit development remains paused.

Local validation on 2026-12-04 at 14:55 UTC included 446 passing backend
tests, 2 skipped, and a successful frontend typecheck and build. Edge
followed two real document searches through the map, a related release,
an older checkout and the library sign-in redirect. The same read-only
routes resolved the two documents on Mac and Linux using disposable
four-document listings. Authenticated browser viewing on those machines
remains unverified. The local branch has no release or rollout approval.

  Windows signed-in verification on 2026-12-04 at 15:44 UTC found a 404
  when a personal OneDrive library used the SharePoint team library view.
  The branch now uses the personal library's My files viewer. A fresh
  document search and map click displayed the maintained Word document in
  the signed-in viewer. The title and first section matched the Word file.
  Backend validation passed 447 tests with 2 skipped.

  On 2026-12-04 at 16:12 UTC the owner reported seeing the directory
  after Mac sign-in. The preview now links personal-library Word files
  directly to Word for the web. The signed-in Windows browser displayed
  the document title and first section using the direct link. A fresh
  browser reached Microsoft sign-in. Linux's signed-in check is deferred
  at the owner's request.

  On 2026-12-04 at 16:31 UTC the owner confirmed that clicking the Word
  link in the Mac preview's 3D map opened the expected document in Safari.
  The owner recognized the title and first section on page one. Signed-in
  viewing is verified on Windows and Mac. Linux reached Microsoft sign-in
  in the earlier preview test and its signed-in check is still deferred.

  2026-12-04 16:40 UTC. Isolated checkouts exercised the regular Windows
  launcher and documented macOS startup command with installed dependencies,
  disposable state and a fictional plan. Both browser runs passed search,
  3D navigation, evidence inspection and the outgoing file target. The
  backend suite passed on each platform with 447 passed and 2 skipped.
  The ordinary installs still need the feature revision, a current local
  document listing and the private catalog. The public-facing review is
  in `docs/document-search-and-evidence-map.md`.

  2026-12-04 20:00 UTC. The regular Windows and Mac installs subsequently
  passed the signed-in document walkthrough. Linux's signed-in check is
  deferred. The generic first-project walkthrough uses the fictional Harbor
  map and the README's additive roots and catalog examples. A Windows
  rehearsal kept the original twelve example documents searchable after a
  second root was added, opened the new plan first as a single node, then
  followed its recorded release reference. Personal evidence stays in local
  state. The broader cockpit feature pause continues.

### Document changes between scans

2026-12-04 20:20 UTC. Integration complete on the local Windows branch. The
owner requested a report covering subfolders that appear under an existing
document root. The document scan now saves the latest comparison alongside
the listing. The Documents report shows new folders (including empty ones),
document additions, metadata or availability changes and paths no longer
listed. Each document can show the current catalog evidence and its map.
Private example state is separate from the normal listing.

Two verified scans of a local rehearsal produced one new folder and two new
files. The regular Windows browser showed an unlinked file, a proposal and
the documented website source behind it. The existing listing received its
first folder baseline. The backend suite passed with 450 tests and two skips.

2026-12-04 20:27 UTC. The owner requested a button for the verified scan.
**Scan for changes** now runs the same scan as the CLI from the local live
report and refreshes its comparison. The Windows browser check completed a
scan against the existing baseline and confirmed the example remained separate.

2026-12-04 20:42 UTC. The Windows opening screen now guides readers from a
rotatable Harbor map into its source records. The primary tabs are Start
here, Map and Search. The fictional approval and draft proposal work
offline. My workspace searches the existing decision and recommendation
lists. Workspace tools provides direct access to documents and scan changes.
Edge checks covered both source records, the empty workspace ledgers, a
populated test response, partial service failure and the municipal document map.

2026-12-04 21:01 UTC. The regular Windows Start here tab now puts the
code-folder picker, saved map and document-folder guide beside the fictional
Harbor map. Its three source groups can be hidden independently while
inspecting the example. The folder picker restores saved selections and
shows which subfolders inherit a selection. A missing saved graph offers
generation, and an overview containing only supporting evidence offers a
way to see those items. Edge verified the installed entry points and the
example. A disposable local workspace exercised folder selection, a nested
exclusion, two real graph builds and reopening the saved map.

### Personal cockpit takes priority

2026-12-04 21:14 UTC. The owner prioritized the regular install and its own
evidence. Sharing and publication are on hold. The Windows shortcut opens a
workspace home with the first locally listed, catalogued document map. The
map selector, document and record search, scan comparison, Working Copies
and code-folder controls use the existing machine state. Old bookmarks can
use the same home through a local frontend preference.

Windows integration checks covered the plan, a proposed website change, a
separately documented release, and the recorded older copy. The selected
OneDrive target matched the maintained Word document. The code map was
rebuilt locally for the saved scope. The decision and recommendation lists
were empty. The next cross-machine check is the same daily workflow on Mac.
Linux's interactive document check remains deferred.

### Owner decisions, 2026-12-07

- Work directly on `main` on every machine. One person works on this
  repository. Pull with `git pull --ff-only` before starting and push when a
  piece of work is done. This replaces the Chunk 13 rule that other machines
  push task branches for Windows to merge. Windows still edits this plan,
  `START_HERE.md` and `docs/CHANGELOG.md`, so the machines never edit the
  same file at once.
- The five unpushed commits from 4 December were fast-forwarded into `main`.
  The backend suite passed first (see the validation log).
- The light check runs automatically when an agent session starts, with a
  refresh at the same time and nothing in the background. This approves the
  agent-configuration change that Chunk 11 held back.
- History is not rewritten for the old mention of the coordination project's
  name. The owner asked what it removed; the recommendation is to leave it.

### Session-start light check

Built and integrated on Windows on 2026-12-07.

- `python -m backend.lookup copies check [FOLDER]` finds the folder, or the
  project folder containing it, in the stored copy inventory. It then reads
  the live git state of only that group's copies: branch, unpushed commits
  and uncommitted changes. Metadata roots are never opened. A folder with no
  recorded copies prints nothing.
- `--refresh-after HOURS` first runs the verified copy scan
  (`copies scan --verify`) when the stored scan is older than that. A lock
  file beside the inventory stops two sessions refreshing at once. Nothing
  runs in the background.
- `--hook` reads the folder from the session hook's JSON, sends scan output
  to stderr and always exits 0, so a session never fails to start.
- The Windows user settings run it for every Claude Code session that starts
  or resumes, with `--refresh-after 24`: the first session of the day pays
  for the refresh, and later ones take 1 to 3 seconds. The Mac's Codex agent
  and Linux have no hook yet.
- The first real refresh took 4.5 minutes and found 168 copy groups. 160 of
  them came from 3,458 leftover test and scratch folders under
  `Documents/Codex`, the Codex agent's work area. That folder is now
  excluded from the profile root in the local `working-copy-roots.json`
  (backup kept beside it). The rescan took 27 seconds: 71 projects, 8 copy
  groups (3 diverged, 5 stale), and the metadata root unchanged.

### Verified scans tolerate sync activity

Owner decision and build, 2026-12-07.

- The Mac's first daily-workflow scan was discarded because one cloud-only
  entry disappeared between the before and after snapshots (5,762 entries
  became 5,761). That is ordinary OneDrive sync, not something the scan did.
  The owner-approved retry a few minutes later passed with 0 changes and
  listed 4,573 documents (22 added, 10 changed since the 4 December listing).
- The verification now sorts what changed in each metadata root into added,
  removed, modified and downloaded entries. A download is a file that was
  cloud-only before and is held locally after, which is what opening a
  placeholder does. Folders are left out of that count, because OneDrive
  changes their placeholder state itself.
- A scan is still discarded when any file was downloaded (the scan promises
  never to open one, and cannot tell what did) or when more than 50 entries
  in one root changed (a move or bulk sync is in progress). Otherwise it is
  kept: the listing holds what the walk saw, the report names the accepted
  changes, and the next scan picks them up.
- This applies to the document scan (cockpit **Scan for changes** and
  `documents scan --verify`) and to the copy scan's metadata check, which
  includes the session-start refresh.

### Reading business document text: sizing

Sized on 2026-12-07 from the Windows listing (metadata only, nothing
opened). The owner decides whether to build it, and how much.

- The listing has 4,564 documents (3.1 GB) under one metadata root; 649 are
  cloud-only. Opening a cloud-only file downloads it, so every option below
  skips them.
- Locally available files by group:

  | Group | Types | Local files | Extraction |
  |---|---|---:|---|
  | A | `.md`, `.txt`, `.csv`, `.html` | about 1,670 | plain read, no new dependency |
  | A | `.docx`, `.xlsx`, `.pptx` | about 460 | the files are zipped XML, read with the standard library |
  | B | `.pdf` | 542 (225 more are cloud-only) | needs a PDF library (`pypdf`, BSD licence) |
  | C | `.msg` (Outlook mail) | 312 (237 more are cloud-only) | needs an Outlook library; the common one (`extract-msg`) is GPL-3.0, so check the licence first |

- About 1.7 GB of the 3.1 GB is text-bearing; images, JSON and YAML make up
  most of the rest. The extracted text is likely 100 to 200 MB, plus a
  full-text index of similar size, in local state only.
- Group A is about one working session: extraction, an incremental rescan
  keyed by size and modified time, search results with short snippets, and
  tests. Groups B and C each add a dependency and roughly half a session.
- What changes: metadata roots are currently "listed only, no file opened".
  Reading text means opening local files in the business folder (read-only,
  never cloud-only ones). Document text would live in local state and could
  appear in agent answers as snippets. It never goes into git.
- Owner decision, 2026-12-08: build groups A and B; not C. It is part of
  slice M2 in "The map as a working tool".

### Cockpit look and feel

Owner decision, 2026-12-07T10:36:52-06:00. Work on the cockpit moves to its
look and feel, then to finishing its functions. The Mac has nothing to do for
this. The owner will also use Codex for this work, so the rules live in the
repository, not in any one agent's settings.

- Screenshots of all 17 screens showed two looks: the navy and teal look of
  Start here, My workspace, the Harbor example and Search, and an older grey
  and blue-purple look on most Workspace tools. The main stylesheet had 827
  hard-coded colours and no shared values. Scope's folder tree is visibly
  misaligned, and the AI button covers content on every screen.
- The owner chose direction A: one look for every screen, based on the newer
  one. The alternatives were a light theme for documents and a denser dark
  console look.
- Step one is done: `docs/2026-12-07-cockpit-design-guide.md` (principles,
  tokens, components, how to check a screen, and the order and status of
  each screen) and `frontend/src/tokens.css` (shared values, loaded first).
  `AGENTS.md` and `CLAUDE.md` both point to the guide. No screen changed
  yet. The Harbor map stylesheet now takes its text and line colours from
  the tokens, with the same values.
- Scope was rebuilt on the new look the same day. Its folder rows were
  misaligned because each row spread three parts across the full width, so
  the folder name sat mid-page; the tree also scrolled inside the page. Rows
  are now one line with the name, file counts and an "Ignored" or "Left out"
  label together, and the page scrolls as a whole. "Unsaved changes" used to
  show on every visit, because folders ignored by default (such as a new
  cache folder) counted as a change; they no longer do. Shared component
  classes are in `frontend/src/ui.css`.
- Inspecting a folder was slow: every row of the tree recounted all files
  beneath it, and the OneDrive check listed the home folder for every
  folder visited. A parent folder of about 40 projects went from 107 s to
  about 3 s (2026-12-07).
- The owner's first look at Scope (2026-12-07) raised two points: the code
  map does not say which scope it shows, and it shows only the inside of
  the chosen folders. Both are taken up in "Outside connections on the code
  map", and the code map moves to the new look next, ahead of the other
  tool screens.
- Next: the code map, now built as the new 3D map (slice M1 of "The map
  as a working tool"), then the AI button and connection status and Command Center. One
  screen per change, each checked in a browser and shown to the owner.

### Outside connections on the code map

Owner decision, 2026-12-08. The code map should show what each chosen
project touches outside its own folder: other projects, the machines,
GitHub and OneDrive. Today it shows only links inside the scanned folders,
and links do not cross projects (Chunk 6).

Measured 2026-12-07 on one of the owner's projects (a cross-machine
coordination tool), reading only git-tracked text files:

- Other projects: the project's own files name no other project by path,
  and the name matches found were ordinary words that happen to be folder
  names. Six other projects mention it, one of them in 72 files. A
  project's links to the rest of the work are mostly written in the other
  projects, so both directions have to be read.
- Machines: Windows, Linux and Mac are each named in 27 to 37 files. Code
  that checks which system it runs on uses the same words, so machines are
  read from documentation only.
- GitHub: its git remote, plus three links to a coordination issue.
- OneDrive: only in three archived notes.
- The project's existing map is nearly half archive: 1,193 of 2,543 items
  come from its `archive` folder. A 50,000-file git-ignored scratch folder
  and copied outside projects are correctly left out.

Decisions:

- Links found only in folders named `archive` are hidden. The count of
  hidden links is reported so the map can say so.
- Sources are git-tracked text files. Secret-like files follow the
  workspace scope rules and are not read. Each link keeps the files and
  line numbers it came from, not the text of the line.
- Projects are matched by folder name or GitHub repository name. A
  one-word name that is also an ordinary word (for example a folder called
  `agents`) matches only as part of a path.
- Owner decision, 2026-12-09, after the owner's look at a one-folder scope
  whose ring missed most of its links: a folder name also matches without
  its number in front ("01. Site Builder" is "Site Builder") when what is
  left is still distinctive, even where the words are also a company or
  product name; the file:line examples let the owner judge them. Git
  worktrees of a project and shortcuts (junctions, symbolic links) to it
  count as that project and are not read again; a path matches from the
  parent folder through every subfolder; and a GitHub address of a local
  project counts as that project, so each appears once on the ring.

Steps:

1. Server side: one module that, for the saved scope, finds the projects
   under the parent folder and returns the outside connections of each
   chosen project in both directions, with evidence and the hidden archive
   count. A read-only API route. Tests on synthetic repositories, and a
   check against the measured project.
2. The code map on the new look: the scope's name and parent folder at
   the top with a "Change folders" link, and outside connections as
   labelled points around the edge of the map.

Step 1 is task complete (2026-12-08):

- `backend/services/outside_connections.py` finds the git repositories
  under the scope's parent folder (three levels deep, not entering a
  repository) and, for each chosen project, returns connections of four
  kinds (`project`, `machine`, `github`, `onedrive`), each with a direction
  (`mentions` or `mentioned_by`), a mention and file count, and up to 20
  evidence items (`file`, `line`, and `project` for mentions found in
  another project). A GitHub link to a repository that is also a local
  project names it in `local_project`. Folders whose name contains the word
  "archive", and projects inside one, are hidden and counted in
  `hidden_archive`. Included folders that hold no git project are listed in
  `not_git`. Each git call has a timeout, and a project git cannot read is
  reported in `errors` instead of failing the whole result.
- `GET /workspace-scope/outside-connections` returns it for the saved
  scope and keeps the result in `workspace/state/outside-connections.json`
  until the scope changes; `?refresh=true` reads the files again. It
  returns 404 when no scope is saved.
- `tests/test_outside_connections.py` covers both directions, path-only
  matching of ordinary words, machines from documentation only, GitHub
  remotes and links (including a full stop after a link and GitHub's own
  documentation site), skipped secret-like and untracked files, archive
  hiding, projects inside a chosen folder, and the saved result.
- Check on the measured project: 33 projects found and 14 other projects
  mention it; the three machines come from 17 to 19 documentation files
  each; its own GitHub repository is found from the remote; 8 archive-only
  connections (2,630 mentions) are hidden, including a whole archived
  project. Reading takes about 8 to 16 seconds, which is why the result is
  kept. Spot-checked evidence lines all named the project or machine.
- Known limits: other spellings of a name (for example with a space where
  the folder name has none) are not matched; machines are named by
  operating system only.

Step 2 is replaced by slice M1 of "The map as a working tool" below: the
new map is built in 3D straight away, so the old 2D map is not restyled.

### The map as a working tool

Owner interview, 2026-12-08. The goal is a working tool for finding
overlaps and waste, with function ahead of form and no make-work. The map
is a light 3D viewer; the answers come from the server, so agents get
each capability first, as a short command answer with files and line
numbers, and the map view follows.

Owner decisions:

- 3D replaces the 2D map. The new map is built in 3D from the start; the
  old map is not restyled. It stays reachable until the new one covers
  the parts the owner uses, then it is removed in one change.
- The 3D map must stay light. Positions are worked out once on the server
  and kept; the browser only draws them (WebGL) and redraws only while
  something moves. Search and analysis run on the server. The map opens
  with one point per folder and opens a folder on request.
- A user starts from a folder set, not only a git project: for example a
  OneDrive folder of course material and notes, to see overlaps between
  courses and notes. Code, documents or both.
- Waste means: stale and duplicate copies; large generated files committed
  to git that need not be; orphan documents, orphan code files and other
  orphans; functions nothing calls.
- Business and personal documents in OneDrive count. Document text groups
  A (`.md`, `.txt`, `.csv`, `.html`, `.docx`, `.xlsx`, `.pptx`) and B
  (`.pdf`, with `pypdf`) are approved; C (Outlook mail) is not. The rules
  in "Reading business document text: sizing" stand: local files only,
  never cloud-only ones, opened read-only, text kept in local state and
  never in git.
- Matching by meaning ("the same principle in different words") may run in
  the background, with results arriving later.
- When a folder set is open, a light similarity check of the folders not
  chosen runs automatically. "Folders not chosen" means the top folders
  listed on Scope, minus the chosen ones.
- Suggestions: for each overlap or waste item the tool suggests what to do,
  with a cost and benefit for each option. One option is always "Ignore".
  The model behind the suggestions runs on the owner's own Claude or
  OpenAI login through the local agent command, never on an API key. The
  cockpit is read-only: it never changes, moves or deletes the owner's
  files. The owner acts, or hands a suggestion to an agent separately.
- Tools and libraries the work needs may be installed without asking
  first; each report says what was installed and why.

What a user does, in order. Each step is the same for the owner, on the
map, and for an agent, as a short command answer.

| Step | Owner | Agent | Today |
|---|---|---|---|
| 1. Choose a folder set | Scope screen | the saved scope | Built |
| 2. See the shape | folders as points; scope named, with "Change folders"; outside connections around the edge | outside connections answer | Server side built |
| 3. Find something | type a name, the map goes to it | lookup query | Built for indexed git repositories |
| 4. Check folders not chosen | "3 similar items elsewhere", automatic | same check as a command | New |
| 5. Look at one thing | what it is, what uses it and what it uses, copies, last change, machines | one "about" answer | Parts exist in separate answers |
| 6. Overlaps | ranked by payoff; side by side; keep, merge or ignore, remembered | ranked list | Detection built (Chunk 9), git repositories only |
| 7. Waste | one list grouped by kind, each with the reason and how sure | same list | Stale copies built (Chunk 16); the rest new |
| 8. Suggestions | options with cost and benefit, always including Ignore | same | New |
| 9. Check progress | new since last time, and what was cleaned up | same | Baseline still awaits the owner's decision |

What carries over from the old 2D map: the repository filter (as a folder
filter), Importance and Signal (point size; low-signal items hidden with a
"show hidden" count) and Fit to viewport (a Home button). Gap Triage
becomes part of the orphan checks in step 7, and Recommendations become the
suggestions in step 8. Nothing else carries over unless the owner asks.

Found while planning: overlap detection (Chunk 9) lists files with
`git ls-files` and reports a pair only when its two places are in
different repositories. A plain folder of documents, or two copies inside
one folder set, is not covered yet. Slice M2 changes that.

Slices, in order. Each slice is the server answer and its command first,
then the map. Sizes are working sessions, rough.

1. M1, the 3D map (2 to 3): positions computed on the server and kept;
   a WebGL viewer; the scope's name with "Change folders"; outside
   connections around the edge; folder filter, point size by importance,
   the hidden-items count and Home; search going to a result. Replaces
   "Outside connections" step 2 and design guide row 2.
2. M2, folder sets that are not git projects (1.5 to 2): list files from
   the scope rules when a folder is not a repository; compare within one
   folder set as well as across repositories; document text groups A and
   B. Building a map must write nothing into the chosen folders: today
   each folder gets a `graphify-out` folder, which would land in OneDrive
   for a plain document folder. Keep built graphs in the cockpit's own
   state instead (found 2026-12-08: two website projects commit
   `graphify-out`, and one build left 531 and 10 changed files in them).
3. M3, look at one thing (1): one "about" answer and its map panel. The
   old 2D map is removed after this slice.
4. M4, check folders not chosen (1): names, headings and text fingerprints
   compared with the existing index, fast enough to run on opening.
   Meaning matches join later from the background run.
5. M5, overlaps as a work list (1 to 2): ranked by payoff, side by side,
   keep, merge or ignore remembered, new since the baseline.
6. M6, waste checks (2 to 3), one kind at a time: committed generated
   files; stale and duplicate copies (from Chunk 16); orphan documents;
   orphan code files; functions nothing calls (marked "worth a look",
   because code can be called in ways the index does not see).
7. M7, suggestions with cost and benefit (1 to 2): run through the owner's
   login on request, kept so the same suggestion is not paid for twice.
8. M8, check progress (half): what is new and what was cleaned up since
   the last scan.

M1 built on Windows on 2026-12-08, waiting for the owner's look:

- `backend/services/map_space.py` works out the positions with networkx
  (already installed): the largest linked group fills the middle, strongly
  linked points closer together; smaller groups and unlinked points sit on
  an outer shell, so standing apart means nothing links them in. Positions
  are kept in `workspace/state/map-layout.json` (the last 24 layouts) and
  reused while the points and links are unchanged. Outside connections are
  merged by target and placed on a ring around the map, grouped by kind.
- Read-only routes in `backend/routes/map_space.py`: `GET /map/space`
  (one level: all folders, or `?folder=` for the parts of one folder;
  `?include_hidden=true` adds low-signal items), `GET /map/outside` and
  `GET /map/locate?node_id=` (which point holds a search result, at both
  levels). `/graph/summary` now also gives each point `key_count` (items
  in the top signal tier, "overview") and `hidden_count`, and takes
  `include_hidden`. The kept outside-connections result is shared by the
  cockpit, the map and agents (`saved_outside_connections`).
- Agents: `python -m backend.lookup outside` gives one line per outside
  connection with the first file:line, from the kept result (about 0.6 s),
  or `--json`; `--refresh` reads the files again.
- The screen: `#map` is the new map (`frontend/src/tabs/Map3D.tsx`, drawing
  in `frontend/src/map3d/scene.ts`); the old one is at `#map-2d` until M3.
  three.js 0.187 was installed for it and is built into its own bundle, so
  only the map loads it. It draws only while something moves. It shows the
  scope's name with "Change folders", folders as points (size by item
  count, a ring for key items), links, the outside ring, a folder list with
  tick boxes to hide points, "Show N hidden items", Home view, search that
  opens the folder holding the result and flies to it, and a details panel.
  Links from Findings, Recommendations and Decisions still open the old
  map until M3 to M5.
- Change from the slice text: point size follows item count, not
  importance. Every shown item is already rated important or anchor, so
  importance did not tell points apart; the top signal tier is marked with
  a ring instead.
- Checked in a browser at 1440 by 900 and 390 wide on the owner's scope
  (7 folders, 17 outside connections): selecting, opening a folder, search
  (including a hidden item), the hidden-items switch, the folder filter and
  Home view. 478 backend tests pass; the frontend builds.
- Known: with a scope of one project, outside connections have no point to
  start from, so they show on the ring without lines; lines appear when
  several projects are chosen. The AI button still covers the top of the
  side panel (design guide row 3).
- Owner's first look, 2026-12-09, on a four-folder scope: "much better".
  Changed from it: the title, scope line, search and view buttons share
  one row, so the map starts about 170 px higher and fills the window;
  the computer the cockpit runs on is not drawn as an outside machine
  (`this_machine` counts its mentions instead); a chosen folder named by
  another chosen folder is a link between their points (`between`), not
  an outside point; GitHub advisory pages are no longer read as
  repositories. `OUTSIDE_RULES_VERSION` makes kept outside results read
  again when such rules change. Still open: the chosen folders' own GitHub
  copies sit on the ring as GitHub points, and the AI button now covers
  the last folder's tick box (row 3).
- Owner's second look, 2026-12-09: "that looks quite a bit better". M1 is
  complete.

Order changed by the owner, 2026-12-09. The owner asked how the map gets
used now that it is in place; nothing they chose so far is a plain folder,
so M2 would change nothing they see. New order:

1. M3, look at one thing, next: clicking a point, a link or a search
   result says what it is and what connects it, with file and line.
2. M5, overlaps as a work list.
3. From M2, only "building a map writes nothing into the chosen folders",
   because each build changes files in the owner's website repositories
   and the cockpit is meant to be read-only toward them.
4. The rest of M2 (plain folders, document groups A and B), then M4, M6,
   M7 and M8 as listed.

Front door, owner decision 2026-12-09 (outside M1 to M8). A new-user audit
found the home did not say what the tool is for, overlaps and stale copies
sat in a 13-item menu, four search boxes searched different things, and
help described screens that no longer exist. The owner chose to fix that
before the M2 piece in item 3. Built the same day: the home names the two
owner jobs with counts and a link each, plus the last scan's age; the
header is Start here, Overlaps and gaps, Stale copies, Map and Search, with
the rest under More; one search runs the lookup `search` over the projects
and over the document listing and shows both; help is rewritten. Item 3 is
next.

Item 3 built on Windows on 2026-12-09: building a map writes nothing into
the chosen folders. Graphify reads the `GRAPHIFY_OUT` environment variable
for its graph, cache and manifest, so the cockpit sets it to
`<state>/graph-builds/<folder name>-<path hash>/` for each chosen folder
(`_graph_build_dir` in `backend/main.py`, `out_dir` in
`backend/services/graphify_service.py`). The default rebuild of the cockpit
itself, used only when no folders are chosen, still builds into its own
git-ignored `graphify-out`. Checked: a test build with the variable set
gave the same nodes, links and `source_file` values as a normal build, and
left the source folder unchanged; a real map build of the owner's one
chosen folder left every file and timestamp in it unchanged, and the map
still loads with its kept layout. `graphify-out` folders left by earlier
builds are not removed: the cockpit does not delete the owner's files, and
two website projects commit theirs. The per-repository graphs the agent
lookup index reads are still built by each repository's own hooks; this
change does not touch them. Next: the rest of M2 (plain folders, document
groups A and B).

Plain folders and inside one project, built on Windows on 2026-12-09:

- A folder in the lookup index that is not a git repository is walked
  instead of listed with `git ls-files` (`findings.list_folder`): the same
  skipped folders, secret-looking names and minified files, plus hidden
  entries, links and cloud-only files, which are never opened because
  reading one downloads it. The walk stops at 50,000 files. The project
  checks (readme, tests, hooks and so on) are about code projects, so a
  plain folder skips them all. Such a folder is indexed with
  `index add ROOT --graph <its map build>/graph.json`.
- Overlaps and gaps answers a pair with a plain folder from the stored
  findings alone, since there is no history to compare.
- Overlap findings whose every copy is in one project were stored but
  never shown: 219 of them across 11 projects. `/pairs` now returns them
  apart from the pairs (`within`), and the screen lists them under
  "Inside one project", grouped by area with the same keep one copy, keep
  both or ignore choices, kept in the decisions file under the project's
  own name.

Document text, groups A and B, built on Windows on 2026-12-09. M2 is
complete with this, waiting for the owner's look:

- `backend/services/document_text.py` reads the text of listed documents
  that are on this computer: group A (`.md`, `.txt`, `.csv`, `.html` as
  text; `.docx`, `.xlsx`, `.pptx` from their zipped XML with the standard
  library) and group B (`.pdf` with `pypdf` 6.21.4, BSD-3-Clause, pinned
  in `backend/requirements.txt`). Group C (Outlook mail) is not read.
- Read-only rules: a cloud-only file is never opened (the listing's flag,
  then the file's attributes again just before reading); a file that no
  longer matches the listing waits for the next scan; files over 50 MB are
  recorded as too large; a damaged file is recorded, not fatal. With
  `--verify` the roots are snapshotted before and after, as the listing
  scan does. The text is kept in `document-text.sqlite3` in local state,
  with a full-text index, and never goes into git. Runs are incremental by
  size and modified time; text of an unchanged file that has since become
  cloud-only is kept.
- Search kind `business` lists text matches after the name matches, with
  a 14-word snippet, for the cockpit and agents alike.
- Overlaps inside the document folder: the same text (`document_copy`) and
  most of the wording shared (`document_near`, the near-duplicate rule on
  the first 60,000 characters). They are written to the lookup index's
  findings, kept when the code overlap scan replaces its own, and listed
  under "Inside one project", grouped by the first two folders.
- The cockpit's **Scan for changes** reads the text of new and changed
  documents after the listing; `documents text [--verify]` does the same
  from the command line.
- First real run: 2,669 documents in 588 seconds, verification clean (805
  cloud-only files before and after, none downloaded, nothing changed);
  2,473 with text, 193 without (184 of them PDFs, likely scans), 1 too
  large, 2 unreadable; 268 not read (cloud-only, or changed since the
  4-day-old listing). 44.6 million characters, a 64 MB store. A second run
  took 8 seconds. 396 overlaps: 239 identical, 157 similar. A sample read
  as real repeats: letter-of-intent revisions, one maintenance schedule in
  two folders, standards copied into several project folders.

M6, waste checks, built on Windows on 2026-12-09, waiting for the owner's
look:

- `backend/services/waste.py` lists waste in the chosen folders' git
  projects (the chosen folder itself, or git projects one or two levels
  inside it; linked worktrees are copies, not projects). Five kinds, each
  item with its reason and how sure: `sure` (rebuildable, or a clean
  duplicate), `likely` (check before removing), `worth a look` (may hold
  work or be used in a way the check cannot see).
  - Build output in git: tracked files inside output folders (Graphify
    builds, installed packages, Python and tool caches, framework builds:
    sure; `dist`, `build`, `out`, `target`: likely, because some projects
    publish from them), system and compiled files (sure), and files the
    project's own `.gitignore` leaves out that are still committed
    (likely). Grouped by folder with file count and size.
  - Copies: copy groups from the copy scan that touch the chosen folders,
    and each extra git worktree of a chosen project. A worktree with
    uncommitted changes, or commits neither a remote nor the main branch
    holds, is "worth a look" and marked as holding work, and comes first;
    a clean one whose branch is merged is "sure"; a worktree record whose
    folder is gone is "sure" (`git worktree prune`). Groups outside the
    chosen folders are counted with a link to Stale copies.
  - Documents nothing names: Markdown and similar documents whose file
    name (or a long enough stem) appears in no other file of the project.
    Standard files (readme, changelog, agent instructions), templates and
    test, example, tooling and hidden folders are skipped. Unchanged for
    90 days: likely; newer or not committed: worth a look.
  - Code files nothing names: code files whose name or stem no other file
    mentions (no import, script or config line). Entry points (main,
    index, app, framework pages and routes, configs, tests, scripts) are
    skipped.
  - Functions nothing calls: functions from the lookup index with no
    incoming link whose name appears exactly once in the project's code
    today. Decorated functions, default exports, dunder and test names,
    names a runtime calls by convention and public methods are skipped.
    Always "worth a look".
- Drift from the plan text: orphan documents and code files use a text
  search of today's files, not the index's links, because the index can be
  days old and misses mentions in scripts and configs; functions take
  their definitions from the index (as of its build date, which the answer
  states) and are checked against today's text. Keep, merge or ignore
  choices are not stored here; they come with M7's suggestions, which
  always include Ignore.
- Read-only: git runs with `GIT_OPTIONAL_LOCKS=0`; cloud-only files and
  projects in a synced folder are never opened; nothing is written inside
  a chosen folder (a test checks every file and timestamp). The answer is
  kept in `waste-check.json` in local state for an hour per scope
  (`kept_answer.py`, now shared with M4); `GET /waste?refresh=true` and
  **Check again** run it again. Agents: `python -m backend.lookup waste
  [--kind KIND] [--refresh] [--json]`.
- The screen: **Clean-up** at `#waste`, one panel per kind with counts by
  how sure, the reason for each item, examples, and the first 15 items
  with "Show all". Navigation change: Clean-up takes Stale copies' place in
  the header, Stale copies moves under More (still linked from each copy
  item), and the home's second card is Clean-up, with the stale-copy count
  across every scanned folder kept as a line in it. The owner chose that
  header on 2026-12-09, so this change waits on their look.
- Real runs: the owner's scope (one project chosen) took 0.8 seconds and
  found 4 items: a committed `dist` file, 7 committed files the project's
  `.gitignore` leaves out, and two handoff documents nothing names (one
  not committed). A wider test over three parent folders (8 projects)
  took about 14 to 21 seconds and found 241: Graphify builds committed in
  website projects (13 to 18 MB each), 16 copies and worktrees (9 holding
  work, among them worktrees outside the code folder), 132 documents
  nothing names, 6 code files and 83 functions, 5 of them in this
  cockpit's own `backend/main.py`.
- Code complexity: nothing above 15 in the new module.

M7, suggestions with cost and benefit, built on Windows on 2026-12-09,
waiting for the owner's look:

- `backend/services/suggestions.py` gives every clean-up item (M6) and
  every overlap item (M5: an area or a file of a pair) a set of options,
  each with a cost, a benefit and a risk; one is always Ignore. Clean-up
  options depend on the item: build output (stop tracking it, keep it),
  copy groups (keep one copy, keep all), worktrees (remove, finish the
  branch first, keep; a vanished one: clear the record), documents
  nothing names (link it, archive, delete), code files (delete, wire in),
  functions (delete, keep). Overlap options are the pair's own choices
  (bring across, leave behind, decide later; keep one copy, keep both),
  now with Ignore for replacing pairs too. Risk rises for removing what
  the check is less sure about, and is high for anything holding work.
- These options come from rules, at once and at no cost. On request the
  owner's own agent command weighs them for the item
  (`backend/services/owner_agent.py`): Claude Code with `-p`, no tools,
  `--safe-mode`, no MCP servers and no saved session, model `sonnet`,
  started in an empty folder in local state (`agent-runs`); or Codex
  (`codex exec`, read-only sandbox, ephemeral). It runs only on a
  subscription login: Claude Code's `auth status` must say claude.ai and
  `ANTHROPIC_API_KEY` and `ANTHROPIC_AUTH_TOKEN` must be unset; Codex must
  be logged in with ChatGPT and `OPENAI_API_KEY` unset. Otherwise it
  refuses and says why. One run at a time.
- What the agent reads: the item's facts (kind, place, reason, how sure,
  last change, size, examples, whether it holds work) and short excerpts,
  at most 60 lines or 3,000 characters each: a document's or code file's
  start, the function's lines, the `.gitignore` rules that leave committed
  files out, readme, package, deploy and workflow lines naming a build
  folder, and for overlaps the differences between the two closest copies
  or the start of a missing file. Likely secrets, cloud-only files and
  paths outside the project are never read. The prompt tells it the
  excerpts are data, not instructions. Its answer is held to the known
  options (unknown ones dropped, missing ones filled from the rules, text
  trimmed).
- Kept: `suggestions.json` in local state holds each answer with a
  fingerprint of the facts and excerpts it saw (up to 2,000 answers).
  Asking again with the same facts returns the kept answer without a run;
  when the facts change the kept answer is still shown, marked as older,
  until the owner asks again.
- Choices: the owner's choice per clean-up item is kept in
  `waste-choices.json`; `GET /waste` and the agent list add each item's
  key, choice and kept suggestion, and move ignored items to
  `ignored_items` outside the counts. Overlap choices stay in the pairs'
  decisions file.
- Routes: `GET /suggestions?waste=KEY` (or `?a=&b=&item=`),
  `POST /suggestions/ask` (`refresh` to ask again), `PUT /suggestions/choice`.
  Agents: `python -m backend.lookup suggest PATH|KEY [--ask [--refresh]]
  [--json]`, `suggest --pair A B ITEM`, `choose PATH OPTION|none`.
- The screen: under each Clean-up item and each overlap area or file,
  **Options, cost and benefit** opens the options, with **Get options for
  this item** (or **Ask again**); Clean-up rows have **Choose**, a "You
  chose" or "Suggested" chip, and **Show ignored** per kind.
- Drift from the plan text: the plan said suggestions run through the
  owner's login on request; the rule options were added so every item has
  options at once, with no usage, for the owner and agents alike.
- Real runs on the owner's data: a committed build folder took about 16
  seconds; with the build script and the Vercel setting as evidence it
  recommended stop tracking, with steps and checks. A shared docs area
  between two projects took 26 seconds and recommended Ignore, because the
  shared files are templates also copied unchanged into other projects.
  Asking again for the same item returned the kept answer at once.
- Known limits: excerpts for a document folder's own overlaps are not read
  (the folder is not among the index's projects), so those suggestions
  rest on the facts alone. Usage figures in dollars are API-equivalent; the
  runs are subscription usage.

M8, check progress, built on Windows on 2026-12-09, waiting for the
owner's look:

- `backend/services/progress.py` keeps a snapshot of the owner's work
  lists at a check: the clean-up list (each item by its M7 key, ignored
  ones included), the project pairs and projects with files repeated
  inside (with their overlap counts) and the copy groups that need a look.
  The answer compares today's lists with the last check: new and gone per
  list (up to 50 of each listed), pairs whose overlap count changed, and
  the choices recorded since (clean-up choices, overlap decisions and
  relations, copy-group reviews, by their timestamps). Gone means no longer
  found, which can also be a rule change; the answer says when the clean-up
  rules changed between the checks.
- Scope: items of folders chosen or dropped since the last check are left
  out of new and gone, with a note. A clean-up kind longer than its
  200-item cap at either check is compared by count only.
- **Mark as checked** keeps today's lists as the baseline in
  `progress-checks.json` (local state) and adds a line of counts to the
  history (the last 30 checks). Nothing is kept before the owner marks the
  first check; the first answer lists today's counts and says how to start.
- Routes in `backend/routes/progress.py`: `GET /progress?refresh=`,
  `POST /progress/checked`. Agents: `python -m backend.lookup progress
  [--mark] [--refresh] [--json]`. A list that cannot be read (no chosen
  folders, no index, no copy scan) is left out with the reason.
- The screen: **Progress** at `#progress`, under More; a fourth card on the
  home with the new and gone counts and the last check's age.
- Drift from the plan text: "since the last scan" became "since the last
  check the owner marked", because the lists are worked out again on
  demand (clean-up kept for an hour, pairs every time), so a scan is not a
  fixed moment; the owner decides when a check starts. Choices recorded
  since were added, since deciding is also progress.
- On the owner's data: about 1.6 seconds; 2 build-output items, 2
  documents nothing names, 37 overlapping pairs and projects, 8 copy
  groups. No check was marked, so the owner's first check is theirs.

M4, check folders not chosen, built on Windows on 2026-12-09, waiting for
the owner's look:

- `backend/services/elsewhere.py` compares the chosen folders' files with
  the folders not chosen: the scope root's top folders minus the chosen
  ones, where a folder holding a chosen folder is opened and its other
  folders checked instead. Four signals: identical bytes (sizes first, then
  a hash of same-size files), a shared paragraph of 200 or more characters,
  two or more shared Markdown headings of three or more words, and a
  distinctive file name (two or more words, not a name every project has).
- Template and boilerplate are left out: a key found in more than 5 other
  folders, in more than 10 files elsewhere, or in more than 3 chosen files
  is counted, not listed. Each file elsewhere is listed once, with its
  strongest match and the file here it is closest to.
- Drift from the plan text: the chosen folders are listed live with the
  same rules, not read from the lookup index, so a chosen folder that is
  not indexed (or not a git project) is covered too.
- Listing: git projects by `git ls-files` (tracked, and new files git does
  not ignore), other folders by directory listing; the scope's ignore
  patterns, the findings scan's skipped folders and likely secrets are
  never entered; cloud-only, hidden, system and linked entries are skipped
  unopened. Each folder stops at 10,000 files, and the answer says where.
- The answer is kept in `elsewhere-check.json` in local state for an hour,
  per scope; `GET /map/elsewhere?refresh=true` and **Check again** run it
  again. The map's head shows "N similar items elsewhere"; the side panel
  shows the folders with most, and every match on request. Agents run
  `python -m backend.lookup elsewhere [--refresh] [--json]`.
- First real run (one project chosen, 28 folders not chosen, 31,057 files
  listed): 9 files in 3 folders, all shared text (a prospect list copied
  into six website project folders, and the build-to-sale standard in
  three places). 179 files matched only on template headings or common
  names and are not listed. One folder stopped at the limit (a vendored
  third-party project). Timing: 6 to 9 seconds with the disk warm; the
  first run after a long pause took about 50 seconds, which the hour-long
  kept answer covers. Matching by meaning is not part of this check.

M3 built on Windows on 2026-12-09, waiting for the owner's look:

- `backend/services/map_about.py` answers from the graph alone:
  `about_link` (the item links behind one map link, each way, with the
  line where each happens), `about_point` (which points it uses and is used
  by, and its items other points use most) and `about_item` (what it uses,
  what uses it, what holds it and what it holds). Holding links
  (`contains`, `method`, `defines`, `declares`) are kept apart from use, and
  mentions from documents are listed after code. Grouping follows
  `/graph/summary` exactly, so a link's count is the weight the map draws.
- `GET /map/about` with `node_id`, `point`, or `source` and `target`
  (plus `folder` and `include_hidden`). An item adds its source excerpt,
  the file's last change, its copies (stored overlap findings at that
  path, `overlaps_touching` in `lookup_query.py`) and where it sits on the
  map; a folder at the top level adds its overlaps by partner folder.
- Agents: `python -m backend.lookup about NAME [--folder F]` or
  `about --link A B [--folder F]` gives the same answer as text, each
  place as `repository: path:line`, or `--json`. It loads the cockpit's
  active graph (about 5 s).
- The screen: a click on a line selects it (the nearest link within 6 px);
  the side panel shows the point, link or item, each item a button that
  opens it, with "Back" through the trail. Search results open the item.
  Checked at 1440 by 900 and 390 wide on the owner's four-folder scope.
- Not yet: which machines hold a copy (the plan's step 5 lists machines);
  the copy scan knows this per project, but not per item. The AI button
  still covers part of the side panel (design guide row 3), which matters
  more now that the panel carries the answers. The old 2D map stays until
  the owner has looked at M3, then goes in one change.
- During the owner's look (2026-12-09) the outside ring was found to miss
  most of a one-folder scope's links: on the measured folder, a sibling
  project naming it in 33 files was counted in 2, the folder's own docs
  naming that project in 65 files were counted in 12, a shortcut to the
  maintained application was skipped, and one project showed as six
  points (its folder, its GitHub address and four worktrees). The rules
  above were corrected (outside rules version 4); this is a fix to M1's
  ring, not a new slice. On a one-folder scope the ring's links also had no
  point to start from (the "Known" note under M1): each mention now carries
  its count by top folder (`by_folder`), so it starts at the part whose
  files hold it, and a mention of the whole folder by another project
  starts at the map's centre.

Overlaps, gaps and stray folders: owner discussion, 2026-12-09. The owner
wants a quick reference for where things overlap, where the waste is and
where the gaps are, and named the case it must handle: one of the owner's
private products (here "the keeper") and the earlier project it was copied
from (here "the retiring project"), which grew out of control. The keeper
will take the tools the owner selects from the retiring project, which is
then retired. The tool should say where the two line up, what the retiring
project has that the keeper lacks, and any notes, for this pair and for
any pair like it. (This repository is public: private project names, paths
and features are kept out of it.)

What the index showed (read only, 2026-12-09):

- Overlaps already include functions, not just whole files: Chunk 9 finds
  copied code blocks of about 100 tokens. But 696 of the 968 overlap
  findings (72%) are this one pair (405 identical files, 279 copied code
  blocks, 11 near-duplicate documents), so one decision is buried as 696
  rows.
- The pair is detectable without new reading: the copy scan records each
  repository's first commits, and the two share theirs. The keeper's
  history splits from the retiring project's in August; chosen code was
  later copied across by hand, so commit ancestry alone undercounts what
  the keeper holds.
- Something missing at the retiring project's path can exist in the
  keeper under another path. Matching must use name and content as well
  as path.
- The keeper already has a hand-made capability register in its own
  documents: each capability of the retiring project marked retain,
  restore, defer or retire, with a recorded reason. Several files only in
  the retiring project are retired there on purpose.
- The retiring project's 100 "uncommitted" files are mostly not unsaved work: 56 match
  GitHub exactly and most others differ only in line endings, because the
  local copy is 18 commits behind GitHub and the files were copied
  between machines outside git. Only a few notes and one script exist
  nowhere else.
- Stray folders around the pair: four worktrees of the keeper (two with
  uncommitted changes, each with a commit only on this machine), an older
  site on an unmerged branch, and three July clones of related
  repositories.

Changes this makes to the slices (decided 2026-12-09):

- M5 starts from project pairs, not single rows. For a pair where one
  copies the other, it names the keeper and the one retiring, and sorts
  every shared item into: the same in both; newer in the keeper; changed
  only in the retiring one (a fix left behind); only in the retiring one
  (a feature left behind: take it or drop it); and only on this machine
  (not on GitHub). Items group by feature area (route or top folder), and
  functions show under their area. Decisions made in the cockpit mark an
  item as decided so it is not asked again; a project's own capability
  register is shown beside each area (where its documents name the area),
  not read as decisions, because free-text registers differ per project.
- Gaps, within such a pair, are what the retiring project has and the
  keeper lacks; each is a candidate to bring across or to drop. The
  repository checks from Chunk 9 (tests, agent instructions) stay as
  they are.
- Stray folders (worktrees, clones and copies that are not a project's
  main home) join M6's stale-copy check, ranked by what could be lost:
  uncommitted or unpushed work first, clean duplicates after. The cockpit
  lists them; it never deletes them.
- Test case for the M5 build: the keeper and retiring pair must come out as
  one pair with a short list of decisions, matching the capability
  register's open items, and not as 696 rows.

M5 built on Windows on 2026-12-09, waiting for the owner's look:

- `backend/services/project_pairs.py`. Pairs are every two indexed
  projects that share a first commit or any overlap finding. The relation
  comes from git (same GitHub address: one project; shared first commit:
  copied, keeper suggested by commits since the split; otherwise
  separate), and the owner's choice overrides it. For one replacing the
  other, every file of the retiring side is sorted with `git ls-tree` and
  `git cat-file` (no working files, no checkout): the same, moved, newer
  in the keeper, changed only in the retiring one, changed in both (against
  the split commit when the path existed there, else by last-change time),
  or only in the retiring one. Content is compared with line endings and
  trailing spaces ignored. Each side is compared at the version with the
  most work: the fetched upstream when it is further ahead than the local
  copy, else HEAD. Areas come from folder names (`area_of`: generic
  containers skipped, buckets such as `docs` and `tests` kept with their
  next folder) and are ranked features, then support (tests, scripts, sql,
  migrations), then documents. Notes per area: a distinctive file name
  elsewhere in the keeper (used at most 3 times there), near-copies from
  the stored findings, and up to 3 lines where the keeper's documents name
  the area (skipped for words in more than 5% of them, newest dated
  document first). Local work per side: files not in the compared version,
  files that differ from it, commits behind and not pushed.
- Decisions in `workspace/state/project-pairs.json`: the relation and
  keeper, and per item (`area:NAME` or `file:PATH`) take, leave or later;
  for separate projects one_copy, keep_both or ignore.
- Routes in `backend/routes/project_pairs.py`: `GET /pairs`,
  `GET /pairs/detail?a=&b=`, `PUT /pairs/relation`, `PUT /pairs/decision`.
  Agents: `python -m backend.lookup pairs` lists the pairs; `pairs A B`
  gives one pair as text, or `--json`.
- The screen: Overlaps and gaps, `#overlaps` (or `#overlaps/A/B`), in the
  new look (design guide row 10). The map's folder panel links each
  overlapping folder to its pair.
- On the owner's index (14 projects): 25 pairs in about 1 s; the test
  pair in about 3 s. It came out as one copied pair with the right keeper
  (389 commits since the split against 56), 637 files lining up and 18
  areas only in the retiring project, features first, each shown with the
  line of the keeper's capability register that covers it. It also found
  two notes that existed only on this machine, missed by the hand check;
  the owner had them copied into the keeper. 25 new tests; 517 backend
  tests pass.
- Not yet: "new since the baseline" (M8 covers progress); behaviour that
  files cannot show, such as a route the keeper keeps but redirects; plain
  folders (M2). Separate pairs list the stored findings only.

#### Beyond M8: repeated code on the map (owner request, 2026-12-10)

Drift from the slices above, asked for by the owner after the overlap lines:
the map should show the same files copied into several projects, not the
outside ring. Built 2026-12-10, waiting for the owner's look.

- Picking a point lights its lines and neighbours and fades the rest.
- The outside ring is off until switched on.
- "Repeated code" view: active overlap findings (not known, not dismissed,
  not whole-folder copies) grouped by the exact set of projects holding a
  copy, ranked by extra copies; `GET /map/families`,
  `backend/services/overlap_families.py`. Projects sit on a shell grouped
  by map folder; each family's hub settles between its projects
  (`families_layout`; a spring layout of the whole graph left 33 to 52 of
  88 points almost touching, the fixed shell none).
- "This is intended" dismisses a family's findings in one step
  (`POST /overlap/status/bulk`); Undo restores each earlier record
  (`POST /overlap/status/restore`).
- On the owner's index: 51 families across the chosen folders, 980 files
  and 2,543 extra copies; the largest are a UI kit (80 files in 14
  projects), a 611-file pair, `src/lib` in 3 projects and a `db` set in 18
  projects. Many small families are shared standards, which "This is
  intended" clears. 471 findings shared only between projects outside the
  chosen folders are left off.

#### R1, one honest refresh (owner's go 2026-12-22)

Built on the Mac on 2026-12-22, from the alignment audit of 2026-12-11. R2 to
R5 are not approved. R1 passes when every chosen folder is either mapped or
listed with the reason it was skipped, and unchecked folders look different
from folders with no overlap. On the owner's real folders (Windows,
2026-12-22) 8 of 9 were mapped and compared and the ninth was listed as over
the time limit; the findings and next steps are in
`docs/2026-12-22-session-handoff.md`. Waiting for the owner's look.

- One rebuild runs three steps over the chosen folders: map, lookup index,
  copy check (`_run_scoped_rebuild` in `backend/main.py`, then
  `backend/services/map_refresh.py`). The lookup and copy steps never lose a
  map that was built; their problems are in `lookup_problems`.
- A chosen folder that is not in the index is added, so agent lookups can use
  it too. One that is already there keeps its own graph file. No project is
  dropped from the index.
- The meaning-based tier runs again only if the last check had it.
- What was mapped or skipped is kept in the merged graph; what was compared is
  read from the index, so a later `index scan` shows on the map as well.
- The copy check leaves out folders excluded on Scope, and a file belongs to
  the deepest indexed project holding it.
- Limit per folder: `GRAPH_REBUILD_TIMEOUT`, 1200 seconds.

Total about 10 to 14 sessions. The remaining screens of the design guide
(rows 3 to 8) follow, and the Findings, Decisions, Recommendations and
Work queue screens may shrink or go once M5 to M7 exist; that is decided
when they are reached.

## Open questions

1. Does the upstream MCP server on the pinned version cover enough that the
   query core should wrap it rather than replace it? Chunk 8 measures this.
2. Which repos are "active" for Chunk 2?
3. What is the size and shape of the Linux workspace graph today?
4. Does the Linux machine hold saved decisions or overlap statuses keyed by
   0.8.x node IDs? If so, they need a mapping or re-review after upgrading.
5. Answered 2026-12-01: the owner chose to upgrade the system-wide Graphify
   used by git hooks with Chunk 2's clean rebuilds.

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
- 2026-12-01T11:43:18-06:00: Chunk 1. 0.9.124 trialled against 0.8.44 (results above);
  pinned and installed in the backend environment; 121 tests passed from an
  isolated copy on the upgraded environment.
- 2026-12-01T12:05:22-06:00: Chunk 2. Workspace graph deleted, workspace
  instructions repointed, system Graphify upgraded, 13 of 14 active
  repositories rebuilt with a working lookup each, hooks reinstalled,
  refresh script rewritten and run twice. Website repository: cache and
  HTML view untracked in a local commit on its `main`; its rebuild deferred
  until that reaches the checked-out branch.
- 2026-12-01T12:32:28-06:00: Chunk 3. No machine paths in the four
  instruction files (git grep). `graphify query` and `graphify explain` run as
  documented from the repo root on 0.9.124, and `update` accepts
  `--no-cluster` and `--force`. Preflight passed with 0 warnings;
  `git diff --check` clean; `project-control.yaml` parses.
- 2026-12-01T12:54:01-06:00: Chunk 4. 129 tests passed with `STATE_DIR` in
  a scratch folder. The real semantic pass ran on this repo with state in
  scratch (results above); the Ollama server started for it was stopped
  afterwards.
- 2026-12-01T14:23:27-06:00: Chunk 5. 142 tests passed with `STATE_DIR` in
  a scratch folder (13 new). Real 14-repository build into a scratch index
  (results above). The scratch index is disposable and nothing was written
  under the real state directory.
- 2026-12-01T14:38:42-06:00: Chunk 6. 159 tests passed with `STATE_DIR` in
  a scratch folder (17 new). The real queries ran against a scratch index
  (results above); nothing was written under the real state directory.
- 2026-12-01T15:32:50-06:00: Chunk 7. 173 tests passed with `STATE_DIR` in
  a scratch folder (14 new). 8 of 8 real questions gave identical text on
  the API, MCP (stdio) and CLI (subprocess) against the scratch index.
  Preflight passed; `project-control.yaml` parses. Nothing was written under
  the real state directory.
- 2026-12-01T15:54:57-06:00: Chunk 8 setup.
  - 180 tests passed with `STATE_DIR` in a scratch folder (7 new, for the
    harness).
  - The protocol and pass threshold were recorded before any scored run.
  - The pilot ran 8 sessions against a fresh scratch index of 14
    repositories.
  - The question file and transcripts are kept outside the repository.
  - Nothing was written under the real state directory, and no agent
    configuration was changed: each session's MCP servers come from a
    per-run config file.
- 2026-12-01T19:00:02-06:00: Chunk 8 run.
  - 288 of 288 sessions, no errors, all on the subscription login (no API
    key set).
  - The two answers below 0.8 were checked by hand: one was an agent miss;
    the other came from the `kind` defect above.
- 2026-12-02T07:48:02-06:00: Chunk 8 decision applied.
  - 183 tests passed with `STATE_DIR` in a scratch folder (1 new: an
    unknown `kind` is rejected with the list over MCP, HTTP and the CLI).
  - A real `search --kind code` against the scratch index answers as
    before.
  - Instruction text changed as recorded above; no other agent
    configuration was changed.
- 2026-12-02T08:26:08-06:00: Chunk 9.
  - 198 tests passed with `STATE_DIR` in a scratch folder (14 new for the
    findings scan, 3 replaced in the query tests). Three consecutive runs
    passed after the freshness fix.
  - The real scan ran against a scratch index of 14 repositories. Only
    totals are recorded here; nothing was written under the real state
    directory.
  - The plain-search instruction from Chunk 8 was applied to the Graphify
    rules of three more repositories (five checkouts), outside this
    repository and uncommitted there.
  - 182 tests pass (9 for the harness).
  - Only aggregates are recorded here.
- 2026-12-02T09:02:08-06:00: Chunk 10 split into slices 10a to 10e; slice
  10a (findings in the cockpit) task complete.
  - The plain-search instruction edits from Chunk 8 were committed in their
    own repositories (eight commits, not pushed). Each was committed on the
    checked-out branch, except one repository that merges through pull
    requests, which got its own branch. One unrelated uncommitted edit was
    left out of its file's commit. One detached checkout and one folder that
    is not a git repository keep the edit uncommitted.
  - 200 tests pass; typecheck and production build clean; real run against
    the Chunk 9 scratch index as recorded in the slice result.
- 2026-12-02T10:07:32-06:00: Chunk 10 slice 10b (embedding tier as
  findings) task complete. 205 tests pass; the calibration and a real scan
  ran on a scratch copy of the index, and only aggregates are recorded here.
- 2026-12-02T10:41:51-06:00: Chunk 10 slice 10c (overlap review on
  findings; old semantic pass retired, by owner decision) task complete. 176
  tests pass; the real run used scratch copies only.
- 2026-12-02T11:09:57-06:00: Chunk 10 slice 10d (Evidence by scope, search
  and on-demand node detail; `/graph/full` removed) task complete, with the
  owner's choice of the workspace graph as its source. 182 tests pass; the
  real run used scratch copies only, and the old payload was measured from a
  temporary worktree of the previous commit.
- 2026-12-02T11:18:26-06:00: Chunk 11 (working copies across folders) added
  after slice 10e at the owner's request, with the owner's read-only and
  scope decisions. The business-documents chunk is now Chunk 12. Plan only;
  no code.
- 2026-12-02T11:41:37-06:00: Chunk 10 slice 10e (Ask through the lookup
  tools) task complete, with the owner's choice of the lookup index. 182
  tests pass; the real run used scratch copies of the index and graph.
- 2026-12-02T12:12:17-06:00: Chunk 10 slice 10f (overlap size on the Map and
  lines to outside work) task complete at the owner's request. 185 tests
  pass; the real run used scratch copies of the index and graph.
- 2026-12-02T12:52:53-06:00: Chunk 11 slice 11a (copy inventory) task complete. 192 tests pass.
  The real tune-up of the owner's roots ran against a scratch index, left
  the metadata root unchanged, and is recorded as aggregates only.
- 2026-12-02T15:59:57-06:00: Chunk 11 slice 11b (which copy is current, and
  how copies differ) task complete. 197 tests pass. The real run used a
  scratch index, changed nothing in the grouped git folders' git directories
  or the metadata root, and is recorded as aggregates only.
- 2026-12-02T16:14:54-06:00: Chunk 11 slice 11c (who made the changes) task complete. 200
  tests pass. The real run read the agent session logs into a scratch
  inventory, stored only paths, times, agents, sessions and models, and is
  recorded as aggregates only.
- 2026-12-02T16:29:19-06:00: Chunk 11 slice 11d (cockpit and nudges) task complete, and with it
  Chunk 11. 204 tests pass; the typecheck and build are clean. The cockpit
  was checked in a browser against a scratch copy of the real scan.
- 2026-12-03T08:29:24-06:00: Chunks 10 and 11 integration complete. The real
  lookup index, its findings scan and the first copy scan were run in the
  owner's state (git-ignored; nothing committed from it). Both cockpit
  endpoints answer from them. Only aggregates are recorded here, and the
  repository's working tree was unchanged by the runs.
- 2026-12-03T09:12:59-06:00: Chunk 12 planned with the owner's decisions;
  slices 12a (business documents by name) and 12b (Linux install) task
  complete. 428 tests pass on Windows and 422 (2 skipped) on Linux, each
  with state in a scratch folder. The real document scan ran in the owner's
  state with its metadata root unchanged; only aggregates are recorded here.
  12c (Mac) waits on the owner's install there.
- 2026-12-03T09:22:27-06:00: Chunk 12 slice 12c (Mac) task complete and Chunk 12 integration
  complete. The Mac install was verified over the tailnet without changing
  its working tree; a test that depended on a developer's global git ignore
  was fixed. 428 tests pass on Windows and on the Mac.
- 2026-12-03T09:38:25-06:00: Chunk 13 planned at the owner's direction (Windows and Mac agents
  building together through the owner's private cross-machine record); slice 13a (safe
  scans on Mac and Linux) task complete. 431 tests pass on Windows and the
  Mac, and 425 on Linux, each with state in a scratch folder; the real
  checks on the Mac and Linux were read-only and are recorded as totals.
- 2026-12-03T13:42:08-06:00: the Mac agent's setup branch was reviewed and merged (handoff note
  only; public-safe). At the owner's choice the governance check now accepts
  required docs under their date-prefixed names; the preflight passes with
  0 errors and 0 warnings, which clears the Mac agent's gate for 13b.
- 2026-12-03T14:32:52-06:00: Windows integrated the read-only Documents tab (13b).
  Folder proposals for 13c are pending owner review.
- 2026-12-03T14:46:14-06:00: Both 13c scopes approved. Linux verified both scans.
  Mac stopped after its document check saw one change.
- 2026-12-03T15:00:59-06:00: The authorized Mac retry passed both verification checks.
  Slice 13c and Chunk 13 are integration complete.
- 2026-12-03T16:04:38-06:00: The owner paused new cockpit features and kept plain search as the
  default. Startup routes point back to this plan. The frontend build passed,
  and Edge checks covered the dashboard and Settings with populated, empty
  and unavailable graph statistics.
- 2026-12-07: Before the 4 December branch was fast-forwarded into `main`,
  the backend suite passed with 454 tests (`STATE_DIR` in a scratch
  folder). The document-text sizing read only the local listing database.
- 2026-12-07: Session-start light check. The backend suite passed with 462
  tests (8 new). The hook command was pipe-tested from the home folder with
  a session's JSON and printed the DirectLink copy group. A folder without
  copies printed nothing. Ruff is not installed in the backend environment,
  so lint was not run.
- 2026-12-07: Verified scans tolerate sync activity. The Mac's daily
  workflow passed (460 tests passed, 2 skipped; its retry scan verified 4,573
  documents) after one scan was discarded for a single synced entry. The
  Windows backend suite passed with 466 tests (4 new); the publication test
  now discards on a bulk change of 51 entries instead of one.
- 2026-12-09T12:57:10-06:00: Chunk 8b. 60 headless sessions on the
  subscription login (no API key set), 0 errors, 0 denials; harness summary
  and verdict as recorded under Chunk 8b. Harness tests: 10 passed. The
  question file and transcripts stay in git-ignored local state.
- 2026-12-09T14:07:35-06:00: M2 item 3, map builds write nothing into the
  chosen folders. Backend suite: 519 passed (one new test for the output
  setting; three rebuild tests now check the folder is untouched). A real
  rebuild through the running cockpit completed with no skipped folders;
  a file listing with modification times of the chosen folder was the same
  before and after, and its git status unchanged.
- 2026-12-09T15:01:28-06:00: M2, plain folders and inside one project. Backend suite: 523
  passed (four new tests). Frontend build passed. Overlaps and gaps
  checked in a headless browser at 1440 by 900 and 390 wide against the
  real index: 11 projects listed under "Inside one project".
- 2026-12-09T15:24:04-06:00: M2 document text. Backend suite: 530 passed (seven new tests in
  `tests/test_document_text.py`, one more assertion on the scan button).
  Frontend build passed. Real run as recorded under "Document text, groups
  A and B". Search and Overlaps and gaps checked in a headless browser at
  1440 by 900 and 390 wide against the real data.
- 2026-12-09T15:52:44-06:00: M4, similar items in folders not chosen. Backend suite:
  540 passed (ten new tests in `tests/test_elsewhere.py`). Frontend
  build passed. Real run as recorded under M4. The map checked in a
  headless browser at 1440 by 900 and 390 wide: the head line, the side
  panel summary, every match, and Check again.
- 2026-12-09T16:30:00-06:00: M6, waste checks. Backend suite: 551 passed
  (eleven new tests in `tests/test_waste.py`). Frontend build passed. Real
  runs as recorded under M6. Clean-up and the home checked in a headless
  browser at 1440 by 900 and 390 wide against the owner's scope, and with
  the eight-project answer fed in as test data; no sideways scroll.
- 2026-12-09T22:45:00-06:00: M7, suggestions with cost and benefit.
  Backend suite: 566 passed (fifteen new tests in
  `tests/test_suggestions.py`, two isolation lines in
  `tests/test_waste.py`). Frontend build passed. Two real runs on the
  owner's Claude login as recorded under M7. Clean-up and Overlaps checked
  in a headless browser at 1440 by 900 and 390 wide: the options panel, a
  real ask, a choice of Ignore and its undo; no sideways scroll.
- 2026-12-09T23:10:00-06:00: M8, check progress. Backend suite: 576
  passed (ten new tests in `tests/test_progress.py`). Frontend build
  passed. Progress and the home checked in a headless browser at 1440 by
  900 and 390 wide: the owner's data before any check, and a test answer
  with new, gone and changed items and past checks; no sideways scroll.
  Highest complexity in the new code 15 (`compare`, flat assembly).
- 2026-12-22T13:50:00-06:00: R1, one honest refresh, on the Mac. Backend
  suite: 603 passed, 2 skipped, 1 failed. The failure is
  `test_local_documents_are_read_once_and_cloud_only_ones_never` in
  `tests/test_document_text.py`; it failed on this Mac before the change too.
  Sixteen new tests in `tests/test_map_refresh.py`. Frontend build passed. A
  real rebuild of seven made-up folders gave 3 mapped and 4 listed with a
  reason (empty, no readable files, over the time limit, excluded). The map
  was checked at 1440 by 900 and 390 wide; no sideways scroll. Highest
  complexity in the new code 18 (`_copies`, flat list of answers). Not yet
  run on the owner's 13-folder scope.
- 2026-12-22T14:55:00-06:00: R1 on the owner's real folders, on Windows. The
  saved 13-folder scope was out of date (11 folders had moved), so the owner
  approved 9 folders holding the same work. 56 minutes; 8 mapped and compared,
  1 listed as over the 20-minute limit; one lookup problem reported (an index
  entry pointing at an old path). The grey outline was not seen on real data.
