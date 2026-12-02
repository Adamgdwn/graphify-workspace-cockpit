# 2026-07-08 - Architectural Convergence Handover

Last Updated: 2026-07-08
Owner: Adam Goodwin
Status: Owner-confirmed decisions — hold position until Verandi is ready

## What This Covers

Strategic architectural decisions made on 2026-07-08. No code was modified this
session. These decisions change the system layer map and supersede several prior
planning assumptions. Any agent resuming work in this repo or in adjacent systems
(Freedom, Graphify, AG Operations) must read this before making architectural
choices.

---

## Decision 1: GAIL OS is Eliminated (Final)

GAIL OS (Guided AI Labs Operating System) is eliminated as a separate system
layer. This is a final, owner-confirmed decision — not a hypothesis.

**Why this is the right call:**

GAIL OS was built primarily as an M365 integration hub and API gateway. These
are functions — not a system with its own independent vantage point or authority.
No governance logic (supervisory veto, authority issuance) was ever actually
built into GAIL OS; it was planned but not implemented. The M365 work GAIL OS
was focused on will be replaced with a custom, lighter, more nimble solution
anyway.

The core principle Adam articulated: **functions are not systems.** Planning
instinct elevates functions to named systems. This is the divergence trap. GAIL
OS was a function masquerading as a system through accumulated naming and scope.

**Where GAIL OS's functions go:**

| Function | New Home |
|---|---|
| M365 / API connectivity | Lightweight connector module inside Freedom |
| Tool routing and orchestration | Freedom's OS infrastructure layer |
| Governance / constitutional validation | Policy entities in CNS, applied by Freedom |
| Supervisory gate before AG Operations | Validation step inside Freedom, consulting CNS |

**Impact on existing specs:**

- `docs/specs/2026-06-28 - GAIL Graph Fact Import Boundary.md` (20E) is
  **superseded**. Do not implement. Archive for historical reference only.
- GAIL OS is no longer a valid system reference in planning, ADRs, or future
  implementation work.
- The 20D contract (CNS API, 5 approved write lanes) is **unaffected**. CNS is
  the foundation; the write lanes remain valid.

---

## Decision 2: Verandi — The New Tactile OS Layer

**Verandi** is the name for the new operating system / tactile portion. It is
being designed now by a parallel agent in the Freedom workspace. Hold position
in this repo until Verandi's shape is ready.

Verandi's role in the architecture:
- Tool access and API surface
- Connector management (M365, external integrations, browser, services)
- The tactile execution layer — the "hands" of the system
- Bridges Freedom's cognitive orchestration to AG Operations' field execution

Verandi is being built from first principles, not from GAIL OS's leftovers. The
custom M365 integration Adam plans will be lighter and more nimble than GAIL OS's
approach — it will live as a connector inside Verandi, not as a system of its own.

---

## The Converged Architecture

Four genuine systems, each with an independent vantage point and authority:

```
Graphify / CNS       ← epistemic foundation (immutable, auditable, independent)
      ⟺  (nearly borderless coupling — being designed)
Freedom              ← AI OS, cognitive engine, mission orchestration
      ↓
Verandi              ← tactile OS, tool access, API surface, connectors
      ↓
AG Operations        ← field execution (receives authorized missions, acts)
```

**The Graphify ↔ Freedom coupling** is the key design direction: these two
layers will be wired together so tightly they are "almost inseparable and without
borders." They remain conceptually distinct — Graphify holds immutable epistemic
authority; Freedom holds cognitive agency — but the integration surface will be
near-seamless. This is the next major architecture decision after Verandi is
defined.

**What makes this "years ahead of its time"** is not the number of layers but
the epistemic institution at the base. Most agent architectures have no
equivalent of Graphify/CNS — immutable provenance, traceable authority, approved
write lanes, and constitutional policies that Freedom can consult before
authorizing field execution. The layers are ordinary. The foundation is not.

---

## What Did Not Change

- **Phase 3 CNS substrate work** (Cluster 1: Chunks A, B+C, D) is valid, safe,
  and unaffected. Build this in parallel while Verandi is being designed.
- **The epistemic institution framing** from the Phase 3 plan holds.
- **AG Operations** is unchanged.
- **20D contract** (5 approved CNS write lanes) is stable.
- **The cockpit / Graphify workspace UI** is unchanged.

---

## What Is Pending

| Work | Status | Notes |
|---|---|---|
| Verandi design | In progress (parallel agent, Freedom workspace) | Hold until ready; four-way synthesis with Adam, Freedom, Graphify, CNS |
| Phase 3 Chunk B+C (Invariant Monitoring) | Ready to build | No gate, safest Cluster 1 entry point |
| Phase 3 Chunk D (Temporal Entity Memory) | Ready to build | Time-sensitive — must ship before M365 ingestion begins |
| Phase 3 Chunk A (Hebbian Weighting) | Gated | Requires ADR-010 first |
| Graphify–Freedom tight coupling design | Pending | After Verandi is defined |
| 20E spec archival | Pending | Mark superseded; do not implement |
| ADR for GAIL OS elimination | Not yet written | Should be authored before any code cleanup |
| Custom M365 integration | Future | Replaces GAIL OS M365 work; lighter, more nimble; goes inside Verandi |

---

## Principle to Carry Forward

> "Functions are not systems."

Before naming or creating a new layer, ask: does this have its own independent
vantage point, authority, and lifecycle? Or is it a capability a real system
should have? If the latter — it is a function. Put it inside the right system.

This principle ended GAIL OS. Apply it before creating any new named layer.

---

## Briefing for the Next Agent

Load in this order:
1. `START_HERE.md`
2. This file (`docs/2026-07-08 - Architectural Convergence Handover.md`)
3. `docs/2026-07-07 - Phase 3 Epistemic Infrastructure Plan.md` for CNS substrate work

Do not:
- Reference GAIL OS as an active system
- Implement 20E
- Create new named layers without validating against "functions are not systems"
- Make Graphify-Freedom coupling decisions before Verandi's shape is known
- Treat the cockpit or CNS Phase 3 work as blocked — both can progress now
