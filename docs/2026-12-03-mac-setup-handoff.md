# Mac setup and Windows collaboration handoff

Last updated: 2026-12-03T14:42:02-06:00
Owner: repository owner
Status: Mac setup merged; 13b integrated on the shared main line; Mac 13c stopped after document verification reported one changed entry. Copy verification has not run.

The Mac checkout runs the cockpit and its local lookup engine on Python 3.15.2.
Continue development from the active lookup-engine plan. This setup covers this
repository only; the Windows workspace inventory and runtime state remain on
Windows.

## Return point

- Current scan base: shared main at `cf25bb3`, including the integrated
  Documents panel. The code was unchanged for this verification attempt.
- Local task branch: `codex/13c-scans`, created from that shared base. Only
  this handoff changes; private roots, raw output and indexes stay in local
  disposable storage. Windows owns review and integration.
- The earlier Documents task branch and its published history are preserved
  separately, as requested by the Windows primary coder. No amendment,
  force-push or merge of that branch was performed.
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
The first owner-approved real document verification attempt on this Mac is
recorded below. It used disposable state and did not replace the live listing
or inventory. Document-text reading and Microsoft sync remain outside scope.
No findings baseline was recorded.

## Historical setup validation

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

The earlier governance filename gap was fixed in `7cf0ddd`. At the current
scan base, `bash scripts/governance-preflight.sh` passed with 0 errors and
0 warnings. No governance controls were changed by this scan task.

## Mac 13c verification attempt

Attempted 2026-12-03 after the owner approved the exact two-root Mac proposal
and explicitly requested that approval be recorded in the private coordination
record. The approval was recorded before scanning. The approved root labels
are `profile` (full) and `onedrive-org` (metadata); their private paths and
exclusions remain outside this public repository.

Status: Blocked at the agreed verification stop condition. This is not a
successful 13c verification or a finding that the scan caused the change.

The runtime configuration was written only in disposable OS temporary state,
with the approved roots unchanged. It explicitly set `agent_logs: []` because
omitting that field defaults to reading agent session logs. No session logs
were read and no active roots configuration, live listing or live copy
inventory was updated. The private paths, SQLite listing and raw CLI captures
were retained locally, outside Git and outside cloud storage.

Commands were intended in this order:

```bash
python -m backend.lookup documents scan --verify
python -m backend.lookup copies scan --verify
```

Each command had a ten-minute timeout. The document command finished in
2.749 seconds wall time with exit code 1; its metadata listing phase reported
0.06 seconds. It produced these aggregates:

| Measure | Result |
|---|---:|
| Documents listed | 4,543 |
| Folders walked | 853 |
| Unreadable paths | 0 |
| Git folders skipped | 0 |
| Listed cloud-only documents, never opened | 3,329 |
| Secret-like names skipped | 11 |
| Hidden or lock files skipped | 22 |
| Entries in the final verification snapshot | 5,729 |
| Cloud-only entries before / after verification | 3,607 / 3,606 |
| Changed snapshot entries | **1** |

The CLI verification line was:

```text
onedrive-org: 5729 entries, cloud-only files 3607 before and 3606 after; 1 changed
```

The agreed 13c rule requires stopping when `--verify` reports any change.
Consequently the copy command was **not started**: projects, copy groups,
verdicts, its session-log summary and its verification results are unavailable.
The timeout was not reached and stderr was empty. The output does not identify
which entry changed or why. A lower cloud-only count does not by itself prove
that this scanner opened or downloaded a file; no such cause is asserted.
No automatic retry or further real scan was performed.

`--verify` snapshots the metadata root; it does not claim before/after
verification of the full home root. This attempt stopped before that root's
copy scan. The disposable listing must not be treated as a verified baseline
or promoted into live state.

### Checks on the scan base

Governance preflight passed with 0 errors and 0 warnings. The backend suite
passed with 431 tests, 2 skipped and the existing SlowAPI deprecation warning
in 13.23 seconds, using separate disposable test state. Frontend typecheck
and production build passed. `git diff --check` passed. No separate linter
is configured. This task changes only the technical handoff, so no code-graph
refresh was required. These passing checks do not override the failed real
metadata verification.

## Next action

Windows: review this aggregate-only checkpoint and report the failed
verification gate to the owner. Decide with the owner how to investigate the
metadata change and whether to authorize another verification attempt. Mac
will not silently rerun or proceed to copy verification after this stop.
Shared plan, startup and changelog edits remain with Windows. Preserve each
machine's existing live inventory and keep real paths and raw results out of
public documentation.
