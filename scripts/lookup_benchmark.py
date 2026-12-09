"""Chunk 8 measurement harness: the same questions through four tool setups.

Each run is a fresh, isolated headless Claude Code session (`claude -p`), so
answers depend only on the question, the arm's tools and a short tool hint:

- ``native``: Read, Grep and Glob only.
- ``cli``: the same plus Bash limited to the ``graphify`` command line.
- ``service``: the same plus the ``graph-lookup`` MCP server (this repo).
- ``upstream``: the same plus Graphify's own MCP server (``graphify.serve``).

Sessions load no user, project or local settings, no MCP servers beyond the
arm's own, and start in an empty folder. The question file is private (it
names real repositories) and lives outside the repository, as do the raw
transcripts. Usage::

    python scripts/lookup_benchmark.py run --bench Q.json --out DIR --index IDX
    python scripts/lookup_benchmark.py summary --out DIR

The question file is JSON: ``{"repos": {name: path}, "questions": [{"id",
"category", "question", "rubric": [[regex, ...], ...]}]}``. Each rubric item
is a list of alternatives; an answer scores the share of items it matches.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import re
import shutil
import statistics
import subprocess
import sys
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
ARMS = ("native", "cli", "service", "upstream")
BASE_TOOLS = "Read,Grep,Glob"
PASS_SCORE = 0.8
RUN_TIMEOUT_S = 900

PROMPT = (
    "Answer this question about the code in the repositories below. Do not change any files. "
    "Answer concisely, naming each relevant repository and file path, with line numbers where you can.\n\n"
    "Repositories:\n{repos}\n\nQuestion: {question}\n"
)

HINTS = {
    "native": "",
    "cli": (
        "The graphify command line is installed. Each repository has a graph at "
        "<repository>/graphify-out/graph.json. For code questions, first try "
        '`graphify query "<question>" --graph "<repository>/graphify-out/graph.json"`, '
        '`graphify path "A" "B" --graph ...` or `graphify explain "X" --graph ...`, '
        "then read only the files you need."
    ),
    "service": (
        "The graph-lookup MCP server indexes every repository listed. For code questions, first try its "
        "search, trace, impact and findings tools, then read only the files you need."
    ),
    "upstream": (
        "The graphify MCP server serves each repository's graph. Pass project_path set to a repository "
        "folder to choose that repository (the default is {default}). For code questions, first try its "
        "tools (query_graph, get_node, get_neighbors, shortest_path, affected), then read only the files "
        "you need."
    ),
}


@dataclass
class Run:
    """One finished session and its measurements."""

    question: str
    category: str
    arm: str
    rep: int
    score: float
    cost_usd: float
    input_tokens: int
    output_tokens: int
    tool_calls: int
    tool_result_chars: int
    duration_ms: int
    turns: int
    is_error: bool
    denials: int
    tools: dict = field(default_factory=dict)

    @property
    def total_tokens(self) -> int:
        return self.input_tokens + self.output_tokens


def score_answer(answer: str, rubric: list[list[str]]) -> float:
    """Share of rubric items matched (case-insensitive); each item lists alternatives."""
    if not rubric:
        return 0.0
    hits = sum(1 for options in rubric if any(re.search(o, answer, re.IGNORECASE) for o in options))
    return hits / len(rubric)


def parse_stream(lines: list[str]) -> dict:
    """Pull tool calls, tool-result size and the final result out of stream-json output."""
    tools: dict[str, int] = {}
    result_chars = 0
    final: dict = {}
    for line in lines:
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        kind = event.get("type")
        if kind == "result":
            final = event
        elif kind in ("assistant", "user"):
            for part in _content(event):
                if part.get("type") == "tool_use":
                    tools[part.get("name", "?")] = tools.get(part.get("name", "?"), 0) + 1
                elif part.get("type") == "tool_result":
                    result_chars += len(json.dumps(part.get("content", "")))
    return {"tools": tools, "tool_result_chars": result_chars, "final": final}


def _content(event: dict) -> list[dict]:
    content = (event.get("message") or {}).get("content")
    return [part for part in content if isinstance(part, dict)] if isinstance(content, list) else []


def input_tokens(usage: dict) -> int:
    """Every input token the session processed, cached or not."""
    keys = ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")
    return sum(int(usage.get(key) or 0) for key in keys)


def to_run(question: dict, arm: str, rep: int, parsed: dict) -> Run:
    final = parsed["final"]
    usage = final.get("usage") or {}
    return Run(
        question=question["id"],
        category=question["category"],
        arm=arm,
        rep=rep,
        score=score_answer(str(final.get("result") or ""), question["rubric"]),
        cost_usd=float(final.get("total_cost_usd") or 0.0),
        input_tokens=input_tokens(usage),
        output_tokens=int(usage.get("output_tokens") or 0),
        tool_calls=sum(parsed["tools"].values()),
        tool_result_chars=parsed["tool_result_chars"],
        duration_ms=int(final.get("duration_ms") or 0),
        turns=int(final.get("num_turns") or 0),
        is_error=bool(final.get("is_error", True)),
        denials=len(final.get("permission_denials") or []),
        tools=parsed["tools"],
    )


# --- running sessions ------------------------------------------------------


def mcp_config(arm: str, args: argparse.Namespace, default_graph: Path) -> dict | None:
    python = str(Path(args.python).resolve())
    if arm == "service":
        server = {
            "command": python,
            "args": ["-m", "backend.lookup", "--index", str(Path(args.index).resolve()), "mcp"],
            "env": {"PYTHONPATH": str(REPO_ROOT)},
        }
        return {"mcpServers": {"graph-lookup": server}}
    if arm == "upstream":
        return {"mcpServers": {"graphify": {"command": python, "args": ["-m", "graphify.serve", str(default_graph)]}}}
    return None


def claude_executable() -> str:
    """The real executable: npm's Windows `.cmd` wrapper mangles empty arguments."""
    found = shutil.which("claude") or "claude"
    if found.lower().endswith((".cmd", ".ps1")):
        exe = Path(found).parent / "node_modules" / "@anthropic-ai" / "claude-code" / "bin" / "claude.exe"
        if exe.exists():
            return str(exe)
    return found


def read_roots(paths: list[str]) -> list[str]:
    """Folders sessions may read: the repositories' common parent, so one search can span them all.

    Falls back to the repositories themselves when they share only a drive root.
    """
    try:
        common = Path(os.path.commonpath(paths))
    except ValueError:  # different drives
        return paths
    return paths if common == Path(common.anchor) else [str(common)]


def session_command(arm: str, args: argparse.Namespace, bench: dict, config_dir: Path) -> list[str]:
    repos = list(bench["repos"].items())
    default_name, default_root = repos[0]
    command = [
        claude_executable(), "-p", "--output-format", "stream-json", "--verbose",
        "--model", args.model, "--effort", args.effort,
        "--setting-sources", "", "--strict-mcp-config", "--no-session-persistence",
        "--max-budget-usd", str(args.max_budget_usd),
        "--tools", BASE_TOOLS + (",Bash" if arm == "cli" else ""),
        "--add-dir", *read_roots([path for _, path in repos]),
    ]
    allowed = {"cli": "Bash(graphify:*)", "service": "mcp__graph-lookup", "upstream": "mcp__graphify"}.get(arm)
    if allowed:
        command += ["--allowedTools", allowed]
    config = mcp_config(arm, args, Path(default_root) / "graphify-out" / "graph.json")
    if config:
        path = config_dir / f"mcp-{arm}.json"
        path.write_text(json.dumps(config, indent=2), encoding="utf-8")
        command += ["--mcp-config", str(path)]
    hint = HINTS[arm].format(default=default_name)
    if hint:
        command += ["--append-system-prompt", hint]
    return command


def run_one(question: dict, arm: str, rep: int, args: argparse.Namespace, bench: dict, out: Path) -> Run:
    repos = "\n".join(f"- {name}: {path}" for name, path in bench["repos"].items())
    prompt = PROMPT.format(repos=repos, question=question["question"])
    cwd = out / "cwd"
    cwd.mkdir(parents=True, exist_ok=True)
    command = session_command(arm, args, bench, out)
    started = time.time()
    proc = subprocess.run(command, input=prompt, capture_output=True, text=True, encoding="utf-8",
                          cwd=cwd, timeout=RUN_TIMEOUT_S, check=False)
    raw = out / "runs" / f"{question['id']}-{arm}-{rep}.jsonl"
    raw.parent.mkdir(parents=True, exist_ok=True)
    raw.write_text(proc.stdout + ("\n#stderr\n" + proc.stderr if proc.stderr else ""), encoding="utf-8")
    run = to_run(question, arm, rep, parse_stream(proc.stdout.splitlines()))
    if not run.duration_ms:
        run.duration_ms = int(1000 * (time.time() - started))
    return run


def plan_runs(bench: dict, arms: list[str], reps: int, only: set[str], seed: int) -> list[tuple]:
    """Every (question, arm, rep), shuffled within each repetition so arms share conditions."""
    rng = random.Random(seed)
    order = []
    for rep in range(1, reps + 1):
        batch = [(q, arm, rep) for q in bench["questions"] if not only or q["id"] in only for arm in arms]
        rng.shuffle(batch)
        order += batch
    return order


def load_results(out: Path) -> list[dict]:
    path = out / "results.jsonl"
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


API_KEY_VARS = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")


def api_key_in_use(environ: dict) -> list[str]:
    """Names of set variables that would bill sessions to the API instead of the subscription login."""
    return [name for name in API_KEY_VARS if environ.get(name)]


def command_run(args: argparse.Namespace) -> int:
    blocked = api_key_in_use(dict(os.environ))
    if blocked:
        print(f"refusing to run: {', '.join(blocked)} is set; sessions must use the subscription login, not the API")
        return 2
    bench = json.loads(Path(args.bench).read_text(encoding="utf-8"))
    out = Path(args.out).resolve()  # sessions start in out/cwd, so relative paths would break
    out.mkdir(parents=True, exist_ok=True)
    done = {(r["question"], r["arm"], r["rep"]) for r in load_results(out)}
    only = set(args.only.split(",")) if args.only else set()
    todo = [t for t in plan_runs(bench, args.arms.split(","), args.reps, only, args.seed)
            if (t[0]["id"], t[1], t[2]) not in done]
    print(f"{len(todo)} sessions to run ({len(done)} already recorded)", flush=True)
    with (out / "results.jsonl").open("a", encoding="utf-8") as sink:
        for n, (question, arm, rep) in enumerate(todo, 1):
            run = run_one(question, arm, rep, args, bench, out)
            if run.is_error and not run.turns:
                print(f"{run.question} {run.arm} r{run.rep}: the session did not start; see runs/ (not recorded)")
                return 1
            row = {**asdict(run), "total_tokens": run.total_tokens}
            sink.write(json.dumps(row) + "\n")
            sink.flush()
            print(f"[{n}/{len(todo)}] {run.question} {run.arm} r{run.rep}: score {run.score:.2f} "
                  f"tokens {run.total_tokens} calls {run.tool_calls} ${run.cost_usd:.3f} "
                  f"{run.duration_ms / 1000:.0f}s{' ERROR' if run.is_error else ''}", flush=True)
    return 0


# --- summarising -----------------------------------------------------------


def per_question(rows: list[dict], arm: str, category: str | None) -> dict[str, list[dict]]:
    grouped: dict[str, list[dict]] = {}
    for row in rows:
        if row["arm"] == arm and (category is None or row["category"] == category):
            grouped.setdefault(row["question"], []).append(row)
    return grouped


def arm_stats(rows: list[dict], arm: str, category: str | None = None) -> dict:
    """Per question, average the repetitions; then summarise across questions."""
    grouped = per_question(rows, arm, category)
    if not grouped:
        return {}

    def mean_of(key: str) -> list[float]:
        return [statistics.mean(r[key] for r in runs) for runs in grouped.values()]

    scores = mean_of("score")
    return {
        "questions": len(grouped),
        "runs": sum(len(runs) for runs in grouped.values()),
        "score": statistics.mean(scores),
        "pass_rate": statistics.mean(1.0 if r["score"] >= PASS_SCORE else 0.0
                                     for runs in grouped.values() for r in runs),
        "tokens": statistics.median(mean_of("total_tokens")),
        "cost_usd": statistics.median(mean_of("cost_usd")),
        "tool_calls": statistics.median(mean_of("tool_calls")),
        "seconds": statistics.median(mean_of("duration_ms")) / 1000,
        "errors": sum(1 for runs in grouped.values() for r in runs if r["is_error"]),
    }


CONTROL = "exact_string"


def verdict(rows: list[dict]) -> list[str]:
    """Apply the pass threshold recorded in the plan before the run.

    Every category except the exact-string controls counts as a lookup question.
    A run with no controls (the deeper-question run) is judged on the lookup checks only.
    """
    lines = []
    lookup = [r for r in rows if r["category"] != CONTROL]
    controls = [r for r in rows if r["category"] == CONTROL]
    native, native_c = arm_stats(lookup, "native"), arm_stats(controls, "native")
    for arm in ("service", "upstream", "cli"):
        stats, stats_c = arm_stats(lookup, arm), arm_stats(controls, arm)
        if not (stats and native):
            continue
        checks = {
            "correctness": stats["score"] >= native["score"] - 0.05,
            "tokens <= 75% of native": stats["tokens"] <= 0.75 * native["tokens"],
        }
        if controls:
            if not (stats_c and native_c):
                continue
            checks["controls correctness"] = stats_c["score"] >= native_c["score"] - 0.05
            checks["controls tokens <= 110% of native"] = stats_c["tokens"] <= 1.10 * native_c["tokens"]
        result = "PASS" if all(checks.values()) else "FAIL"
        detail = ", ".join(f"{name} {'yes' if ok else 'no'}" for name, ok in checks.items())
        lines.append(f"{arm}: {result} ({detail})")
    return lines


def command_summary(args: argparse.Namespace) -> int:
    rows = load_results(Path(args.out))
    header = f"{'arm':<9}{'category':<14}{'q':>3}{'runs':>5}{'score':>7}{'pass':>6}{'tokens':>9}{'$':>7}" \
             f"{'calls':>7}{'sec':>6}{'err':>5}"
    print(header)
    for category in (None, *sorted({r["category"] for r in rows})):
        for arm in ARMS:
            s = arm_stats(rows, arm, category)
            if s:
                print(f"{arm:<9}{category or 'all':<14}{s['questions']:>3}{s['runs']:>5}{s['score']:>7.2f}"
                      f"{s['pass_rate']:>6.2f}{s['tokens']:>9.0f}{s['cost_usd']:>7.3f}{s['tool_calls']:>7.1f}"
                      f"{s['seconds']:>6.0f}{s['errors']:>5}")
    print()
    for line in verdict(rows):
        print(line)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="lookup_benchmark", description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run", help="run sessions (resumes; skips runs already recorded)")
    run.add_argument("--bench", required=True, help="private question file (JSON)")
    run.add_argument("--out", required=True, help="output folder for results and raw transcripts")
    run.add_argument("--index", required=True, help="lookup index for the service arm")
    run.add_argument("--python", default=sys.executable, help="interpreter with this repo's backend requirements")
    run.add_argument("--arms", default=",".join(ARMS))
    run.add_argument("--reps", type=int, default=3)
    run.add_argument("--only", default="", help="comma-separated question ids")
    run.add_argument("--model", default="opus")
    run.add_argument("--effort", default="high")
    run.add_argument("--max-budget-usd", type=float, default=3.0, help="cap per session")
    run.add_argument("--seed", type=int, default=8)
    summary = sub.add_parser("summary", help="summarise results.jsonl and apply the pass threshold")
    summary.add_argument("--out", required=True)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    os.environ.pop("CLAUDECODE", None)  # let nested sessions start from inside an agent
    return command_run(args) if args.command == "run" else command_summary(args)


if __name__ == "__main__":
    raise SystemExit(main())
