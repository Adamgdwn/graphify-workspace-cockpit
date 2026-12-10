"""Graphify CLI service boundary.

This module keeps subprocess behavior, runtime detection, and safe error
mapping out of the FastAPI route handlers.

Graphify is launched through the signed Python interpreter (``python -m
graphify``) rather than the unsigned pip console-script shim. On Windows,
Smart App Control / WDAC blocks unsigned executables with WinError 4551
("An Application Control policy has blocked this file"); running the module
through the signed interpreter avoids that block. The resolved console script
remains a fallback when the package is not importable for the active
interpreter.
"""

from __future__ import annotations

import importlib.util
import os
import shutil
import signal
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Sequence

GRAPHIFY_EXECUTABLE = "graphify"
GRAPHIFY_MODULE = "graphify"
GRAPHIFY_MISSING = "GRAPHIFY_MISSING"
GRAPHIFY_TIMEOUT = "GRAPHIFY_TIMEOUT"
GRAPHIFY_COMMAND_FAILED = "GRAPHIFY_COMMAND_FAILED"
GRAPHIFY_BLOCKED = "GRAPHIFY_BLOCKED"
GRAPHIFY_VERSION_UNKNOWN = "GRAPHIFY_VERSION_UNKNOWN"
KILL_WAIT_S = 30  # how long to wait for a stopped process tree to close its output



@dataclass(frozen=True)
class GraphifyCommandResult:
    command: list[str]
    returncode: int
    stdout: str
    stderr: str

    @property
    def output(self) -> str:
        return (self.stdout or "") + (self.stderr or "")


class GraphifyServiceError(RuntimeError):
    def __init__(
        self,
        code: str,
        message: str,
        *,
        status_code: int = 503,
        command: Sequence[str] | None = None,
        stderr: str | None = None,
        stdout: str | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.command = list(command or [])
        self.stderr = stderr
        self.stdout = stdout

    def to_detail(self) -> dict:
        detail = {"code": self.code, "message": self.message}
        if self.stderr:
            detail["stderr"] = self.stderr[:500]
        return detail


def is_graphify_available(executable: str = GRAPHIFY_EXECUTABLE) -> bool:
    return _graphify_launch_prefix(executable) is not None


def get_graphify_version(
    executable: str = GRAPHIFY_EXECUTABLE,
    *,
    timeout: int = 5,
) -> str | None:
    try:
        result = _run_graphify(
            ["--version"],
            executable=executable,
            timeout=timeout,
            check=False,
        )
    except GraphifyServiceError:
        return None
    if result.returncode != 0:
        return None
    version = result.output.strip().splitlines()
    return version[0] if version else None


def get_graphify_status(
    executable: str = GRAPHIFY_EXECUTABLE,
    *,
    include_version: bool = True,
) -> dict:
    if not is_graphify_available(executable):
        return {
            "available": False,
            "version": None,
            "code": GRAPHIFY_MISSING,
            "message": "Graphify CLI is not installed or is not on PATH.",
        }

    version = get_graphify_version(executable) if include_version else None
    status = {"available": True, "version": version, "code": None, "message": None}
    if include_version and version is None:
        status["code"] = GRAPHIFY_VERSION_UNKNOWN
        status["message"] = "Graphify CLI was found, but its version could not be read."
    return status


def run_graphify_update(
    target: str | Path,
    *,
    cwd: str | Path | None = None,
    timeout: int = 300,
    out_dir: str | Path | None = None,
) -> GraphifyCommandResult:
    """Build ``target``'s code graph; with ``out_dir`` every file Graphify writes goes there."""
    return _run_graphify(
        ["update", str(target), "--no-cluster"],
        cwd=cwd,
        timeout=timeout,
        out_dir=out_dir,
    )


def run_graphify_extract(
    target: str | Path,
    *,
    cwd: str | Path | None = None,
    backend: str,
    model: str | None = None,
    mode: str | None = "deep",
    timeout: int = 1800,
    api_timeout: int = 600,
    max_concurrency: int = 2,
    no_cluster: bool = True,
    out_dir: str | Path | None = None,
) -> GraphifyCommandResult:
    args = ["extract", str(target), "--backend", backend]
    if model:
        args.extend(["--model", model])
    if mode:
        args.extend(["--mode", mode])
    if max_concurrency > 0:
        args.extend(["--max-concurrency", str(max_concurrency)])
    if api_timeout > 0:
        args.extend(["--api-timeout", str(api_timeout)])
    if no_cluster:
        args.append("--no-cluster")
    return _run_graphify(args, cwd=cwd, timeout=timeout, out_dir=out_dir)


def run_graphify_merge(
    graph_paths: Iterable[str | Path],
    *,
    out_path: str | Path,
    timeout: int = 300,
) -> GraphifyCommandResult:
    args = ["merge-graphs", *[str(p) for p in graph_paths], "--out", str(out_path)]
    return _run_graphify(args, timeout=timeout)


def _run_graphify(
    args: Sequence[str],
    *,
    executable: str = GRAPHIFY_EXECUTABLE,
    cwd: str | Path | None = None,
    timeout: int,
    check: bool = True,
    out_dir: str | Path | None = None,
) -> GraphifyCommandResult:
    """Run Graphify. ``out_dir`` sets ``GRAPHIFY_OUT``, which Graphify reads for its
    graph, cache and manifest, so nothing is written into the folder being read."""
    prefix = _graphify_launch_prefix(executable)
    env = None
    if out_dir is not None:
        env = {**os.environ, "GRAPHIFY_OUT": str(Path(out_dir).resolve())}
    display_command = [executable, *[str(arg) for arg in args]]
    if prefix is None:
        raise GraphifyServiceError(
            GRAPHIFY_MISSING,
            "Graphify CLI is not installed or is not on PATH. Install it with `pip install graphifyy`.",
            status_code=503,
            command=display_command,
        )

    try:
        completed = _run_process(
            [*prefix, *[str(arg) for arg in args]],
            cwd=str(cwd) if cwd is not None else None,
            timeout=timeout,
            env=env,
        )
    except subprocess.TimeoutExpired as exc:
        raise GraphifyServiceError(
            GRAPHIFY_TIMEOUT,
            f"Graphify CLI timed out after {timeout} seconds.",
            status_code=504,
            command=display_command,
            stderr=exc.stderr if isinstance(exc.stderr, str) else None,
            stdout=exc.stdout if isinstance(exc.stdout, str) else None,
        ) from exc
    except FileNotFoundError as exc:
        raise GraphifyServiceError(
            GRAPHIFY_MISSING,
            "Graphify CLI is not installed or is not on PATH. Install it with `pip install graphifyy`.",
            status_code=503,
            command=display_command,
        ) from exc
    except OSError as exc:
        # Windows Smart App Control / WDAC blocks unsigned binaries with
        # WinError 4551 ("An Application Control policy has blocked this file").
        # Surface an actionable, structured error instead of a raw OSError string.
        raise GraphifyServiceError(
            GRAPHIFY_BLOCKED,
            "The OS blocked the Graphify process (e.g. Windows Smart App Control). "
            "Graphify is launched through the signed Python interpreter to avoid this; "
            "if it persists, confirm Graphify is installed in the backend virtualenv.",
            status_code=503,
            command=display_command,
            stderr=str(exc),
        ) from exc

    result = GraphifyCommandResult(
        command=display_command,
        returncode=completed.returncode,
        stdout=completed.stdout or "",
        stderr=completed.stderr or "",
    )
    if check and result.returncode != 0:
        raise GraphifyServiceError(
            GRAPHIFY_COMMAND_FAILED,
            "Graphify CLI returned a non-zero exit code.",
            status_code=503,
            command=display_command,
            stderr=result.stderr,
            stdout=result.stdout,
        )
    return result


def _run_process(
    command: Sequence[str],
    *,
    cwd: str | None,
    timeout: float,
    env: dict | None,
) -> subprocess.CompletedProcess:
    """Run ``command`` and capture its output; past ``timeout`` stop it and every process it started.

    ``subprocess.run`` stops only the direct child on timeout. Graphify starts worker processes (and on
    Windows a virtualenv's python.exe is itself a launcher for the real interpreter); those hold the
    output pipes open, so ``run`` would wait for them and the build would carry on long after its timeout.
    """
    process = subprocess.Popen(
        list(command),
        cwd=cwd,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=os.name != "nt",  # its own process group, so the group can be stopped
    )
    try:
        stdout, stderr = process.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        _stop_tree(process)
        try:
            stdout, stderr = process.communicate(timeout=KILL_WAIT_S)
        except subprocess.TimeoutExpired:
            stdout, stderr = None, None
        raise subprocess.TimeoutExpired(process.args, timeout, output=stdout, stderr=stderr) from None
    return subprocess.CompletedProcess(process.args, process.returncode, stdout, stderr)



def _stop_tree(process: subprocess.Popen) -> None:
    """Stop ``process`` and every process it started."""
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)], capture_output=True,
                       timeout=KILL_WAIT_S, check=False)
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass
    process.kill()  # in case the tree stop missed it; harmless when already gone


def _graphify_module_available(module: str = GRAPHIFY_MODULE) -> bool:
    """Report whether the active interpreter can import the Graphify package."""
    try:
        return importlib.util.find_spec(module) is not None
    except (ImportError, ValueError):
        return False


def _graphify_launch_prefix(executable: str = GRAPHIFY_EXECUTABLE) -> list[str] | None:
    """Return the argv prefix used to launch Graphify, or None if unavailable.

    Prefer running Graphify through the signed Python interpreter
    (``python -m graphify``) so Windows Smart App Control / WDAC does not block
    the unsigned pip console-script shim (which raises WinError 4551). Fall back
    to the resolved console script when the module cannot be imported by the
    active interpreter.
    """
    if _graphify_module_available():
        return [sys.executable, "-m", GRAPHIFY_MODULE]
    resolved = _resolve_graphify(executable)
    return [resolved] if resolved is not None else None


def _resolve_graphify(executable: str = GRAPHIFY_EXECUTABLE) -> str | None:
    resolved = shutil.which(executable)
    if resolved is not None:
        return resolved

    # Launchers call `.venv/bin/uvicorn` directly without activating the venv,
    # so PATH may not include the sibling `graphify` console script.
    candidates = [Path(sys.executable).with_name(executable)]
    if os.name == "nt" and not Path(executable).suffix:
        candidates.extend(
            Path(sys.executable).with_name(f"{executable}{suffix}")
            for suffix in (".exe", ".cmd", ".bat")
        )
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    return None
