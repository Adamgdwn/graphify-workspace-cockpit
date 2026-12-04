<p align="center">
  <img src="launcher/icon.png" alt="Graphify Workspace Cockpit logo" width="112" />
</p>

<h1 align="center">Graphify Workspace Cockpit</h1>

<p align="center">
  <b>See your whole codebase the way you actually think about it — then decide what to do next, with the evidence right in front of you.</b>
</p>

<p align="center">
  <a href="https://github.com/safishamsi/graphify"><img src="https://img.shields.io/badge/built%20on-Graphify-6f42c1" alt="Built on Graphify"></a>
  <img src="https://img.shields.io/badge/local--first-yes-2ea44f" alt="Local-first">
  <img src="https://img.shields.io/badge/actions-approval--gated-1f6feb" alt="Approval-gated actions">
  <img src="https://img.shields.io/badge/stack-FastAPI%20%2B%20React-8957e5" alt="FastAPI + React">
  <img src="https://img.shields.io/badge/license-MIT-2ea44f" alt="License: MIT">
</p>

A local-first decision cockpit for developers and builders who use [Graphify](https://github.com/safishamsi/graphify) to map their workspace. Point it at one folder, get every repo underneath it as a single, queryable map — then ask questions across all of them, record the calls you make, and let nothing run until you approve it.

> Show me what I have, explain what it means, recommend what to do next — and wait for permission before acting.

---

## The idea (in 30 seconds)

AI coding agents are powerful — but they pay tokens to *re-read your code* every time they answer a question. And across a dozen repos, you lose the big picture entirely.

**Graphify** solves the first half: it turns a codebase into a semantic graph you can *query* instead of *read*. Ask "where does auth live?" and you get back the handful of nodes that matter — not forty files.

**This cockpit** solves the second half. It takes that graph and turns it into a place to actually make decisions:

- 🗺️ **One map across every repo.** Point Graphify at a parent folder and see all your projects — and the connections *between* them — at once.
- 💬 **Ask in plain language.** Questions answered straight from the graph, with the evidence nodes you can click into.
- 🧭 **Decisions that stick.** Mark any area *invest / ship / monitor / archive* — future you, and any AI agent you hand this to, sees the call you already made.
- 🔒 **Nothing runs without you.** Recommendations are proposals; every action waits behind a dry-run preview and an explicit approval.

Local-first and read-only by default — your graph, your decisions, and your secrets stay on your machine.

---

## Built on Graphify

This project is powered by **[Graphify](https://github.com/safishamsi/graphify)** — an open-source tool by [safishamsi](https://github.com/safishamsi) that extracts semantic knowledge graphs from codebases and workspaces.

Graphify does the heavy lifting:
- Indexes your workspace into a traversable `graph.json`
- Exposes `graphify query`, `graphify path`, and `graphify explain` commands
- Finds relationships, communities, and patterns across any codebase or project folder

The cockpit is a UI layer on top of that graph. All credit for the core extraction and query engine belongs to the Graphify project.

---

## What This Cockpit Does

| Surface | What it does |
|---------|--------------|
| **Command** | First-screen readiness and attention view for runtime state, pending recommendations, accepted-but-not-queued work, dry-run-ready actions, untriaged overlaps, and graph freshness |
| **Ask** | Find a name, what it calls and what calls it, or how two names connect, answered by the same lookup tools your agents use (`search`, `trace`) over the lookup index |
| **Map** | Interactive project-level relationship map — inspect nodes, trace paths, review overlap, and click semantic links for decision options |
| **Decisions** | Durable ledger of human decisions about workspace areas: invest, client-ready, monitor, archive, or paused |
| **Recommendations** | Model-backed cards with evidence, confidence, risk, action plans, read-only decision packets, and accept/reject/defer controls |
| **Work Queue** | Approval-gated action queue with dry-run previews, rollback notes, and execution reports |
| **Settings** | Graph upload, Ollama status, source + cluster toggles, AI assistant configuration, and graph rebuild |
| **AI Assistant** | Floating draggable/resizable chat panel — available in every tab. Streams responses from Ollama using your active cluster context. Collapse to a button when not needed. |
| **Agent lookup** | Read-only `search`, `trace`, `impact` and `findings` across your repositories' graphs for coding agents, over an MCP server, `POST /api/graph/query` or a command line. Answers are compact, freshness-stamped and budgeted. Setup is in [docs/2026-06-16 - integration-guide.md](docs/2026-06-16 - integration-guide.md#agent-lookup-mcp-http-and-command-line). |

---

## Safety Model

- Read-only by default. No destructive actions without explicit human approval.
- Recommendations are proposals — they do not trigger actions.
- Decision packets combine evidence, judgement, recommendations, and approval state for review only; actions still flow through the Work Queue dry-run gate.
- No autonomous commits, pushes, deletes, or unapproved external side effects.
- Supabase and cloud connectors are opt-in and disabled unless configured.
- Automatic graph escalation is opt-in. When configured, the local Ollama router can choose an elevated Graphify extraction backend for broad or hard workspace selections.
- User-supplied graphs stay local. Secrets and environment files are never indexed, printed, or committed.

> **Security note:** Leave `API_KEY` unset only for localhost use. Set `API_KEY` before exposing the backend to any non-local network, and prefer HTTPS for hosted deployments.

---

## Prerequisites

- Python 3.11.5+ (backend; required by the pinned Graphify)
- Node.js 18+ and npm (frontend)
- [Graphify](https://github.com/safishamsi/graphify): pinned in `backend/requirements.txt` as `graphifyy[mcp,sql]==0.9.124` (required for workspace graph rebuild and for the per-repository graphs the lookup index is built from). Use the same version and extras on every machine; other versions produce different node IDs and graph content.
- [Ollama](https://ollama.com) (optional — cockpit works without it, recommendations fall back to graph-only)

---

## Quick Start (one command)

The fastest way to run the cockpit. The launcher sets up the backend and frontend
on first run, starts both, and opens your browser at `http://localhost:5173`.
Assumes Python 3.10+ and Node 18+ are installed (see Prerequisites); the Docker
path below needs neither.

**Linux / macOS**

```bash
git clone <repo-url>
cd graphify-workspace-cockpit
./launcher/launch-cockpit.sh
```

For a click-to-launch icon in your application menu (Linux), run this once:

```bash
bash launcher/install-desktop-entry.sh
```

Then start the cockpit any time from your app menu — no terminal needed.

**Windows**

```bat
git clone <repo-url>
cd graphify-workspace-cockpit
launcher\launch-cockpit.bat
```

The Windows launcher creates `backend\.venv`, installs backend and frontend
dependencies when needed, loads optional `backend\.env` and `frontend\.env`
files, starts both services, and opens the browser.

After pulling updates or changing cockpit code, use:

```bat
launcher\restart-cockpit.bat
```

That refreshes the backend and frontend dev servers on ports 8000 and 5173 so
the browser sees the latest local code.

**Any OS (Docker)**

```bash
docker-compose up --build
```

Docker is the verified cross-platform option — see
[docs/2026-06-24 - deployment-guide.md](docs/2026-06-24 - deployment-guide.md) for Windows Docker Desktop
and Linux server instructions.

> **Coming later:** a true double-click desktop app with native installers for
> Windows and Linux — no terminal, no prerequisites — is planned once real-world
> usability on other machines is confirmed. For now, the launchers above and the
> Docker path are the supported ways to run it.

Prefer to set up each piece by hand? See **Setup: Local Dev Mode** below.

---

## Setup: Local Dev Mode

This is the manual path — set up each piece yourself. Use it if you want full
control or the one-command launcher above doesn't fit your environment. No Docker
required.

**1. Clone and install**

```bash
git clone <repo-url>
cd graphify-workspace-cockpit
```

**2. Set up the backend**

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

**3. Point it at your graph** (optional — first launch starts with no graph)

```bash
cp .env.example .env               # still in the backend/ directory
# Leave GRAPH_PATH blank for a fresh instance, or set it to an existing graph.json:
# GRAPH_PATH=/path/to/your/workspace/graph.json
```

To generate a graph from your own workspace:
```bash
pip install "graphifyy[mcp,sql]==0.9.124"
graphify update /path/to/your/workspace
```

The backend reports Graphify runtime status in `/health` and Settings. If the
CLI is missing, the cockpit still opens, but graph rebuild returns
`GRAPHIFY_MISSING` until Graphify is installed on `PATH`. Ask needs the lookup
index instead; until it is built, Ask returns `LOOKUP_INDEX_MISSING` with the
command that builds it.

**4. Set up the frontend**

```bash
cd ../frontend
npm install
```

**5. Launch both**

Windows:

```powershell
cd ..
powershell -NoProfile -ExecutionPolicy Bypass -File launcher\launch-cockpit.ps1
```

Linux / macOS:

```bash
cd ..
bash scripts/start.sh
```

The app opens at `http://localhost:5173` or `http://127.0.0.1:5173`.
Backend runs at `http://localhost:8000` or `http://127.0.0.1:8000`.

---

## Setup: Docker (Hosted Mode)

Use this when you want to run the cockpit on a server or access it from multiple devices.

**1. Clone**

```bash
git clone <repo-url>
cd graphify-workspace-cockpit
```

**2. Configure**

```bash
cp .env.example .env
# Optionally edit .env — leave GRAPH_PATH blank for a fresh instance
```

**3. Start**

```bash
docker-compose up --build
```

- Frontend: `http://localhost:5173`
- Backend API: `http://localhost:8000`

State (decisions, recommendations, actions) is persisted in `workspace/state/` on the host via a Docker volume mount.

The backend image installs `graphifyy` from `backend/requirements.txt`, so graph
rebuild is available in Docker as long as any configured scan paths
exist inside the container.

**Key env vars for hosted mode:**

| Variable | Default | Notes |
|----------|---------|-------|
| `GRAPH_PATH` | unset | Optional path to your graph.json inside the container. Leave blank until you generate or upload a workspace graph. |
| `STATE_DIR` | `workspace/state` | Persistent state directory |
| `CORS_ORIGINS` | `http://localhost:5173` | Comma-separated list of allowed frontend origins; include the exact `localhost` or `127.0.0.1` URL you use |
| `OLLAMA_URL` | `http://host.docker.internal:11434` | Ollama server URL — `host.docker.internal` reaches the host machine |
| `RECOMMEND_MODEL_DEFAULT` | `local-balanced:latest` | Local Ollama model for chat, recommendations, and overlap triage |
| `SEMANTIC_MODEL_DEFAULT` | `nomic-embed-text:latest` | Local Ollama embedding model for semantic overlap analysis |
| `OLLAMA_KEEP_ALIVE` | `30m` | How long Ollama keeps the local model resident between requests (sent per-request). Keeps the model warm so CPU-only machines avoid a cold reload each interaction. Duration (`30m`), seconds, `0` to unload immediately, or `-1` to stay loaded. |
| `GRAPH_ESCALATION_ENABLED` | `false` | Enables automatic local-vs-elevated routing during graph generation |
| `GRAPH_ESCALATION_BACKEND` | unset | Graphify `extract` backend used when the local router elevates (`gemini`, `claude`, `openai`, `deepseek`, `ollama`, etc.) |
| `GRAPH_ESCALATION_MODEL` | unset | Optional model override for the elevated backend |
| `GRAPH_ESCALATION_FILE_THRESHOLD` | `1500` | Heuristic fallback threshold when the local routing model is unavailable |
| `VITE_API_URL` | `http://localhost:8000` | Backend URL the browser sends requests to (build-time). Use `/api` for Caddy-hosted same-origin deployments; use an absolute backend URL when the frontend and API are served separately. |
| `API_KEY` | unset | Required before exposing the backend beyond trusted localhost use |

To use your own graph with Docker, either:
- Set `GRAPH_PATH` to a path inside the container and mount the file
- Or use the graph upload API

> **Security note:** When you run this on a non-local host, set `API_KEY` and use HTTPS before exposing the backend to a network. In the browser, open Settings → API to save, test, or clear the key locally; the UI sends it as `X-API-Key` on backend requests.

---

## Sample Graph

A synthetic sample graph (`workspace/demo/graph.json`) ships with the repo for tests and manual demo work. It is not activated by default; a fresh instance starts with no workspace graph until you generate one from Scope or upload one in Settings. No private workspace data is included.

For the current demo-readiness gate, run:

```bash
source "$HOME/.nvm/nvm.sh" && node scripts/demo-path-smoke.mjs
```

Then follow `docs/2026-06-24 - demo-path-checklist.md` for the manual click path.

---

## Document evidence maps

Review the user workflow, repository structure and fictional test case in the
[document search and evidence map functionality review](docs/document-search-and-evidence-map.md).

Open Documents or use `/#documents` on the cockpit. Search a document
name, choose **View in 3D map**, then select a point or use the keyboard
picker. The inspector shows the evidence for each connection. A document
with a configured location has an **Open document in OneDrive** link.
That opens the file in the user's browser under their existing Microsoft
account. For personal OneDrive for Business libraries, Word documents
(`.docx`) open directly in Word for the web. Other files use the My files viewer.
SharePoint team libraries use their library view. A missing listing, a moved file, or a sign-in requirement
can affect access. Re-run `python -m backend.lookup documents scan --verify`
on the approved metadata roots to pick up new names.

The optional `document-evidence.json` file lives beside the business
document listing in private machine state. Use the local root label as the
library key and the synced document library's HTTPS address as its value.
The first node identifies the primary document in each trail. Other trails
can reference that document to offer navigation to its map. For example:

```json
{
  "libraries": {"org": "https://example.sharepoint.com/sites/team/Documents/"},
  "trails": [{
    "title": "Service update", "checked": "2026-12-04",
    "nodes": [
      {"id": "plan", "title": "Service plan", "kind": "Document",
       "detail": "Section 2 identifies the release record.", "document": "org:Plans/Service plan.md"},
      {"id": "release", "title": "Release record", "kind": "Repository document",
       "detail": "Versioned execution record.", "url": "https://example.org/releases/1"}
    ],
    "edges": [{"source": "plan", "target": "release", "label": "References the release",
               "evidence": "Section 2 links to the release record.", "status": "recorded"}]
  }]
}
```

Connection statuses are `recorded`, `overlap`, `proposed` and `older`.
Use a dated observation for a working-copy comparison and a versioned
source for a release. Relationships are curated in this branch.
Document handles use the root label and relative path from plain search.
Matching labels and paths resolve across machines, including a mounted
business library. After a rename, refresh the listing and update its
catalog reference. Opening a document uses an existing-access library
address and creates no sharing permission. The catalog and map load only
when requested. Plain search requires neither the catalog nor a model.

## Configuration Reference

**Backend** (see `.env.example` for Docker/project defaults, or
`backend/.env.example` for native local runs):

```
GRAPH_PATH      Optional path to graph.json (default: unset; no active graph yet)
STATE_DIR       Persistent state directory (default: workspace/state)
CORS_ORIGINS    Comma-separated allowed origins (default: http://localhost:5173)
OLLAMA_URL      Ollama base URL (default: http://localhost:11434)
OLLAMA_KEEP_ALIVE  Keep the local model warm between requests (default: 30m)
GRAPH_ESCALATION_ENABLED  Enable automatic graph escalation (default: false)
GRAPH_ESCALATION_BACKEND  Elevated Graphify extract backend when enabled
API_KEY         Optional API key for non-local deployments
```

### Tuning local AI for your machine

The defaults above are calibrated for a mid-range laptop running **CPU-only**
Ollama inference (roughly a 4-core machine with 16 GB RAM and integrated
graphics). Your hardware and the model you actually have pulled will differ, so
treat these as a starting point and adjust:

- **Check what you're running first.** `ollama list` shows your installed models
  and their sizes; `ollama ps` shows what is currently loaded and how much
  memory it holds. Match `RECOMMEND_MODEL_DEFAULT` to a model you have pulled and
  that comfortably fits in RAM (or VRAM, if you have a usable GPU).
- **More capable machine?** If you have a strong GPU or plenty of memory, point
  `RECOMMEND_MODEL_DEFAULT` at a larger/higher-quality model for better answers,
  since inference will still feel fast.
- **Lighter machine, or want snappier responses?** Use a smaller model and keep
  `OLLAMA_KEEP_ALIVE` high (e.g. `30m` or `-1`) so you avoid a cold reload on
  every interaction. If memory is tight when idle, lower it (e.g. `5m`) so the
  model is released sooner.
- **Using automatic graph escalation?** On a slow CPU, raise
  `GRAPH_ESCALATION_DECIDER_TIMEOUT` so the local routing model has time to
  respond before the cockpit falls back to its file/root heuristic.

You can change any of these per machine in `backend/.env` (native runs) or `.env`
(Docker) — no code changes needed. The Settings tab also exposes a model picker
for the active chat/recommendation model.

**Frontend** (see `frontend/.env.example`):

```
VITE_API_URL    Backend API URL (default: http://localhost:8000)
```

For the optional Caddy HTTPS profile, build the frontend with
`VITE_API_URL=/api`. Caddy routes `/api/*` to the backend after stripping the
`/api` prefix, while `/` continues to serve the frontend.

When `API_KEY` is set, the frontend can store the key in browser localStorage
from Settings → API. Leave `API_KEY` unset only for fully trusted local
development.

---

## Stack

| Layer | Technology |
|-------|------------|
| Backend | Python FastAPI |
| Frontend | React + Vite (TypeScript) |
| Graph view | Cytoscape.js |
| Local model | Ollama HTTP API (optional) |
| Graph input | Graphify `graph.json` |
| Container | Docker + nginx |

---

## CNS Query API (Graphify Phase 2)

The cockpit ships a standalone HTTP query service — **CNS API** — that GAIL OS and Freedom call at decision time to get relationship intelligence without running the Graphify CLI locally.

**Start the CNS API service:**
```bash
# Local (requires CNS_STORE_PATH to be set)
CNS_STORE_PATH=/path/to/cns.db uvicorn cns_api.main:app --port 8001

# Docker
docker build -f Dockerfile.cns-api -t graphify-cns-api .
docker run -e CNS_STORE_PATH=/data/cns.db -v /your/store:/data -p 8001:8001 graphify-cns-api

# Docker Compose
docker compose up cns-api
```

**Seed the store from an existing graph:**
```python
from cns_store.importer import import_graph
import_graph("graphify-out/merged-graph.json", "/path/to/cns.db")
```

**Key endpoints:**
| Endpoint | Purpose |
|---|---|
| `GET /health` | Liveness + store connectivity |
| `GET /api/cns/connector/{id}/validate?domain=X` | GAIL OS: connector scope check |
| `GET /api/cns/entity/{id}/neighborhood` | GAIL OS: blast radius assessment |
| `GET /api/cns/connector/{id}/authority-chain` | GAIL OS: authority traceability |
| `GET /api/cns/entity/{id}/context` | Freedom: entity enrichment |
| `GET /api/cns/entity/{id}/mission-history` | Freedom: prior mission context |
| `GET /api/cns/entity/{id}/domain` | Freedom: domain + governance mapping |
| `POST /api/cns/admin/ingest` | Trigger on-demand extraction |

Speed SLAs verified: all 6 query patterns p95 < 0.3ms on 12,687-node workspace graph.

For current CNS boundary and speed planning, start with
[`docs/2026-06-29 - Graphify Quantum Speed Execution Plan.md`](docs/2026-06-29%20-%20Graphify%20Quantum%20Speed%20Execution%20Plan.md)
and
[`docs/specs/2026-06-29 - Graphify Function Boundary And Speed Doctrine.md`](docs/specs/2026-06-29%20-%20Graphify%20Function%20Boundary%20And%20Speed%20Doctrine.md).

See [`docs/specs/2026-06-27 - phase2-cns-connectome-design.md`](docs/specs/2026-06-27%20-%20phase2-cns-connectome-design.md) for the full spec.

---

## Documentation

- [docs/2026-06-24 - architecture.md](docs/2026-06-24 - architecture.md) — component map, data flow, state layout
- [docs/2026-06-29 - Graphify Quantum Speed Execution Plan.md](docs/2026-06-29%20-%20Graphify%20Quantum%20Speed%20Execution%20Plan.md) — active CNS/API/store/speed plan
- [docs/specs/2026-06-29 - Graphify Function Boundary And Speed Doctrine.md](docs/specs/2026-06-29%20-%20Graphify%20Function%20Boundary%20And%20Speed%20Doctrine.md) — current Graphify CNS function boundary and hot-path speed doctrine
- [Agent lookup engine plan](docs/2026-12-01-agent-lookup-engine-plan.md) — active plan and benchmark results
- [Relationship-map plan](docs/relationship-map-plan.md) — paused, retained for map history
- [docs/workspace-scope-and-signal-plan.md](docs/workspace-scope-and-signal-plan.md) — completed workspace scope and signal history
- [docs/stabilization-plan.md](docs/stabilization-plan.md) — completed hosted-beta stabilization evidence
- [docs/current-build-pathway.md](docs/current-build-pathway.md) — archived 0-to-1 build history and old validation evidence
- [docs/2026-06-24 - manual.md](docs/2026-06-24 - manual.md) — operator and developer manual
- [docs/2026-06-26 - runbook.md](docs/2026-06-26 - runbook.md) — operational startup, failure, and recovery notes
- [docs/2026-06-24 - demo-path-checklist.md](docs/2026-06-24 - demo-path-checklist.md) — demo-readiness smoke and manual walkthrough
- [docs/2026-06-15 - roadmap.md](docs/2026-06-15 - roadmap.md) — what's next
- [docs/CHANGELOG.md](docs/CHANGELOG.md) — chunk-by-chunk change history
- [docs/2026-06-24 - agent-inventory.md](docs/2026-06-24 - agent-inventory.md) — agent definitions and autonomy levels
- [docs/2026-06-24 - tool-permission-matrix.md](docs/2026-06-24 - tool-permission-matrix.md) — what the cockpit can and cannot do
- [docs/harness/README.md](docs/harness/README.md) — AI harness decisions, including the agent lookup tools
- [docs/risks/risk-register.md](docs/risks/risk-register.md) — known risks and controls
- [docs/2026-06-26 - vision.md](docs/2026-06-26 - vision.md) — strategic direction and multi-device architecture

---

## Help it reach the next builder

If the cockpit saves you time or tokens, a ⭐ on the repo genuinely helps other Graphify users find it. Issues, ideas, and pull requests are welcome — this is built in the open, in the same spirit Graphify was shared in the first place.

---

## Credits

Core graph engine: **[Graphify](https://github.com/safishamsi/graphify)** by [safishamsi](https://github.com/safishamsi) — `pip install graphifyy`

Cockpit UI, recommendation layer, decision ledger, and work queue: Adam Goodwin / Guided AI Labs
