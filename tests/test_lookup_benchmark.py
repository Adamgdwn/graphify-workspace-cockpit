"""The Chunk 8 measurement harness: scoring, transcript parsing, planning and the verdict."""

import argparse
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("lookup_benchmark", ROOT / "scripts" / "lookup_benchmark.py")
bench = importlib.util.module_from_spec(_spec)
sys.modules["lookup_benchmark"] = bench  # dataclasses look the module up while it loads
_spec.loader.exec_module(bench)

QUESTION = {"id": "Q1", "category": "structural", "question": "Who calls f?", "rubric": [["a\\.py"], ["b\\.py", "beta"]]}


def _stream(result: str, tools: list[str]) -> list[str]:
    events = [{"type": "system", "subtype": "init"}]
    for name in tools:
        events.append({"type": "assistant", "message": {"content": [{"type": "tool_use", "name": name, "input": {}}]}})
        events.append({"type": "user", "message": {"content": [{"type": "tool_result", "content": "x" * 10}]}})
    events.append({
        "type": "result", "result": result, "is_error": False, "total_cost_usd": 0.25, "num_turns": 3,
        "duration_ms": 4200, "permission_denials": [{"tool_name": "Bash"}],
        "usage": {"input_tokens": 10, "cache_creation_input_tokens": 100, "cache_read_input_tokens": 1000,
                  "output_tokens": 50},
    })
    return [json.dumps(e) for e in events] + ["not json"]


def test_score_counts_rubric_items_with_alternatives():
    assert bench.score_answer("A.PY and beta", QUESTION["rubric"]) == 1.0
    assert bench.score_answer("only a.py", QUESTION["rubric"]) == 0.5
    assert bench.score_answer("anything", []) == 0.0


def test_stream_parsing_counts_tools_tokens_and_result():
    run = bench.to_run(QUESTION, "service", 2, bench.parse_stream(_stream("a.py, b.py", ["Grep", "Grep", "mcp__x"])))
    assert (run.score, run.tool_calls, run.tools) == (1.0, 3, {"Grep": 2, "mcp__x": 1})
    assert (run.input_tokens, run.output_tokens, run.total_tokens) == (1110, 50, 1160)
    assert (run.cost_usd, run.turns, run.duration_ms, run.denials, run.is_error) == (0.25, 3, 4200, 1, False)
    assert run.tool_result_chars > 0


def test_missing_result_counts_as_an_error():
    run = bench.to_run(QUESTION, "native", 1, bench.parse_stream(["garbage"]))
    assert run.is_error and run.score == 0.0


def test_plan_covers_every_combination_and_filters():
    data = {"questions": [QUESTION, {**QUESTION, "id": "Q2"}]}
    order = bench.plan_runs(data, ["native", "service"], 2, set(), seed=1)
    assert len(order) == 8 and {(q["id"], a, r) for q, a, r in order} == {
        (q, a, r) for q in ("Q1", "Q2") for a in ("native", "service") for r in (1, 2)}
    assert [r for _, _, r in order] == sorted(r for _, _, r in order)  # repetitions run in order
    assert {q["id"] for q, _, _ in bench.plan_runs(data, ["native"], 1, {"Q2"}, seed=1)} == {"Q2"}


def test_session_isolation_flags(tmp_path):
    data = {"repos": {"alpha": str(tmp_path / "alpha")}, "questions": []}
    args = argparse.Namespace(model="opus", effort="high", max_budget_usd=2.0, python="python", index=str(tmp_path / "i.db"))
    native = bench.session_command("native", args, data, tmp_path)
    assert native[native.index("--setting-sources") + 1] == ""
    assert "--strict-mcp-config" in native and "--mcp-config" not in native and "--allowedTools" not in native
    assert native[native.index("--tools") + 1] == "Read,Grep,Glob"
    cli = bench.session_command("cli", args, data, tmp_path)
    assert cli[cli.index("--tools") + 1] == "Read,Grep,Glob,Bash"
    assert cli[cli.index("--allowedTools") + 1] == "Bash(graphify:*)"
    service = bench.session_command("service", args, data, tmp_path)
    config = json.loads(Path(service[service.index("--mcp-config") + 1]).read_text())
    assert config["mcpServers"]["graph-lookup"]["args"][-1] == "mcp"
    upstream = bench.session_command("upstream", args, data, tmp_path)
    assert "alpha" in upstream[upstream.index("--append-system-prompt") + 1]


def test_refuses_to_run_on_an_api_key(monkeypatch, tmp_path):
    assert bench.api_key_in_use({"ANTHROPIC_API_KEY": "", "PATH": "x"}) == []
    assert bench.api_key_in_use({"ANTHROPIC_AUTH_TOKEN": "t"}) == ["ANTHROPIC_AUTH_TOKEN"]
    monkeypatch.setenv("ANTHROPIC_API_KEY", "not-a-real-key")
    assert bench.main(["run", "--bench", str(tmp_path / "missing.json"), "--out", str(tmp_path), "--index", "i"]) == 2
    assert not (tmp_path / "results.jsonl").exists()


def test_sessions_can_search_across_all_repositories(tmp_path):
    a, b = str(tmp_path / "code" / "a"), str(tmp_path / "code" / "web" / "b")
    assert bench.read_roots([a, b]) == [str(tmp_path / "code")]
    assert bench.read_roots([a]) == [a]


def _row(arm, category, question, score, tokens):
    return {"arm": arm, "category": category, "question": question, "score": score, "total_tokens": tokens,
            "cost_usd": 0.1, "tool_calls": 2, "duration_ms": 1000, "is_error": False}


def test_verdict_applies_the_recorded_threshold():
    rows = []
    for q in ("A", "B"):
        rows += [_row("native", "structural", q, 1.0, 100_000), _row("native", "exact_string", q + "x", 1.0, 50_000)]
        rows += [_row("service", "structural", q, 1.0, 60_000), _row("service", "exact_string", q + "x", 1.0, 52_000)]
        rows += [_row("upstream", "structural", q, 1.0, 90_000), _row("upstream", "exact_string", q + "x", 1.0, 50_000)]
    lines = bench.verdict(rows)
    assert lines[0].startswith("service: PASS")
    assert lines[1].startswith("upstream: FAIL") and "tokens <= 75% of native no" in lines[1]


def test_verdict_without_controls_judges_the_lookup_questions_only():
    rows = []
    for q in ("A", "B"):
        rows += [_row("native", "impact", q, 1.0, 100_000), _row("service", "impact", q, 0.97, 70_000)]
    assert bench.verdict(rows) == ["service: PASS (correctness yes, tokens <= 75% of native yes)"]
    rows = [r for r in rows if r["arm"] == "native"] + [_row("service", "impact", "A", 1.0, 80_000)]
    assert bench.verdict(rows)[0].startswith("service: FAIL")


def test_arm_stats_averages_repetitions_before_summarising():
    rows = [_row("native", "structural", "A", 1.0, 100), _row("native", "structural", "A", 0.0, 300),
            _row("native", "structural", "B", 1.0, 1000)]
    stats = bench.arm_stats(rows, "native")
    assert stats["questions"] == 2 and stats["runs"] == 3
    assert stats["score"] == 0.75 and stats["tokens"] == 600  # median of 200 and 1000
    assert abs(stats["pass_rate"] - 2 / 3) < 1e-9
