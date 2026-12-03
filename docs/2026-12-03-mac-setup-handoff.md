# Mac setup and Windows collaboration handoff

Last updated: 2026-12-03T09:36:56-06:00
Owner: repository owner
Status: Mac setup task complete; Chunk 12 integration complete for document-name search and Linux and Mac installation.

The Mac checkout runs the cockpit and its local lookup engine on Python 3.15.2.
Continue development from the active lookup-engine plan. This setup covers this
repository only; the Windows workspace inventory and runtime state remain on
Windows.

## Return point

- Shared base: `origin/main` at `44b2f46`, including Chunk 12 at `0111fd4`.
- Local task branch: `codex/mac-setup-2026-12-03`.
- These reconciled notes are prepared for publication on the setup task branch,
  as requested in the shared coordination record. Windows reviews and merges
  task branches after CI passes.
- The earlier local status edits are retained in a named Git stash; the shared
  plan now supplies the current completion status.
- The clone uses HTTPS because SSH host verification failed. No SSH keys or
  host-trust settings were changed.
- `pull.ff=only` is set in this checkout's local Git configuration.

## Working with Windows

Before choosing files, fetch the remote, inspect `git status --short --branch`,
and read the current checkpoint and the relevant handoff. GitHub contains pushed
history; it does not show uncommitted or unpushed Windows work. Confirm ownership
of overlapping files with the active session before editing them.

Use a short task branch for each change, with `main` as the shared integration
history. Keep one editor responsible for overlapping files. Do not create a
permanent operating-system fork, overwrite another working tree, force-push, or
reset unpublished work. Commit, push, merge and deploy only when authorized.
Before integration, fetch again and review changes against the new shared base.

Keep active checkouts outside OneDrive. Each machine owns its virtual environment,
dependencies, `graphify-out/`, `workspace/state/`, SQLite indexes, scan roots and
connector credentials. Rebuild derived data locally rather than copying it
through Git. Match the pinned Graphify version and extras on every machine.

Business records follow the owner's private filing rules and stay out of this
public repository. Technical implementation notes stay in this repository.

## Installed environment

- Default `python` and `python3`: Python 3.15.2, installed through the existing
  uv-managed installation. The older Python 3.13 installation was retained.
- Backend: `backend/.venv`, recreated on Python 3.15.2 with
  `backend/requirements.txt`; Graphify 0.9.124 with `mcp,sql` extras and MCP 2.3.0.
- uv: 0.13.12, upgraded through Homebrew to obtain the current Python catalog.
- Frontend: Node 24.21.0, npm 11.19.0; installed with `npm ci` using the committed
  lockfile. No dependency manifests or lockfiles changed.
- Local storage uses files. Both servers bind to loopback. Ollama is unavailable;
  local graph lookup works without it. Cloud connectors remain unconfigured.

Python 3.15.2 was verified against the
[official macOS releases page](https://www.python.org/downloads/macos/).
This Mac test does not change CI's Python 3.12 configuration or the Windows
environment.

## Start and refresh

From the repository root, with the installed Node runtime on `PATH`:

```bash
PATH="$PWD/backend/.venv/bin:$PATH" bash scripts/start.sh
```

Keep that terminal running and open `http://localhost:5173` manually on macOS.
The separate background launcher's browser-opening helper does not use macOS
`open`.

The local settings point to this repository's `graphify-out/graph.json`; the
lookup index contains only `graphify-workspace-cockpit`. To refresh its code graph
and index without a model call:

```bash
GRAPHIFY_BACKEND=none backend/.venv/bin/graphify update . --no-cluster
backend/.venv/bin/python -m backend.lookup index refresh graphify-workspace-cockpit
```

The setup used an initial clustered code rebuild to record Graphify version and
commit freshness. Chunk 12 subsequently completed document-name search and the
Linux installation; Windows recorded its real metadata scan in the shared plan.
This Mac has not scanned real business roots. Broader scans here still need an
explicit choice of roots. Document-text reading and Microsoft sync are outside
the completed scope. No findings baseline was recorded.

## Validation

- Python 3.15.2: 428 tests passed, 2 skipped after reconciliation. One SlowAPI warning uses an asyncio
  function deprecated for removal in Python 3.16.
- `uv pip check` passed; Python compilation passed for `backend`, `cns_api` and
  `cns_store`.
- Frontend type check and production build passed. No separate lint command is
  configured in the repository.
- Backend health reported the graph configured and loaded with no graph error.
- Safari Ask queried `run_query`, returned four results including
  `backend/services/lookup_tools.py:119`, and reported the index current.
- As of `0111fd4`, `tests/conftest.py` isolates test Git commands from personal
  global configuration. No command-line Git override is needed.

Run tests with disposable state:

```bash
test_dir="$(mktemp -d)"
STATE_DIR="$test_dir/state" \
CNS_STORE_PATH="$test_dir/cns.sqlite3" CNS_API_KEY= API_KEY= \
STORAGE_BACKEND=file backend/.venv/bin/python -m pytest -q
```

Governance preflight still fails with seven missing undated document aliases and
two warnings; the corresponding dated documents exist. `START_HERE.md` already
records this mismatch. Setup did not rename documents or change governance
controls. Resolve or explicitly accept that gap before material implementation.

## Next action

Publish the setup task branch for Windows review, then take the frontend-only
document-search panel on its own task branch. Shared plan, startup and changelog
edits remain with Windows after this requested setup-link correction. Each
machine keeps its own inventory and document listing.
