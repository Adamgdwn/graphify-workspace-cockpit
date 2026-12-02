# Harness Governance

Document type: harness governance
Status: active
Profile: single-agent
Topology: single-llm
Generated: 2026-12-01T15:05:00-06:00 (from the New Build Governance Agent
template `templates/project/docs/harness/README.harness.template.md`, source
revision 9866848)

An agent is a model plus its harness: the loop, tools, context, memory,
permissions, and checks around the model. This file records this project's
harness decisions. `docs/build-playbook.md` holds the working instructions for
building and verifying it.

## Harness Intent

The builder described this harness as:

> Graph lookups that AI coding agents choose because they are cheaper and more
> reliable than reading and searching files. Agents are the primary user. The
> cockpit UI is a client of the same lookup service.
> (Goal of `docs/2026-12-01-agent-lookup-engine-plan.md`, owner-approved
> 2026-12-01.)

This project has two kinds of AI participant:

1. **The lookup engine** (`backend/services/lookup_query.py`, served by
   `backend/lookup.py` and `POST /api/graph/query`). It has no model in it: it
   answers from a derived SQLite index. Its callers are coding agents such as
   Claude Code and Codex, running in their own harness on the owner's machine.
   This project provides their tools; it does not run their loop.
2. **The cockpit's own model features** (Ask, recommendations, steady work,
   chat, graph build routing; see `docs/2026-06-24 - agent-inventory.md`). Each makes
   single calls to a local Ollama model and does not coordinate with the
   others.

## Profile: Single LLM

One language model handles the complete task. Governance requirements: one
model entry in `docs/2026-06-24 - model-registry.md`, all prompts in
`docs/2026-06-14 - prompt-register.md`, tool permissions in `docs/2026-06-24 - tool-permission-matrix.md`,
and a human review gate before any external action the model can trigger.

Local note: the profile describes the cockpit's own features. The lookup engine
adds no model, so it adds no model or prompt entries; it adds tools, recorded
in `docs/2026-06-24 - tool-permission-matrix.md`. Revisit the profile if the cockpit
features start coordinating or a second model is added.

## Harness Decisions

| Decision | Choice | Why |
| --- | --- | --- |
| Build or adopt the harness (agent SDK, hosted agent runtime, or workflow tool) | Adopt. Coding agents run in their own harness (Claude Code, Codex); this project serves them tools over MCP, HTTP and a command line. The MCP server uses the `mcp` Python SDK, pinned to 2.3.0 in `backend/requirements.txt`. | The agents' harnesses already handle the loop, context and permissions. Building another would duplicate them. |
| Models and their effort settings (detail in `docs/2026-06-24 - model-registry.md`) | Lookup engine: none. Cockpit features: local Ollama, as already registered. | The plan's non-goals rule out a model in the query path. |
| Tools and their permissions (detail in `docs/2026-06-24 - tool-permission-matrix.md`) | Four read-only tools: `search`, `trace`, `impact`, `findings`. Index writes happen only through the local `index` command. | Least privilege: answering a question never needs a write. |
| Where state lives between sessions (files, database, memory store) | The lookup index (`<state>/lookup-index.sqlite3`), derived from each repository's `graphify-out/graph.json` and safe to delete. It refuses synced folders. | Derived data can be rebuilt. Nothing in it is the only copy of anything. |
| Human gates before external actions | None needed: the tools take no external actions and cannot write. The cockpit's action executor keeps its existing dry-run and approval gate. | No tool changes anything outside the process. |
| Evaluation set location and pass rule | Chunk 8 of the active plan: about 25 real questions, run three times each, with the pass threshold written down before running. | The plan makes the default an evidence decision. |
| Where traces are logged and who reads them | The calling agent's harness keeps the transcripts (Claude Code and Codex session logs). Chunk 8 records the measured runs in the plan. | The lookup engine has no loop of its own to trace. |
| Caps on tokens, cost, retries, depth, and wall time | Answer budget: 1,000 estimated tokens by default, 200 to 8,000 allowed. Search returns up to 100 results; trace depth up to 3, impact depth up to 4, paths up to 6 links; at most 5,000 nodes visited per walk. Text inputs up to 500 characters; at most 50 files or relations per request. Out-of-range requests are rejected with a message, not clamped. The HTTP route shares the app rate limit (60 per minute). | Bounded answers keep the callers' context small and the service cheap. |
| System One models used to route, screen, verify, or select context, if any | None. | Lookups are deterministic. |

## Engineering Constraints

A coding agent starting work in this project should:

1. Read this file and `docs/build-playbook.md` to understand the intended AI
   topology and how to build it.
2. Confirm that `agent_controls.harness_profile` in `project-control.yaml`
   matches the intent above. Update it if the builder has since revised scope.
3. Apply `docs/standards/engineering-governance-by-use-case.md`, including its
   Harness Engineering Controls, to any AI-participant design decision.
4. Record new AI participants in `docs/2026-06-24 - agent-inventory.md` before integrating
   them.
5. Record model choices in `docs/2026-06-24 - model-registry.md` before calling them.
6. Record prompt templates in `docs/2026-06-14 - prompt-register.md`.
7. Record tool or API permissions in `docs/2026-06-24 - tool-permission-matrix.md`.

## Open Governance Questions

Answered 2026-12-01 at the start of Chunk 7.

- **What does a successful harness outcome look like, and which eval tasks
  show it?** Agents answer code questions with fewer tokens and tool calls
  than native file search, and with the same or better correctness,
  including cross-repository questions. Chunk 8 measures this with about 25
  real questions: one third cross-repository, one third single-repository
  structural, and one third exact-string controls where plain search should
  win.
- **What is the failure mode that governance must prevent?** A confident
  answer from stale or missing data, so the agent stops looking. The
  controls: every answer carries a freshness line; "not indexed" is kept
  separate from "nothing found"; matches by name alone are labelled
  `NAME_MATCH`; and answers say when they were cut to fit the budget. A
  second failure mode is indexed text acting as instructions. Labels,
  docstrings and headings come from the indexed files, so the MCP server's
  instructions tell callers to treat them as data. Index only repositories
  you trust.
- **Which participant(s) can take external actions (write, send, deploy)?**
  None of the lookup tools. The local `index` command writes only the index
  file. The cockpit's action executor (AG-004) keeps its own approval gate.
- **Does any one session combine untrusted input, sensitive data, and an
  external action? If so, where is the human gate, or how is the work
  split?** Not through these tools. They take no external action. The index
  holds code structure (names, paths, lines, short docstrings), not secrets
  or environment files. A calling agent may combine these answers with its
  own powers; its own harness holds that gate.
- **What is the human review point before any external action?** Not
  applicable to the lookup tools. Exposing the HTTP API beyond localhost
  requires `API_KEY` to be set (see `docs/2026-06-24 - deployment-guide.md`).
- **How are model outputs validated before they affect state?** Model
  output never reaches the index. Requests are validated against strict
  schemas (`backend/services/lookup_tools.py`). The index is opened
  read-only, and only the local `index` command rebuilds it, from Graphify
  output.
