"""Ask the owner's own agent command one question (plan: "The map as a working tool", slice M7).

The model runs on the owner's Claude Code or Codex login on this computer, never on an API key:

- Claude Code (``claude -p``) is used when its login is a claude.ai subscription and neither
  ``ANTHROPIC_API_KEY`` nor ``ANTHROPIC_AUTH_TOKEN`` is set.
- Codex (``codex exec``) is used otherwise, when it is logged in with ChatGPT and ``OPENAI_API_KEY`` is not set.

Each run has no tools, no project instructions, plugins or MCP servers, and keeps no session. It runs in an
empty folder in the cockpit's own state, so it reads and writes none of the owner's files. The usage it
reports in dollars is an API-equivalent figure; the run itself is subscription usage.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

RUN_TIMEOUT_S = 240
STATUS_TIMEOUT_S = 20
CLAUDE_MODEL = "sonnet"  # a suggestion needs judgement, not the largest model; keeps usage low
_API_KEY_VARIABLES = {"claude": ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"), "codex": ("OPENAI_API_KEY",)}


class AgentUnavailable(RuntimeError):
    """No agent command can run on the owner's subscription login; the message says why and what to do."""


class AgentFailed(RuntimeError):
    """The agent command ran but gave no usable answer."""


@dataclass(frozen=True)
class Agent:
    name: str  # "claude" or "codex"
    title: str  # "Claude Code" or "Codex"
    command: Path


@dataclass
class Answer:
    data: dict
    agent: str
    model: str | None
    seconds: float
    api_equivalent_usd: float | None = None
    notes: list[str] = field(default_factory=list)


Runner = Callable[..., subprocess.CompletedProcess]


def _claude_command(found: str) -> Path:
    """The real ``claude.exe`` behind npm's ``claude.cmd`` shim on Windows, so arguments are not re-quoted by cmd."""
    path = Path(found)
    if path.suffix.lower() in (".cmd", ".bat", ".ps1", ""):
        real = path.parent / "node_modules" / "@anthropic-ai" / "claude-code" / "bin" / "claude.exe"
        if real.is_file():
            return real
    return path


def find_agent(env: Mapping[str, str] | None = None, run: Runner = subprocess.run,
               which: Callable[[str], str | None] = shutil.which) -> Agent:
    """The first agent command logged in on a subscription; ``AgentUnavailable`` says why none is."""
    env = os.environ if env is None else env
    reasons: list[str] = []
    claude = which("claude")
    if claude:
        reason = _claude_refusal(_claude_command(claude), env, run)
        if reason is None:
            return Agent("claude", "Claude Code", _claude_command(claude))
        reasons.append(reason)
    else:
        reasons.append("Claude Code (claude) is not installed")
    codex = which("codex")
    if codex:
        reason = _codex_refusal(Path(codex), env, run)
        if reason is None:
            return Agent("codex", "Codex", Path(codex))
        reasons.append(reason)
    else:
        reasons.append("Codex (codex) is not installed")
    raise AgentUnavailable("; ".join(reasons) + ". Suggestions run only on your own subscription login, never on an "
                           "API key: log in with `claude` (claude.ai account) or `codex login` (ChatGPT).")


def _key_set(name: str, env: Mapping[str, str]) -> str | None:
    found = [var for var in _API_KEY_VARIABLES[name] if env.get(var)]
    return " and ".join(found) if found else None


def _claude_refusal(command: Path, env: Mapping[str, str], run: Runner) -> str | None:
    if key := _key_set("claude", env):
        return f"Claude Code would use {key} (API billing); unset it to use your claude.ai login"
    try:
        done = run([str(command), "auth", "status"], capture_output=True, text=True, timeout=STATUS_TIMEOUT_S,
                   env=dict(env), stdin=subprocess.DEVNULL)
        status = json.loads(done.stdout or "{}")
    except (OSError, subprocess.SubprocessError, ValueError):
        return "Claude Code's login could not be read"
    if not status.get("loggedIn"):
        return "Claude Code is not logged in"
    if status.get("authMethod") != "claude.ai":
        return f"Claude Code is logged in with {status.get('authMethod') or 'an unknown method'}, not a claude.ai subscription"
    return None


def _codex_refusal(command: Path, env: Mapping[str, str], run: Runner) -> str | None:
    if key := _key_set("codex", env):
        return f"Codex would use {key} (API billing); unset it to use your ChatGPT login"
    try:
        done = run([str(command), "login", "status"], capture_output=True, text=True, timeout=STATUS_TIMEOUT_S,
                   env=dict(env), stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return "Codex's login could not be read"
    said = f"{done.stdout}\n{done.stderr}"
    if "ChatGPT" not in said:
        return "Codex is not logged in with ChatGPT"
    return None


def ask(prompt: str, schema: Mapping, work_dir: Path, *, agent: Agent | None = None,
        env: Mapping[str, str] | None = None, run: Runner = subprocess.run,
        clock: Callable[[], float] = time.perf_counter) -> Answer:
    """One question to the owner's agent command; the answer is an object that follows ``schema``."""
    env = dict(os.environ if env is None else env)
    agent = agent or find_agent(env, run)
    work_dir.mkdir(parents=True, exist_ok=True)
    started = clock()
    if agent.name == "claude":
        data, model, usd = _ask_claude(agent, prompt, schema, work_dir, env, run)
    else:
        data, model, usd = _ask_codex(agent, prompt, schema, work_dir, env, run)
    return Answer(data, agent.title, model, round(clock() - started, 1), usd)


def _ask_claude(agent: Agent, prompt: str, schema: Mapping, work_dir: Path, env: dict, run: Runner
                ) -> tuple[dict, str | None, float | None]:
    args = [str(agent.command), "-p", "--output-format", "json", "--tools", "", "--no-session-persistence",
            "--safe-mode", "--strict-mcp-config", "--model", CLAUDE_MODEL, "--json-schema", json.dumps(schema)]
    done = _run(run, args, prompt, work_dir, env)
    try:
        reply = json.loads(done.stdout)
    except ValueError as error:
        raise AgentFailed(f"Claude Code gave no answer ({_tail(done.stderr) or 'exit ' + str(done.returncode)})") from error
    if reply.get("is_error") or reply.get("subtype") != "success":
        raise AgentFailed(f"Claude Code could not answer: {str(reply.get('result') or reply.get('subtype'))[:300]}")
    data = reply.get("structured_output")
    if not isinstance(data, dict):
        data = _json_object(str(reply.get("result") or ""))
    models = [name for name in (reply.get("modelUsage") or {}) if "haiku" not in name] or list(reply.get("modelUsage") or {})
    return data, (models[0] if models else CLAUDE_MODEL), reply.get("total_cost_usd")


def _ask_codex(agent: Agent, prompt: str, schema: Mapping, work_dir: Path, env: dict, run: Runner
               ) -> tuple[dict, str | None, float | None]:
    with tempfile.TemporaryDirectory(dir=work_dir) as scratch:
        schema_file, answer_file = Path(scratch) / "schema.json", Path(scratch) / "answer.json"
        schema_file.write_text(json.dumps(_strict(schema)), encoding="utf-8")
        args = [str(agent.command), "exec", "--skip-git-repo-check", "--ephemeral", "--sandbox", "read-only",
                "--output-schema", str(schema_file), "-o", str(answer_file), "-C", str(work_dir), "-"]
        done = _run(run, args, prompt, work_dir, env)
        try:
            text = answer_file.read_text(encoding="utf-8")
        except OSError as error:
            raise AgentFailed(f"Codex gave no answer ({_tail(done.stderr) or 'exit ' + str(done.returncode)})") from error
    return _json_object(text), None, None


def _strict(schema: Mapping) -> dict:
    """Codex's structured output wants every property required and no others allowed, at every level."""
    out = dict(schema)
    if out.get("type") == "object" and isinstance(out.get("properties"), dict):
        out["properties"] = {k: _strict(v) for k, v in out["properties"].items()}
        out["required"] = list(out["properties"])
        out["additionalProperties"] = False
    if out.get("type") == "array" and isinstance(out.get("items"), dict):
        out["items"] = _strict(out["items"])
    return out


def _run(run: Runner, args: Sequence[str], prompt: str, work_dir: Path, env: dict) -> subprocess.CompletedProcess:
    try:
        return run(list(args), input=prompt, capture_output=True, text=True, encoding="utf-8", errors="replace",
                   timeout=RUN_TIMEOUT_S, cwd=str(work_dir), env=env)
    except subprocess.TimeoutExpired as error:
        raise AgentFailed(f"no answer within {RUN_TIMEOUT_S} seconds") from error
    except OSError as error:
        raise AgentFailed(f"could not start {args[0]}: {error}") from error


def _json_object(text: str) -> dict:
    start, end = text.find("{"), text.rfind("}")
    try:
        data = json.loads(text[start:end + 1]) if start != -1 and end > start else None
    except ValueError:
        data = None
    if not isinstance(data, dict):
        raise AgentFailed("the answer was not the expected JSON object")
    return data


def _tail(text: str | None) -> str:
    return (text or "").strip().splitlines()[-1][:300] if (text or "").strip() else ""
