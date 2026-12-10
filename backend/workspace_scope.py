"""Workspace scope inspection for safe, pre-scan tree summaries."""

from __future__ import annotations

import os
import json
from collections import Counter
from contextlib import contextmanager
from contextvars import ContextVar
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

try:
    from backend import config as _config
except ModuleNotFoundError:
    import config as _config


ScopeState = Literal["included", "excluded", "partial"]
EntryKind = Literal["directory", "file", "symlink", "other"]
SignalTier = Literal["overview", "important", "evidence", "hidden", "excluded"]
ImportanceTier = Literal["anchor", "interface", "important", "evidence", "hidden", "excluded"]

SIGNAL_TIERS = {"overview", "important", "evidence", "hidden", "excluded"}
IMPORTANCE_TIERS = {"anchor", "interface", "important", "evidence", "hidden", "excluded"}

DEFAULT_EXCLUDE_PATTERNS = [
    "node_modules/",
    ".venv/",
    "venv/",
    ".pnpm-store/",
    "dist/",
    "build/",
    ".next/",
    "out/",
    "coverage/",
    ".cache/",
    ".pytest_cache/",
    "__pycache__/",
    ".ruff_cache/",
    ".git/",
    "graphify-out/",
    "graphify-out/cache/",
    "workspace/state/",
    ".env*",
    "*.pem",
    "*.key",
]

DEFAULT_SIGNAL_SETTINGS = {
    "hide_low_signal": True,
    "show_generated": False,
    "min_visible_signal": "important",
}

VISIBLE_SIGNAL_TIERS = {"overview", "important"}
VISIBLE_KNOWLEDGE_TIERS = {"anchor", "interface", "important"}

GENERATED_TYPE_FILENAMES = {
    "_vercel-types.ts",
    "next-env.d.ts",
    "vite-env.d.ts",
}

LOCKFILE_NAMES = {
    "bun.lockb",
    "cargo.lock",
    "package-lock.json",
    "pnpm-lock.yaml",
    "poetry.lock",
    "uv.lock",
    "yarn.lock",
}

SOURCE_OF_TRUTH_NAMES = {
    "agents.md",
    "architecture.md",
    "claude.md",
    "dockerfile",
    "package.json",
    "project-control.yaml",
    "pyproject.toml",
    "readme.md",
    "requirements.txt",
    "roadmap.md",
    "runbook.md",
    "start_here.md",
    "tsconfig.json",
    "vite.config.ts",
}

IMPORTANT_PATH_MARKERS = {
    "adr",
    "adrs",
    "api",
    "auth",
    "config",
    "contracts",
    "db",
    "docs",
    "governance",
    "main",
    "migrations",
    "models",
    "policy",
    "prompts",
    "routes",
    "schema",
    "schemas",
    "settings",
    "standards",
}

INTERFACE_PATH_MARKERS = {
    "api",
    "auth",
    "contract",
    "contracts",
    "db",
    "interface",
    "interfaces",
    "migration",
    "migrations",
    "public",
    "route",
    "routes",
    "schema",
    "schemas",
    "storage",
}

CONFIG_BOUNDARY_NAMES = {
    "caddyfile",
    "docker-compose.yml",
    "docker-compose.yaml",
    "dockerfile",
    "eslint.config.js",
    "next.config.js",
    "next.config.mjs",
    "package.json",
    "project-control.yaml",
    "pyproject.toml",
    "requirements.txt",
    "tailwind.config.js",
    "tsconfig.json",
    "vite.config.ts",
}

ENTRYPOINT_NAMES = {
    "app.py",
    "index.ts",
    "index.tsx",
    "main.go",
    "main.py",
    "main.ts",
    "main.tsx",
    "server.py",
    "server.ts",
    "server.tsx",
}

HIGH_SIGNAL_TEST_MARKERS = {
    "api",
    "auth",
    "contract",
    "contracts",
    "e2e",
    "integration",
    "schema",
    "scope",
    "service",
    "smoke",
    "workflow",
}

LOW_SIGNAL_PATH_MARKERS = {
    "__fixtures__",
    "fixtures",
    "mocks",
    "snapshots",
    "testdata",
}

EXCLUDED_DIR_REASONS = {
    ".git": "VCS internals are excluded before indexing.",
    "node_modules": "Dependency folders are excluded before indexing.",
    ".venv": "Virtual environments are excluded before indexing.",
    "venv": "Virtual environments are excluded before indexing.",
    ".pnpm-store": "Dependency stores are excluded before indexing.",
    "dist": "Build outputs are excluded before indexing.",
    "build": "Build outputs are excluded before indexing.",
    ".next": "Build outputs are excluded before indexing.",
    "out": "Build outputs are excluded before indexing.",
    "coverage": "Coverage output is excluded before indexing.",
    ".cache": "Caches are excluded before indexing.",
    ".pytest_cache": "Caches are excluded before indexing.",
    "__pycache__": "Caches are excluded before indexing.",
    ".ruff_cache": "Caches are excluded before indexing.",
    "graphify-out": "Generated Graphify output is excluded before indexing.",
}

ONEDRIVE_ROOT_REASON = (
    "OneDrive account roots are excluded to avoid hydrating cloud-only files; "
    "select a narrower local subfolder instead."
)

MEDIA_EXTENSIONS = {
    ".avif",
    ".bmp",
    ".gif",
    ".ico",
    ".jpeg",
    ".jpg",
    ".mov",
    ".mp3",
    ".mp4",
    ".pdf",
    ".png",
    ".tif",
    ".tiff",
    ".wav",
    ".webm",
    ".webp",
    ".zip",
}

PROJECT_MARKERS = {
    "package.json": "node",
    "pnpm-lock.yaml": "node",
    "yarn.lock": "node",
    "pyproject.toml": "python",
    "setup.py": "python",
    "requirements.txt": "python",
    "Cargo.toml": "rust",
    "go.mod": "go",
    "Dockerfile": "container",
    "docker-compose.yml": "container",
    "README.md": "project",
    "AGENTS.md": "project",
}


# Set for the length of one inspection so the OneDrive check does not list the
# home folder again for every directory it visits.
_ONEDRIVE_ROOT_KEYS: ContextVar[frozenset[str] | None] = ContextVar("onedrive_root_keys", default=None)


class WorkspaceScopeError(ValueError):
    """Raised when a workspace scope request cannot be safely inspected."""


@dataclass
class CountBudget:
    files_remaining: int = 10_000
    dirs_remaining: int = 2_000
    truncated: bool = False


def _entry_kind(path: Path) -> EntryKind:
    if path.is_symlink():
        return "symlink"
    if path.is_dir():
        return "directory"
    if path.is_file():
        return "file"
    return "other"


def _relative_path(path: Path, root: Path) -> str:
    try:
        rel = path.relative_to(root)
    except ValueError:
        return ""
    return "" if str(rel) == "." else rel.as_posix()


def _path_parts(path: Path, root: Path) -> list[str]:
    rel = _relative_path(path, root)
    return [part.lower() for part in rel.split("/") if part]


def _has_workspace_state(parts: list[str]) -> bool:
    return any(left == "workspace" and right == "state" for left, right in zip(parts, parts[1:]))


def _secret_like(name_lower: str, parts: list[str]) -> bool:
    if name_lower.startswith(".env") or name_lower.endswith((".pem", ".key")):
        return True
    rel = "/".join(parts)
    markers = tuple(marker.lower() for marker in _config.SECRET_PATH_MARKERS)
    return any(marker in parts or marker in rel for marker in markers)


def _is_secret_like(path: Path, root: Path) -> bool:
    return _secret_like(path.name.lower(), _path_parts(path, root))


def _exclusion_reasons(path: Path, name: str, kind: EntryKind, parts: list[str]) -> list[str]:
    """The default exclusion rules. `parts` is the lowercased path relative to the scope root."""
    reasons: list[str] = []

    if kind == "symlink":
        reasons.append("Symlinks are excluded from inspection to avoid recursive or surprising paths.")
        return reasons

    if _secret_like(name.lower(), parts):
        reasons.append("Secret-like path detected; presence is reported but contents are never read.")

    if _has_workspace_state(parts):
        reasons.append("Cockpit local state is excluded before indexing.")

    if kind == "directory" and _is_onedrive_account_root(path):
        reasons.append(ONEDRIVE_ROOT_REASON)

    if kind == "directory" and name in EXCLUDED_DIR_REASONS:
        reasons.append(EXCLUDED_DIR_REASONS[name])

    if kind == "file" and name.lower() in LOCKFILE_NAMES:
        reasons.append("Lockfiles are low-signal dependency state and are hidden from default maps.")

    if kind == "file" and path.suffix.lower() in MEDIA_EXTENSIONS:
        reasons.append("Binary or media bulk is excluded unless explicitly included.")

    return reasons


def _basic_exclusion_reasons(path: Path, root: Path) -> list[str]:
    return _exclusion_reasons(path, path.name, _entry_kind(path), _path_parts(path, root))


def _path_is_within(path: Path, parent: Path) -> bool:
    """True when `path` is `parent` or below it, compared as text like pathlib does.

    `Path.relative_to` builds every parent of `path` to compare, which made this
    the main cost of filtering a large graph node by node.
    """
    path_key = os.path.normcase(str(path))
    parent_key = os.path.normcase(str(parent))
    if path_key == parent_key:
        return True
    prefix = parent_key if parent_key.endswith(os.sep) else parent_key + os.sep
    return path_key.startswith(prefix)


def _remove_excluded_include_ancestors(
    excluded_paths: list[str],
    included_paths: list[str],
) -> list[str]:
    """Let explicit included folders win over excluded parent selections."""
    included = [Path(path).expanduser().resolve() for path in included_paths]
    cleaned: list[str] = []
    for raw_excluded in excluded_paths:
        excluded = Path(raw_excluded).expanduser().resolve()
        if any(include != excluded and _path_is_within(include, excluded) for include in included):
            continue
        cleaned.append(str(excluded))
    return cleaned


def _candidate_onedrive_account_roots() -> list[Path]:
    candidates: list[Path] = []
    for name in ("OneDrive", "OneDriveConsumer", "OneDriveCommercial"):
        value = os.environ.get(name)
        if value:
            candidates.append(Path(value))

    try:
        home_path = Path.home().expanduser().resolve()
        candidates.extend(
            child
            for child in home_path.iterdir()
            if child.is_dir() and child.name.lower().startswith("onedrive")
        )
    except Exception:
        pass

    roots: list[Path] = []
    seen: set[str] = set()
    for candidate in candidates:
        try:
            resolved = candidate.expanduser().resolve()
        except Exception:
            continue
        if not resolved.is_dir():
            continue
        key = os.path.normcase(str(resolved))
        if key in seen:
            continue
        seen.add(key)
        roots.append(resolved)
    return roots


def _onedrive_root_keys() -> frozenset[str]:
    cached = _ONEDRIVE_ROOT_KEYS.get()
    if cached is not None:
        return cached
    return frozenset(os.path.normcase(str(root)) for root in _candidate_onedrive_account_roots())


@contextmanager
def _onedrive_roots_listed_once() -> Iterator[None]:
    """List the OneDrive account folders once for a whole pass, not once per path checked."""
    token = _ONEDRIVE_ROOT_KEYS.set(_onedrive_root_keys())
    try:
        yield
    finally:
        _ONEDRIVE_ROOT_KEYS.reset(token)


def _is_plain_absolute(path: Path) -> bool:
    """True when the path can be compared without resolving it first."""
    if not path.is_absolute() or ".." in path.parts:
        return False
    is_junction = getattr(path, "is_junction", None)
    return not path.is_symlink() and not (is_junction and is_junction())


def _is_onedrive_account_root(path: Path) -> bool:
    keys = _onedrive_root_keys()
    if _is_plain_absolute(path):
        return os.path.normcase(str(path)) in keys
    try:
        resolved = path.expanduser().resolve()
    except Exception:
        return False
    return os.path.normcase(str(resolved)) in keys


def _path_matches_default_exclusion(
    path: Path,
    root: Path,
    patterns: list[str] | None = None,
) -> bool:
    rel = _relative_path(path, root).lower()
    parts = _path_parts(path, root)
    name = path.name.lower()

    if _is_onedrive_account_root(path):
        return True
    if any(part in EXCLUDED_DIR_REASONS for part in parts):
        return True
    if any(left == "workspace" and right == "state" for left, right in zip(parts, parts[1:])):
        return True
    if _is_secret_like(path, root):
        return True
    if path.is_file() and name in LOCKFILE_NAMES:
        return True
    if path.suffix.lower() in MEDIA_EXTENSIONS:
        return True
    for pattern in patterns or DEFAULT_EXCLUDE_PATTERNS:
        normalized = pattern.lower().strip()
        if normalized.endswith("/"):
            pattern_name = normalized.strip("/")
            if pattern_name in parts:
                return True
            continue
        if normalized.startswith("*.") and name.endswith(normalized[1:]):
            return True
        if normalized.endswith("*") and name.startswith(normalized[:-1]):
            return True
        if normalized == rel or normalized == name:
            return True
    return False


def _detect_project_type(path: Path) -> str | None:
    if not path.is_dir() or path.is_symlink():
        return None
    if (path / ".git").is_dir():
        return "git-repo"
    for marker, project_type in PROJECT_MARKERS.items():
        if (path / marker).exists():
            return project_type
    return None


def _dir_entry_kind(entry: os.DirEntry) -> EntryKind:
    """Same answer as _entry_kind, using the type the directory listing already returned."""
    try:
        if entry.is_symlink():
            return "symlink"
        if entry.is_dir():
            return "directory"
        if entry.is_file():
            return "file"
    except OSError:
        pass
    return "other"


def _count_tree(path: Path, parts: list[str], budget: CountBudget) -> tuple[int, int]:
    """Count source files and default-ignored paths under an included directory, once."""
    included_count = 0
    excluded_count = 0
    try:
        with os.scandir(path) as entries:
            for entry in entries:
                if budget.files_remaining <= 0 or budget.dirs_remaining <= 0:
                    budget.truncated = True
                    break
                child_included, child_excluded = _count_entry(entry, parts, budget)
                included_count += child_included
                excluded_count += child_excluded
    except OSError:
        budget.truncated = True
    return included_count, excluded_count


def _count_entry(entry: os.DirEntry, parent_parts: list[str], budget: CountBudget) -> tuple[int, int]:
    kind = _dir_entry_kind(entry)
    parts = [*parent_parts, entry.name.lower()]
    if kind == "file":
        budget.files_remaining -= 1
        return (0, 1) if _exclusion_reasons(Path(entry.path), entry.name, kind, parts) else (1, 0)
    if kind != "directory":
        return 0, 0
    budget.dirs_remaining -= 1
    path = Path(entry.path)
    if _exclusion_reasons(path, entry.name, kind, parts):
        return 0, 1
    return _count_tree(path, parts, budget)


def _child_entries(path: Path) -> list[os.DirEntry]:
    try:
        with os.scandir(path) as entries:
            children = list(entries)
    except OSError:
        return []
    return sorted(children, key=lambda entry: (_dir_entry_kind(entry) != "directory", entry.name.lower()))


def _build_node(
    path: Path,
    root: Path,
    *,
    depth: int,
    max_depth: int,
    child_limit: int,
    kind: EntryKind | None = None,
) -> dict:
    kind = kind or _entry_kind(path)
    parts = _path_parts(path, root)
    reasons = _exclusion_reasons(path, path.name, kind, parts)
    project_type = _detect_project_type(path)
    is_root = path == root
    should_stop_at_project = bool(project_type) and not is_root
    skip_count = kind == "directory" and _is_onedrive_account_root(path)
    expand = (
        kind == "directory"
        and not reasons
        and depth < max_depth
        and not should_stop_at_project
    )

    # Each directory is listed once: a row shown in the tree adds up its own
    # children's counts instead of walking their files again.
    budget = CountBudget()
    included_count = 0
    excluded_count = 0
    children: list[dict] = []
    children_truncated = False
    if skip_count:
        budget.truncated = True
    elif kind == "file":
        included_count, excluded_count = (0, 1) if reasons else (1, 0)
    elif kind == "directory" and reasons:
        excluded_count = 1
    elif kind == "directory" and not expand:
        included_count, excluded_count = _count_tree(path, parts, budget)
    elif expand:
        shown = 0
        for entry in _child_entries(path):
            entry_kind = _dir_entry_kind(entry)
            child_parts = [*parts, entry.name.lower()]
            in_tree = entry_kind == "directory" or (
                entry_kind != "other"
                and bool(_exclusion_reasons(Path(entry.path), entry.name, entry_kind, child_parts))
            )
            if in_tree and shown < child_limit:
                shown += 1
                child = _build_node(
                    Path(entry.path),
                    root,
                    depth=depth + 1,
                    max_depth=max_depth,
                    child_limit=child_limit,
                    kind=entry_kind,
                )
                children.append(child)
                included_count += child["estimated_included_count"]
                excluded_count += child["estimated_excluded_count"]
                if child["count_truncated"]:
                    budget.truncated = True
                continue
            if in_tree:
                children_truncated = True
            if budget.files_remaining <= 0 or budget.dirs_remaining <= 0:
                budget.truncated = True
                continue
            child_included, child_excluded = _count_entry(entry, parts, budget)
            included_count += child_included
            excluded_count += child_excluded

    if reasons:
        state: ScopeState = "excluded"
    elif any(child["state"] != "included" for child in children):
        state = "partial"
    else:
        state = "included"

    warnings: list[str] = []
    if skip_count:
        warnings.append("OneDrive account root was not expanded.")
    elif (budget.truncated and not children) or children_truncated:
        warnings.append("Inspection was truncated to keep the summary bounded.")
    if included_count > 1_000:
        warnings.append("Large folder; review scope before rebuilding.")

    return {
        "name": path.name,
        "path": str(path),
        "relative_path": _relative_path(path, root),
        "kind": kind,
        "state": state,
        "project_type": project_type,
        "is_repo": project_type == "git-repo",
        "reasons": reasons,
        "warnings": warnings,
        "estimated_file_count": included_count,
        "estimated_included_count": included_count,
        "estimated_excluded_count": excluded_count,
        "count_truncated": budget.truncated,
        "children": children,
    }


def inspect_workspace_scope(
    root: str | Path,
    *,
    max_depth: int = 3,
    child_limit: int = 250,
) -> dict:
    """Return a safe tree summary for a parent folder without reading file contents."""
    if max_depth < 1:
        raise WorkspaceScopeError("max_depth must be at least 1.")
    if max_depth > 6:
        max_depth = 6

    root_path = Path(root).expanduser().resolve()
    if not root_path.exists():
        raise WorkspaceScopeError(f"Root does not exist: {root_path}")
    if not root_path.is_dir():
        raise WorkspaceScopeError(f"Root is not a directory: {root_path}")

    with _onedrive_roots_listed_once():
        tree = _build_node(root_path, root_path, depth=0, max_depth=max_depth, child_limit=child_limit)
    return {
        "root": {
            "name": root_path.name,
            "path": str(root_path),
            "exists": True,
            "kind": "directory",
            "state": tree["state"],
            "project_type": tree["project_type"],
            "estimated_file_count": tree["estimated_file_count"],
            "estimated_included_count": tree["estimated_included_count"],
            "estimated_excluded_count": tree["estimated_excluded_count"],
        },
        "max_depth": max_depth,
        "exclude_patterns": DEFAULT_EXCLUDE_PATTERNS,
        "tree": tree,
    }


def _normalize_scope_path(value: str, *, root_path: Path, field_name: str) -> str:
    if not value or not value.strip():
        raise WorkspaceScopeError(f"{field_name} contains an empty path.")
    path = Path(value).expanduser().resolve()
    try:
        path.relative_to(root_path)
    except ValueError as exc:
        raise WorkspaceScopeError(f"{field_name} must stay within root: {path}") from exc
    return str(path)


def normalize_workspace_scope_profile(payload: dict) -> dict:
    """Validate and normalize a persisted workspace scope profile."""
    root = payload.get("root")
    if not isinstance(root, str) or not root.strip():
        raise WorkspaceScopeError("root is required.")
    root_path = Path(root).expanduser().resolve()
    if not root_path.exists():
        raise WorkspaceScopeError(f"Root does not exist: {root_path}")
    if not root_path.is_dir():
        raise WorkspaceScopeError(f"Root is not a directory: {root_path}")

    profile_name = payload.get("profile_name")
    if not isinstance(profile_name, str) or not profile_name.strip():
        profile_name = "Workspace Scope"

    included_paths = payload.get("included_paths", [])
    excluded_paths = payload.get("excluded_paths", [])
    if not isinstance(included_paths, list) or not all(isinstance(item, str) for item in included_paths):
        raise WorkspaceScopeError("included_paths must be a list of paths.")
    if not isinstance(excluded_paths, list) or not all(isinstance(item, str) for item in excluded_paths):
        raise WorkspaceScopeError("excluded_paths must be a list of paths.")

    normalized_included = sorted({
        _normalize_scope_path(path, root_path=root_path, field_name="included_paths")
        for path in included_paths
    })
    normalized_excluded = sorted({
        _normalize_scope_path(path, root_path=root_path, field_name="excluded_paths")
        for path in excluded_paths
    })
    normalized_excluded = _remove_excluded_include_ancestors(normalized_excluded, normalized_included)

    exclude_patterns = payload.get("exclude_patterns", DEFAULT_EXCLUDE_PATTERNS)
    if not isinstance(exclude_patterns, list) or not all(isinstance(item, str) for item in exclude_patterns):
        raise WorkspaceScopeError("exclude_patterns must be a list of strings.")
    normalized_exclude_patterns = list(dict.fromkeys(exclude_patterns))

    if not normalized_included:
        raise WorkspaceScopeError("Select at least one included folder before generating a workspace map.")
    for path_text in normalized_included:
        path = Path(path_text)
        if not path.is_dir():
            raise WorkspaceScopeError(f"included_paths must contain directories: {path}")
        if _is_onedrive_account_root(path):
            raise WorkspaceScopeError(f"included_paths cannot include OneDrive account roots: {path}")
        if _path_matches_default_exclusion(path, root_path, normalized_exclude_patterns):
            raise WorkspaceScopeError(f"included_paths cannot include default-ignored paths: {path}")

    signal = payload.get("signal", {})
    if not isinstance(signal, dict):
        raise WorkspaceScopeError("signal must be an object.")
    normalized_signal = {
        **DEFAULT_SIGNAL_SETTINGS,
        **{key: value for key, value in signal.items() if key in DEFAULT_SIGNAL_SETTINGS},
    }
    if normalized_signal["min_visible_signal"] not in {"overview", "important", "evidence", "hidden"}:
        normalized_signal["min_visible_signal"] = DEFAULT_SIGNAL_SETTINGS["min_visible_signal"]

    return {
        "root": str(root_path),
        "profile_name": profile_name.strip(),
        "included_paths": normalized_included,
        "excluded_paths": normalized_excluded,
        "exclude_patterns": normalized_exclude_patterns,
        "signal": normalized_signal,
    }


def load_workspace_scope_profile(path: Path | str) -> dict | None:
    """Load a saved workspace scope profile, returning None for empty state."""
    profile_path = Path(path)
    if not profile_path.exists():
        return None
    try:
        payload = json.loads(profile_path.read_text())
    except Exception as exc:
        raise WorkspaceScopeError(f"Saved workspace scope is invalid JSON: {profile_path}") from exc
    if not isinstance(payload, dict):
        raise WorkspaceScopeError("Saved workspace scope must be an object.")
    return normalize_workspace_scope_profile(payload)


def save_workspace_scope_profile(path: Path | str, payload: dict, write_json_atomic) -> dict:
    """Persist a normalized workspace scope profile through the provided writer."""
    normalized = normalize_workspace_scope_profile(payload)
    write_json_atomic(Path(path), normalized)
    return normalized


def workspace_scope_scan_roots(profile: Mapping) -> list[Path]:
    """Return de-duplicated scan roots from a saved workspace scope profile."""
    root = Path(str(profile["root"])).expanduser().resolve()
    excluded_paths = [
        Path(str(path)).expanduser().resolve()
        for path in profile.get("excluded_paths", [])
    ]
    exclude_patterns = [
        str(pattern)
        for pattern in profile.get("exclude_patterns", DEFAULT_EXCLUDE_PATTERNS)
        if isinstance(pattern, str)
    ]
    included = profile.get("included_paths") or []
    candidates: list[Path] = []
    for raw in included:
        path = Path(str(raw)).expanduser().resolve()
        if not path.is_dir():
            continue
        if not _path_is_within(path, root):
            continue
        effective_excluded = [
            excluded
            for excluded in excluded_paths
            if not (path != excluded and _path_is_within(path, excluded))
        ]
        if any(path == excluded or _path_is_within(path, excluded) for excluded in effective_excluded):
            continue
        if _path_matches_default_exclusion(path, root, exclude_patterns):
            continue
        candidates.append(path)

    deduped = sorted(set(candidates), key=lambda item: (len(item.parts), str(item)))
    scan_roots: list[Path] = []
    for candidate in deduped:
        if any(candidate != existing and _path_is_within(candidate, existing) for existing in scan_roots):
            continue
        scan_roots.append(candidate)
    return scan_roots


def _resolve_node_source_path(node: Mapping, scan_root: Path) -> Path | None:
    for key in ("source_file", "file_path", "path"):
        value = node.get(key)
        if not isinstance(value, str) or not value.strip():
            continue
        raw_path = Path(value).expanduser()
        try:
            return raw_path.resolve() if raw_path.is_absolute() else (scan_root / raw_path).resolve()
        except Exception:
            return None
    return None


def _node_source_text(node: Mapping, source_path: Path | None, scan_root: Path) -> str:
    if source_path is not None:
        try:
            return source_path.relative_to(scan_root).as_posix()
        except ValueError:
            return source_path.as_posix()
    for key in ("source_file", "file_path", "path"):
        value = node.get(key)
        if isinstance(value, str) and value.strip():
            return value.replace("\\", "/")
    return ""


def _node_type(node: Mapping) -> str:
    return str(node.get("file_type") or node.get("type") or "").strip().lower()


def _metadata_text(node: Mapping, key: str) -> str:
    metadata = node.get("metadata")
    if not isinstance(metadata, Mapping):
        return ""
    value = metadata.get(key)
    return str(value or "").strip().lower()


def _has_any_marker(parts: list[str], markers: set[str]) -> bool:
    return any(part in markers for part in parts)


def _stem_has_any_marker(stem: str, markers: set[str]) -> bool:
    tokens = {token for token in stem.replace("_", "-").split("-") if token}
    return bool(tokens & markers)


def _is_type_declaration(name: str) -> bool:
    return name.endswith(".d.ts") or name.endswith(".d.mts") or name.endswith(".d.cts")


def _source_stem(name: str) -> str:
    for suffix in (".d.ts", ".d.mts", ".d.cts"):
        if name.endswith(suffix):
            return name[: -len(suffix)]
    return name.rsplit(".", 1)[0] if "." in name else name


def _is_dependency_type_declaration(name: str, parts: list[str]) -> bool:
    if not _is_type_declaration(name):
        return False
    return (
        "node_modules" in parts
        or ".pnpm" in parts
        or "@types" in parts
        or any(part.startswith("@types+") for part in parts)
    )


def _is_workspace_type_contract(name: str, stem: str, parts: list[str]) -> bool:
    if not _is_type_declaration(name):
        return False
    contract_markers = {
        "api",
        "contract",
        "contracts",
        "interface",
        "interfaces",
        "public",
        "schema",
        "schemas",
        "sdk",
    }
    return _has_any_marker(parts, contract_markers) or _stem_has_any_marker(stem, contract_markers)


def _is_high_signal_test(stem: str, parts: list[str]) -> bool:
    if not _has_any_marker(parts, {"test", "tests", "__tests__"}):
        return False
    return _has_any_marker(parts, HIGH_SIGNAL_TEST_MARKERS) or _stem_has_any_marker(stem, HIGH_SIGNAL_TEST_MARKERS)


def classify_file_importance(
    node: Mapping,
    *,
    degree: int = 0,
    source_path: Path | None = None,
    scan_root: Path | None = None,
) -> tuple[ImportanceTier, str]:
    """Classify a graph node by decision/knowledge value.

    The heuristic is intentionally conservative: known source-of-truth files
    and cross-project boundaries stay visible, ordinary implementation becomes
    evidence, and common generated/dependency/fixture noise is opt-in only.
    """
    root = scan_root or (source_path.parent if source_path else Path.cwd())
    source_text = _node_source_text(node, source_path, root).lower()
    parts = [part for part in source_text.split("/") if part]
    name = parts[-1] if parts else ""
    stem = _source_stem(name)
    node_type = _node_type(node)
    kind = _metadata_text(node, "kind")
    source = str(node.get("source") or node.get("origin") or "").strip().lower()

    if name in GENERATED_TYPE_FILENAMES:
        return "hidden", "generated type shim"
    if _is_dependency_type_declaration(name, parts):
        return "hidden", "dependency type declaration"
    if name in LOCKFILE_NAMES:
        return "hidden", "lockfile"
    if name == "__init__.py":
        return "hidden", "package marker"
    if any(marker in parts for marker in LOW_SIGNAL_PATH_MARKERS):
        return "hidden", "fixture or mock evidence"
    if "generated" in parts or "generated" in kind:
        return "hidden", "generated source"
    if _is_workspace_type_contract(name, stem, parts):
        return "interface", "workspace-owned type contract"
    if _is_type_declaration(name):
        return "hidden", "ambient type declaration"

    if source and source not in {"local", "graphify"}:
        return "important", "connector workspace item"
    if name in SOURCE_OF_TRUTH_NAMES:
        return "anchor", "source-of-truth file"
    if name in CONFIG_BOUNDARY_NAMES:
        return "anchor", "configuration boundary"
    if node_type == "rationale":
        return "anchor", "decision context"
    if node_type == "document":
        if any(marker in parts for marker in {"docs", "policy", "standards", "architecture", "adr", "adrs"}):
            return "anchor", "governance or architecture document"
        return "evidence", "supporting document"
    if _has_any_marker(parts, INTERFACE_PATH_MARKERS) or _stem_has_any_marker(stem, INTERFACE_PATH_MARKERS):
        return "interface", "public API or data boundary"
    if name in ENTRYPOINT_NAMES or stem.startswith("main-"):
        return "important", "runtime entry point"
    if _is_high_signal_test(stem, parts):
        return "important", "high-signal test"
    if _has_any_marker(parts, IMPORTANT_PATH_MARKERS) or _stem_has_any_marker(stem, IMPORTANT_PATH_MARKERS):
        return "important", "important path role"
    if degree >= 20:
        return "important", "high graph degree"
    if degree >= 6:
        return "important", "connected implementation node"
    return "evidence", "supporting evidence"


def _signal_tier_from_importance(importance: ImportanceTier, *, degree: int = 0) -> SignalTier:
    if importance == "excluded":
        return "excluded"
    if importance == "hidden":
        return "hidden"
    if importance == "evidence":
        return "evidence"
    if degree >= 20:
        return "overview"
    return "important"


def classify_signal_tier(
    node: Mapping,
    *,
    degree: int = 0,
    source_path: Path | None = None,
    scan_root: Path | None = None,
) -> tuple[SignalTier, str]:
    """Classify a graph node for default map visibility."""
    importance, reason = classify_file_importance(
        node,
        degree=degree,
        source_path=source_path,
        scan_root=scan_root,
    )
    return _signal_tier_from_importance(importance, degree=degree), reason


def signal_counts(nodes: list[Mapping]) -> dict[str, int]:
    """Return stable signal tier counts for API metadata."""
    counts = {tier: 0 for tier in ("overview", "important", "evidence", "hidden", "excluded")}
    for node in nodes:
        tier = str(node.get("signal_tier") or "evidence")
        if tier not in counts:
            tier = "evidence"
        counts[tier] += 1
    return counts


def importance_counts(nodes: list[Mapping]) -> dict[str, int]:
    """Return stable file-importance counts for API metadata."""
    counts = {tier: 0 for tier in ("anchor", "interface", "important", "evidence", "hidden", "excluded")}
    for node in nodes:
        tier = str(node.get("importance_tier") or "evidence")
        if tier not in counts:
            tier = "evidence"
        counts[tier] += 1
    return counts


def is_visible_signal_node(node: Mapping, *, include_low_signal: bool = False) -> bool:
    """Return whether a node should appear on default Map surfaces."""
    tier = str(node.get("signal_tier") or "evidence")
    if include_low_signal:
        return tier != "excluded"
    return tier in VISIBLE_SIGNAL_TIERS


def is_visible_knowledge_node(node: Mapping) -> bool:
    """Return whether a node belongs on the workspace-knowledge lens."""
    tier = str(node.get("importance_tier") or "evidence")
    return tier in VISIBLE_KNOWLEDGE_TIERS


def apply_signal_tiers_to_graph(graph: Mapping, *, scan_root: Path | None = None) -> dict:
    """Return a graph whose nodes include explicit signal and importance metadata."""
    links = [link for link in graph.get("links", []) if isinstance(link, Mapping)]
    degree: Counter[str] = Counter()
    for link in links:
        source = str(link.get("source") or "")
        target = str(link.get("target") or "")
        if source:
            degree[source] += 1
        if target:
            degree[target] += 1

    nodes: list[dict] = []
    for raw_node in graph.get("nodes", []):
        if not isinstance(raw_node, Mapping):
            continue
        node = dict(raw_node)
        node_id = str(node.get("id") or "")
        existing_importance = str(node.get("importance_tier") or "")
        existing_signal = str(node.get("signal_tier") or "")
        if (
            scan_root is None
            and existing_importance in IMPORTANCE_TIERS
            and existing_signal in SIGNAL_TIERS
        ):
            node.setdefault("importance_reason", node.get("signal_reason") or "preclassified graph metadata")
            node.setdefault("signal_reason", node.get("importance_reason") or "preclassified graph metadata")
            nodes.append(node)
            continue
        source_path = _resolve_node_source_path(node, scan_root) if scan_root else None
        importance, reason = classify_file_importance(
            node,
            degree=degree[node_id],
            source_path=source_path,
            scan_root=scan_root,
        )
        node["importance_tier"] = importance
        node["importance_reason"] = reason
        node["signal_tier"] = _signal_tier_from_importance(importance, degree=degree[node_id])
        node["signal_reason"] = reason
        nodes.append(node)

    result = {
        key: value
        for key, value in dict(graph).items()
        if key not in {"nodes", "links", "edges"}
    }
    result["nodes"] = nodes
    result["links"] = [dict(link) for link in links]
    return result


def _node_scope_metadata(profile: Mapping, scan_root: Path) -> dict:
    return {
        "scope_profile": str(profile.get("profile_name") or "Workspace Scope"),
        "source_root": str(scan_root),
        "source_root_name": scan_root.name,
        "repo_project_name": scan_root.name,
    }


def filter_workspace_scope_graph(graph: Mapping, profile: Mapping, scan_root: Path) -> tuple[dict, dict]:
    """Remove nodes outside a saved scope and annotate kept nodes with scope metadata."""
    root = Path(str(profile["root"])).expanduser().resolve()
    scan_root = Path(scan_root).expanduser().resolve()
    excluded_paths = [
        Path(str(path)).expanduser().resolve()
        for path in profile.get("excluded_paths", [])
    ]
    excluded_paths = [
        excluded
        for excluded in excluded_paths
        if not (scan_root != excluded and _path_is_within(scan_root, excluded))
    ]
    exclude_patterns = [
        str(pattern)
        for pattern in profile.get("exclude_patterns", DEFAULT_EXCLUDE_PATTERNS)
        if isinstance(pattern, str)
    ]
    kept_nodes: list[dict] = []
    kept_ids: set[str] = set()
    removed_count = 0
    metadata = _node_scope_metadata(profile, scan_root)
    degree: Counter[str] = Counter()
    for raw_link in graph.get("links", []):
        if not isinstance(raw_link, Mapping):
            continue
        source = str(raw_link.get("source") or "")
        target = str(raw_link.get("target") or "")
        if source:
            degree[source] += 1
        if target:
            degree[target] += 1

    with _onedrive_roots_listed_once():
        for raw_node in graph.get("nodes", []):
            if not isinstance(raw_node, Mapping):
                removed_count += 1
                continue
            node_id = str(raw_node.get("id") or "")
            source_path = _resolve_node_source_path(raw_node, scan_root)
            excluded = False
            if source_path is not None:
                if not _path_is_within(source_path, root) or not _path_is_within(source_path, scan_root):
                    excluded = True
                if any(source_path == excluded_path or _path_is_within(source_path, excluded_path) for excluded_path in excluded_paths):
                    excluded = True
                if _path_matches_default_exclusion(source_path, root, exclude_patterns):
                    excluded = True
            if excluded or not node_id:
                removed_count += 1
                continue
            kept = dict(raw_node)
            for key, value in metadata.items():
                kept.setdefault(key, value)
            importance, reason = classify_file_importance(
                kept,
                degree=degree[node_id],
                source_path=source_path,
                scan_root=scan_root,
            )
            kept["importance_tier"] = importance
            kept["importance_reason"] = reason
            kept["signal_tier"] = _signal_tier_from_importance(importance, degree=degree[node_id])
            kept["signal_reason"] = reason
            kept_nodes.append(kept)
            kept_ids.add(node_id)

    kept_links = []
    for raw_link in graph.get("links", []):
        if not isinstance(raw_link, Mapping):
            continue
        if str(raw_link.get("source") or "") in kept_ids and str(raw_link.get("target") or "") in kept_ids:
            kept_links.append(dict(raw_link))

    filtered = {
        key: value
        for key, value in dict(graph).items()
        if key not in {"nodes", "links", "edges"}
    }
    filtered["nodes"] = kept_nodes
    filtered["links"] = kept_links
    stats = {
        "removed_node_count": removed_count,
        "kept_node_count": len(kept_nodes),
        "kept_link_count": len(kept_links),
        "signal_counts": signal_counts(kept_nodes),
        "importance_counts": importance_counts(kept_nodes),
    }
    return filtered, stats
