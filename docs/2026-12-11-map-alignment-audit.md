# Code Map Alignment Audit and Owner Interview

Created: 2026-12-11
Last updated: 2026-12-22
Status: audit and interview complete; the owner approved slice R1 on 2026-12-22 and it is built and has run on the owner's real folders, waiting for the owner's look; R2 to R5 wait for the owner's go-ahead
Audience: the owner and any agent continuing the map work in
`docs/2026-12-01-agent-lookup-engine-plan.md` ("The map as a working tool")

## Why

On 2026-12-11 the owner rebuilt the map over a 13-folder scope. Several folders showed
no lines, and the owner judged that the map "doesn't necessarily appear to be getting
to what I need". They asked for an audit against best practice for this kind of tool,
then an interview to align.

## What the map showed, and why (checked 2026-12-11)

| Seen | Cause |
|---|---|
| 11 points for 13 chosen folders | The largest folder hit the 300-second per-folder limit and was skipped. One small folder produced an empty graph. The skip is recorded in `/graph/rebuild/status` but is not shown on the map. |
| Four folders with no lines | The lines come from the lookup index's copy findings (`_active_overlap_report`), last built the day before over a different list of 52 projects. Those folders were never compared. A map rebuild does not re-run the copy check, and the screen does not say what was compared or when. |
| One line far heavier than the rest | One pair held 764 of the 16 lines' 1,043 shared items, most likely one site copied into another. Line weight counts items, not what they mean for a decision. |

The rebuild itself behaved as designed: on timeout `_run_process` stops the whole
process tree and the scoped rebuild moves on to the next folder.

## Best practice for this kind of tool

Sources are listed at the end. Vendor claims are marked as such.

1. **Lead with the decision.** Code-health tools lead with a ranked list of targets
   and use pictures to support it (CodeScene, vendor documentation).
2. **Rank by impact.** Weigh how bad something is against how much it is still
   worked on: change frequency from version history is the usual stand-in (CodeScene;
   an independent multi-case study of the same method).
3. **Give the choices with each finding.** For cross-project copies the usual choices
   are: extract to one shared source, keep one copy and retire the other, or accept the
   copy on purpose. How tangled a copy is with its project helps choose (TUM
   cross-project clone study).
4. **Say what was checked and when.** Every view states its coverage and date.
   Silence must never be read as "nothing found".
5. **Pick the picture for the density.** Node-link pictures read well for sparse
   networks but degrade quickly as density grows, even at about 20 nodes. Matrices
   and lists read better for dense networks (several user studies; results are
   task-dependent).
6. **Use pass/fail checks per project.** Developer portals group simple checks per
   component into scorecards (Backstage Tech Insights, Roadie).

## Where the cockpit stands against that

| Practice | Today |
|---|---|
| Decision first | Picture first; the ranked list is a side panel. The owner chose to keep the picture as the main view (below). |
| Rank by impact | Families rank by extra copies only, with no "still worked on" signal. |
| Choices per finding | "This is intended" and Undo exist. The M7 suggestions exist but are not on the map. |
| Coverage and date | Missing. The map and the copy check cover different folders and dates. |
| Fit for density | 11 points and 16 lines: at the edge, workable in 3D with selection lighting. |
| Checks per project | The M6 waste checks exist but are not shown per project. |

## Owner decisions from the interview (2026-12-11)

1. **The main decision is merging or retiring projects.** Shared code, clean-up and
   finding things come after it.
2. **The 3D picture stays the main view.** It is improved to serve that decision,
   not replaced by a list or grid.
3. **Connected means:** copied files or code, one project uses the other, and same
   purpose or topic. "One began as a copy of the other" was not chosen.
4. **One refresh updates everything.** It rebuilds the map and re-runs the copy check
   over the same folders, with a progress line. Slower is acceptable.
5. **Points are real projects, grouped under their top folder.** Top folders that hold
   several projects are opened up.
6. **A retire candidate shows any of these signs:** not changed in months; another
   project covers it; never finished; sits in an archive folder but still looks active.
7. **Purpose is judged by an agent on the owner's own login,** Claude or ChatGPT,
   through the local agent command, never an API key. It is kept so it is not paid
   for twice.
8. **Large folders are mapped with more time.** The per-folder limit is raised and
   progress is shown, so the largest folder stops dropping out.

## Proposed slices (drift from M1 to M8, flagged)

M1 to M8 are built and await the owner's look. These slices change the map's purpose
from "show the shape" to "support merge-or-retire", so they are new work, not M1 to M8.
Each slice delivers the backend answer first, then the view.

- **R1, one honest refresh.** One rebuild covers both the map and the copy check over
  the saved scope. It has a longer per-folder limit for large folders and shows
  progress. The map always states what it covers: folders mapped, folders skipped
  with the reason, and when copies were last checked. **Owner's go: 2026-12-22.
  Built 2026-12-22;** see "R1, one honest refresh" in the plan.
- **R2, projects as points.** Real projects (git repositories and folders with a
  project manifest) inside the chosen folders become points, grouped under their top
  folder.
- **R3, retire signs.** For each project: last change, share of its files found
  elsewhere, size and finish signals, and an archive path. Shown on the point and in
  its panel.
- **R4, three kinds of connection.** Copies (built), uses (dependency manifests, path
  and link references), and purpose (a kept one-line purpose per project from the
  owner's login, compared across projects). Each kind can be turned on and off on the
  map.
- **R5, the decision panel.** Clicking a project shows its retire signs, its strongest
  connections by kind, and the choices (merge into another, retire, keep), all
  remembered. The cockpit stays read-only: the owner or an agent acts separately.

## Sources

- CodeScene, Hotspots: https://codescene.io/docs/guides/technical/hotspots.html (vendor)
- CodeScene, Prioritize technical debt by impact: https://codescene.com/blog/prioritize-technical-debt-by-impact/ (vendor)
- Technical Debt Friction for Maintenance Prioritization: https://arxiv.org/pdf/2607.01850
- Hauptmann et al., Assessing Cross-Project Clones: https://wwwbroy.in.tum.de/publ/papers/IWSC13Hauptmann.pdf
- Okoe, Jianu, Kobourov, Node-link or adjacency matrices: https://arxiv.org/pdf/1709.00293.pdf
- Henry, Fekete, McGuffin, NodeTrix: https://arxiv.org/pdf/0705.0599
- Roadie Tech Insights: https://roadie.io/product/tech-insights/ (vendor)
