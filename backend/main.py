"""Graphify Workspace Cockpit — backend API."""

from __future__ import annotations

import json
import fnmatch
import os
import re
import uuid
from collections import Counter, defaultdict
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Iterable, Literal, Mapping, Optional

import dataclasses
import hashlib

from fastapi import File, HTTPException, Query, Request, UploadFile
from fastapi.responses import JSONResponse, Response, StreamingResponse
from pydantic import BaseModel, Field
from slowapi.errors import RateLimitExceeded

try:
    from backend import config as _config
    from backend.app import create_app
    from backend.auth import APIKeyMiddleware
    from backend.graph_schema import GraphValidationError, count_links, normalize_graph
    from backend.map_decision_overlay import (
        build_decision_overlay_context,
        decision_overlay_for_terms,
        overlay_add_term,
        overlay_terms_for_node,
    )
    from backend.routes import ask as _ask_routes
    from backend.routes import chat as _chat_routes
    from backend.routes import cluster_selection as _cluster_selection_routes
    from backend.routes import connectors as _connector_routes
    from backend.routes import decisions as _decision_routes
    from backend.routes import findings as _findings_routes
    from backend.routes import graph_query as _graph_query_routes
    from backend.routes import map_space as _map_space_routes
    from backend.routes import project_pairs as _project_pairs_routes
    from backend.routes import waste as _waste_routes
    from backend.routes import suggestions as _suggestion_routes
    from backend.routes import progress as _progress_routes
    from backend.services import elsewhere as _elsewhere
    from backend.services import evidence_graph as _evidence
    from backend.services import map_about as _map_about_service
    from backend.services import findings as _findings_store
    from backend.services import map_refresh as _map_refresh
    from backend.services import map_space as _map_space_service
    from backend.services import overlap_layer as _overlap_layer
    from backend.services import overlap_families as _overlap_families
    from backend.services import project_pairs as _project_pairs
    from backend.services import lookup_query as _lookup_query
    from backend.services import semantic_findings as _semantic_findings
    from backend.services import lookup_tools as _lookup_tools
    from backend.services import working_copy_report as _copy_report
    from backend.services import waste as _waste
    from backend.services import suggestions as _suggestions
    from backend.services import progress as _progress
    from backend.services.outside_connections import outside_connections as _outside_connections
    from backend.routes import runtime as _runtime_routes
    from backend.routes import workspace_scope as _workspace_scope_routes
    from backend.services.graphify_service import (
        GRAPHIFY_MISSING,
        GRAPHIFY_TIMEOUT,
        GraphifyServiceError,
        get_graphify_status,
        run_graphify_extract,
        run_graphify_update,
    )
    from backend.state_store import write_json_atomic
    from backend.storage_status import StorageStatusProvider, safe_error_message
    from backend.workspace_scope import (
        DEFAULT_EXCLUDE_PATTERNS,
        WorkspaceScopeError,
        apply_signal_tiers_to_graph,
        filter_workspace_scope_graph,
        importance_counts,
        is_visible_knowledge_node,
        is_visible_signal_node,
        load_workspace_scope_profile,
        signal_counts,
        workspace_scope_scan_roots,
    )
except ModuleNotFoundError:
    import config as _config
    from app import create_app
    from auth import APIKeyMiddleware
    from graph_schema import GraphValidationError, count_links, normalize_graph
    from map_decision_overlay import (
        build_decision_overlay_context,
        decision_overlay_for_terms,
        overlay_add_term,
        overlay_terms_for_node,
    )
    from routes import ask as _ask_routes
    from routes import chat as _chat_routes
    from routes import cluster_selection as _cluster_selection_routes
    from routes import connectors as _connector_routes
    from routes import decisions as _decision_routes
    from routes import findings as _findings_routes
    from routes import graph_query as _graph_query_routes
    from routes import map_space as _map_space_routes
    from routes import project_pairs as _project_pairs_routes
    from routes import waste as _waste_routes
    from routes import suggestions as _suggestion_routes
    from routes import progress as _progress_routes
    from services import elsewhere as _elsewhere
    from services import evidence_graph as _evidence
    from services import map_about as _map_about_service
    from services import findings as _findings_store
    from services import map_refresh as _map_refresh
    from services import map_space as _map_space_service
    from services import overlap_layer as _overlap_layer
    from services import overlap_families as _overlap_families
    from services import project_pairs as _project_pairs
    from services import lookup_query as _lookup_query
    from services import semantic_findings as _semantic_findings
    from services import lookup_tools as _lookup_tools
    from services import working_copy_report as _copy_report
    from services import waste as _waste
    from services import suggestions as _suggestions
    from services import progress as _progress
    from services.outside_connections import outside_connections as _outside_connections
    from routes import runtime as _runtime_routes
    from routes import workspace_scope as _workspace_scope_routes
    from services.graphify_service import (
        GRAPHIFY_MISSING,
        GRAPHIFY_TIMEOUT,
        GraphifyServiceError,
        get_graphify_status,
        run_graphify_extract,
        run_graphify_update,
    )
    from state_store import write_json_atomic
    from storage_status import StorageStatusProvider, safe_error_message
    from workspace_scope import (
        DEFAULT_EXCLUDE_PATTERNS,
        WorkspaceScopeError,
        apply_signal_tiers_to_graph,
        filter_workspace_scope_graph,
        importance_counts,
        is_visible_knowledge_node,
        is_visible_signal_node,
        load_workspace_scope_profile,
        signal_counts,
        workspace_scope_scan_roots,
    )

AskDeps = _ask_routes.AskDeps
AskRequest = _ask_routes.AskRequest
AskResponse = _ask_routes.AskResponse
Mode = _ask_routes.Mode
create_ask_router = _ask_routes.create_ask_router

ChatConfigBody = _chat_routes.ChatConfigBody
ChatDeps = _chat_routes.ChatDeps
_ChatMsgModel = _chat_routes.ChatMsgModel
ChatRequest = _chat_routes.ChatRequest
create_chat_router = _chat_routes.create_chat_router

ClusterSelectionBody = _cluster_selection_routes.ClusterSelectionBody
ClusterSelectionDeps = _cluster_selection_routes.ClusterSelectionDeps
create_cluster_selection_router = _cluster_selection_routes.create_cluster_selection_router

CONNECTOR_CONFIG_PATH = _connector_routes.CONNECTOR_CONFIG_PATH
SYNC_LOCK = _connector_routes.SYNC_LOCK
SYNC_STATUS = _connector_routes.SYNC_STATUS
ConnectorDeps = _connector_routes.ConnectorDeps
_route_connector_status_path = _connector_routes.connector_status_path
_route_connector_sync_status = _connector_routes.connector_sync_status
create_connectors_router = _connector_routes.create_connectors_router
is_microsoft_authenticated = _connector_routes.is_microsoft_authenticated
_route_list_connectors = _connector_routes.list_connectors
_route_load_connector_config = _connector_routes.load_connector_config
_route_load_sync_status = _connector_routes.load_sync_status
_route_poll_microsoft_auth = _connector_routes.poll_microsoft_auth
_route_revoke_connector_auth = _connector_routes.revoke_connector_auth
_route_run_connector_sync = _connector_routes.run_connector_sync
_route_save_sync_status = _connector_routes.save_sync_status
_route_start_microsoft_auth = _connector_routes.start_microsoft_auth
_route_sync_connector = _connector_routes.sync_connector

CreateDecisionRequest = _decision_routes.CreateDecisionRequest
DecisionClassification = _decision_routes.DecisionClassification
DecisionDeps = _decision_routes.DecisionDeps
PatchDecisionRequest = _decision_routes.PatchDecisionRequest
create_decision_record = _decision_routes.create_decision_record
create_decisions_router = _decision_routes.create_decisions_router
list_decisions_response = _decision_routes.list_decisions_response
_route_load_decisions = _decision_routes.load_decisions
patch_decision_record = _decision_routes.patch_decision_record
_route_save_decisions = _decision_routes.save_decisions
_route_upsert_decision = _decision_routes.upsert_decision

RuntimeDeps = _runtime_routes.RuntimeDeps
_route_active_graph_readiness = _runtime_routes.active_graph_readiness
build_health = _runtime_routes.build_health
build_runtime_status = _runtime_routes.build_runtime_status
_route_connector_readiness = _runtime_routes.connector_readiness
create_runtime_router = _runtime_routes.create_runtime_router
runtime_action = _runtime_routes.runtime_action
runtime_warning = _runtime_routes.runtime_warning

WorkspaceScopeDeps = _workspace_scope_routes.WorkspaceScopeDeps
create_workspace_scope_router = _workspace_scope_routes.create_workspace_scope_router
inspect_workspace_scope = _workspace_scope_routes.inspect_workspace_scope

_STATE_DIR_ENV = _config.STATE_DIR_ENV
WORKSPACE_STATE = _config.WORKSPACE_STATE
SESSIONS_DIR = _config.SESSIONS_DIR
SETTINGS_FILE = _config.SETTINGS_FILE
DECISIONS_FILE = _config.DECISIONS_FILE
GRAPHS_DIR = _config.GRAPHS_DIR
GRAPH_BUILDS_DIR = _config.GRAPH_BUILDS_DIR
DEVICES_FILE = _config.DEVICES_FILE
CONNECTORS_DIR = _config.CONNECTORS_DIR
CLUSTER_SELECTION_FILE = _config.CLUSTER_SELECTION_FILE
CHAT_CONFIG_FILE = _config.CHAT_CONFIG_FILE
CHAT_SESSIONS_DIR = _config.CHAT_SESSIONS_DIR
LOOKUP_INDEX_FILE = _config.LOOKUP_INDEX_FILE
SCAN_DIRS_FILE = _config.SCAN_DIRS_FILE
WORKSPACE_SCOPE_FILE = _config.WORKSPACE_SCOPE_FILE
OVERLAP_STATUS_FILE = _config.OVERLAP_STATUS_FILE
PROJECT_PAIRS_FILE = _config.PROJECT_PAIRS_FILE
OUTSIDE_CONNECTIONS_FILE = _config.OUTSIDE_CONNECTIONS_FILE
ELSEWHERE_CHECK_FILE = _config.ELSEWHERE_CHECK_FILE
WASTE_CHECK_FILE = _config.WASTE_CHECK_FILE
WASTE_CHOICES_FILE = _config.WASTE_CHOICES_FILE
SUGGESTIONS_FILE = _config.SUGGESTIONS_FILE
PROGRESS_FILE = _config.PROGRESS_FILE
AGENT_RUNS_DIR = _config.AGENT_RUNS_DIR
MAP_LAYOUT_FILE = _config.MAP_LAYOUT_FILE
_CHAT_DEFAULT_SYSTEM_PROMPT = _config.CHAT_DEFAULT_SYSTEM_PROMPT
_USERS_FILE = _config.USERS_FILE

_DEMO_GRAPH = _config.DEMO_GRAPH
DEFAULT_GRAPH = _config.DEFAULT_GRAPH
API_KEY = _config.API_KEY
GRAPH_UPLOAD_MAX_BYTES = _config.GRAPH_UPLOAD_MAX_BYTES

STORAGE_BACKEND = _config.STORAGE_BACKEND  # "file" | "supabase"

# Supabase client — initialised only when STORAGE_BACKEND=supabase
_supabase_client = None
if STORAGE_BACKEND == "supabase":
    _supabase_url = os.environ.get("SUPABASE_URL", "")
    _supabase_key = os.environ.get("SUPABASE_KEY", "")
    if not _supabase_url or not _supabase_key:
        raise RuntimeError("STORAGE_BACKEND=supabase requires SUPABASE_URL and SUPABASE_KEY env vars.")
    try:
        from supabase import create_client as _create_supabase_client
        _supabase_client = _create_supabase_client(_supabase_url, _supabase_key)
    except ImportError as _e:
        raise RuntimeError(f"STORAGE_BACKEND=supabase requires the 'supabase' package: {_e}")

SUPABASE_SCHEMA_MIGRATION = "db/migrations/002_recommendation_action_plans.sql"
SUPABASE_SCHEMA_REQUIRED_COLUMNS: dict[str, tuple[str, ...]] = {
    "recommendations": ("action_plan", "overlap", "overlap_dossier", "context"),
    "actions": ("action_plan",),
}
_supabase_schema_status_cache: dict | None = None
_storage_status_provider = StorageStatusProvider(
    backend_getter=lambda: STORAGE_BACKEND,
    client_getter=lambda: _supabase_client,
    required_migration=SUPABASE_SCHEMA_MIGRATION,
    required_columns=SUPABASE_SCHEMA_REQUIRED_COLUMNS,
)


def _safe_error_message(exc: Exception) -> str:
    return safe_error_message(exc)


def _check_supabase_schema() -> dict:
    """Verify the optional Supabase columns required by current app records."""
    return _storage_status_provider.check_schema()


def _storage_status(force_check: bool = False) -> dict:
    global _supabase_schema_status_cache
    if STORAGE_BACKEND != "supabase":
        return _check_supabase_schema()
    if force_check or _supabase_schema_status_cache is None:
        _supabase_schema_status_cache = _check_supabase_schema()
    return _supabase_schema_status_cache

# In-memory cache — loaded once per server lifetime
_graph_cache: dict | None = None
_summary_cache: dict[str, dict] = {}

_REPO_ROOT = _config.REPO_ROOT
_SECRET_PATH_MARKERS = _config.SECRET_PATH_MARKERS


async def _rate_limit_handler(request: Request, exc: RateLimitExceeded) -> JSONResponse:
    return JSONResponse(
        {"error": "rate_limit_exceeded", "detail": str(exc.detail)},
        status_code=429,
        headers={"Retry-After": "60"},
    )


def _prune_sessions(max_count: int = 50) -> None:
    if not SESSIONS_DIR.exists():
        return
    files = sorted(SESSIONS_DIR.glob("*.json"), key=lambda f: f.stat().st_mtime, reverse=True)
    for f in files[max_count:]:
        try:
            f.unlink()
        except Exception:
            pass


def _prune_chat_sessions(max_count: int = 50) -> None:
    if not CHAT_SESSIONS_DIR.exists():
        return
    files = sorted(CHAT_SESSIONS_DIR.glob("*.json"), key=lambda f: f.stat().st_mtime, reverse=True)
    for f in files[max_count:]:
        try:
            f.unlink()
        except Exception:
            pass


def _load_chat_config() -> dict:
    if CHAT_CONFIG_FILE.exists():
        try:
            return json.loads(CHAT_CONFIG_FILE.read_text())
        except Exception:
            pass
    return {"system_prompt": _CHAT_DEFAULT_SYSTEM_PROMPT, "model": RECOMMEND_MODEL_DEFAULT}


# Rebuild graph state
_REBUILD_STATUS: dict = {"status": "idle", "last_run": None}



def _resolve_user(api_key: str) -> str:
    """Map an API key to a human-readable user name via config/users.json.
    Falls back to 'adam' (single-user default) when no mapping exists."""
    if not api_key:
        return "local"
    if _USERS_FILE.exists():
        try:
            users = json.loads(_USERS_FILE.read_text())
            if api_key in users:
                return users[api_key]
        except Exception:
            pass
    return "adam"


def _etag(data: list | dict) -> str:
    payload = json.dumps(data, sort_keys=True, default=str)
    return '"' + hashlib.md5(payload.encode()).hexdigest() + '"'


def _track_device(user_id: str) -> None:
    """Record this user's last-seen timestamp in devices.json (best-effort)."""
    try:
        devices: dict = {}
        if DEVICES_FILE.exists():
            try:
                devices = json.loads(DEVICES_FILE.read_text())
            except Exception:
                pass
        devices[user_id] = datetime.now(tz=timezone.utc).isoformat()
        write_json_atomic(DEVICES_FILE, devices)
    except Exception:
        pass


@asynccontextmanager
async def _lifespan(_app):
    _prune_sessions()
    _prune_chat_sessions()
    yield


app, _limiter = create_app(
    title="Graphify Workspace Cockpit",
    version="0.1.0",
    cors_origins=_config.CORS_ORIGINS,
    api_key_middleware_cls=APIKeyMiddleware,
    api_key_getter=lambda: API_KEY,
    resolve_user=_resolve_user,
    rate_limit_handler=_rate_limit_handler,
    lifespan=_lifespan,
)


def _load_graph() -> dict:
    global _graph_cache
    if _graph_cache is None:
        path = _graph_path()
        if not path:
            raise FileNotFoundError("No workspace graph has been generated or uploaded yet.")
        graph_file = Path(path)
        if not graph_file.is_file():
            raise FileNotFoundError(path)
        with open(graph_file) as f:
            _graph_cache = normalize_graph(json.load(f))
    return _graph_cache


def _graph_path() -> str:
    if SETTINGS_FILE.exists():
        try:
            s = json.loads(SETTINGS_FILE.read_text())
            graph_path = str(s.get("graph_path") or "").strip()
            return graph_path or DEFAULT_GRAPH
        except Exception:
            pass
    return DEFAULT_GRAPH


def _load_settings_dict() -> dict:
    if SETTINGS_FILE.exists():
        try:
            settings = json.loads(SETTINGS_FILE.read_text())
            if isinstance(settings, dict):
                return settings
        except Exception:
            pass
    return {}


def _graph_fingerprint(graph: dict) -> str:
    h = hashlib.sha256()
    nodes = sorted(graph.get("nodes", []), key=lambda n: str(n.get("id", "")))
    for node in nodes:
        h.update(str(node.get("id", "")).encode())
        h.update(b"\0")
        h.update(str(node.get("label", "")).encode())
        h.update(b"\0")
        h.update(str(node.get("source_file", "")).encode())
        h.update(b"\0")
        h.update(str(node.get("source_root_name", "")).encode())
        h.update(b"\n")
    h.update(b"links\n")
    links = sorted(
        graph.get("links", []),
        key=lambda link: (
            str(link.get("source", "")),
            str(link.get("target", "")),
            str(link.get("relation", "")),
        ),
    )
    for link in links:
        h.update(str(link.get("source", "")).encode())
        h.update(b"\0")
        h.update(str(link.get("target", "")).encode())
        h.update(b"\0")
        h.update(str(link.get("relation", "")).encode())
        h.update(b"\n")
    return h.hexdigest()


def _activate_rebuild_graph(path: Path) -> None:
    settings = _load_settings_dict()
    settings["graph_path"] = str(path)
    write_json_atomic(SETTINGS_FILE, settings)


def _load_saved_workspace_scope() -> dict | None:
    try:
        return load_workspace_scope_profile(WORKSPACE_SCOPE_FILE)
    except WorkspaceScopeError:
        return None


def _configured_source_roots() -> list[Path]:
    roots = [_REPO_ROOT]
    profile = _load_saved_workspace_scope()
    if profile is not None:
        scoped_roots = workspace_scope_scan_roots(profile) or [Path(profile["root"])]
        for root in scoped_roots:
            if root not in roots:
                roots.append(root)
        return roots

    for raw in _load_scan_dirs():
        try:
            root = Path(raw).expanduser().resolve()
        except Exception:
            continue
        if root not in roots:
            roots.append(root)
    return roots


def _workspace_scope_removed_node_count(graph: dict) -> int:
    meta = graph.get("_meta")
    if not isinstance(meta, dict):
        return 0
    scope = meta.get("workspace_scope")
    if not isinstance(scope, dict):
        return 0
    try:
        return max(0, int(scope.get("removed_node_count", 0)))
    except (TypeError, ValueError):
        return 0


def _workspace_scope_summary_metadata(graph: dict) -> dict | None:
    meta = graph.get("_meta")
    if not isinstance(meta, dict):
        return None
    scope = meta.get("workspace_scope")
    if not isinstance(scope, dict):
        return None
    return {
        "profile_name": scope.get("profile_name") or "Workspace Scope",
        "root": scope.get("root") or "",
        "included_paths": list(scope.get("included_paths") or []),
        "excluded_paths": list(scope.get("excluded_paths") or []),
        "scanned_root_count": scope.get("scanned_root_count") or 0,
        "removed_node_count": scope.get("removed_node_count") or 0,
        "generated_at": scope.get("generated_at"),
    }


def _safe_graph_upload_name(filename: str | None) -> str:
    raw_name = (filename or "").strip()
    name = Path(raw_name).name
    if not raw_name or name in {"", ".", ".."}:
        raise HTTPException(status_code=400, detail="Graph filename is required.")
    if name != raw_name or "\\" in raw_name:
        raise HTTPException(
            status_code=400,
            detail="Graph filename must not include path separators.",
        )
    if Path(name).suffix.lower() != ".json":
        raise HTTPException(status_code=400, detail="Graph upload must be a .json file.")
    return name




# ---------------------------------------------------------------------------
# Cluster selection helpers (Chunk Sixteen)
# ---------------------------------------------------------------------------

def _load_cluster_selection() -> dict:
    if CLUSTER_SELECTION_FILE.exists():
        try:
            return json.loads(CLUSTER_SELECTION_FILE.read_text())
        except Exception:
            pass
    return {"sources": ["local", "sharepoint", "onenote"], "clusters": None}


def _save_cluster_selection(sel: dict) -> None:
    write_json_atomic(CLUSTER_SELECTION_FILE, sel)


def _node_source_parts(node: dict) -> list[str]:
    source_file = str(
        node.get("source_file") or node.get("file_path") or node.get("path") or ""
    ).replace("\\", "/")
    return [part for part in source_file.split("/") if part]


def _node_relative_source_parts(node: dict) -> list[str]:
    source_file = str(
        node.get("source_file") or node.get("file_path") or node.get("path") or ""
    ).replace("\\", "/")
    source_root = str(node.get("source_root") or "").strip().replace("\\", "/")
    if source_file and source_root and source_file.startswith(source_root.rstrip("/") + "/"):
        source_file = source_file[len(source_root.rstrip("/")) + 1:]
    return [part for part in source_file.split("/") if part]


def _node_workspace_key(node: dict) -> str:
    source_root = str(node.get("source_root") or "").strip()
    if source_root:
        return source_root
    repo_name = str(
        node.get("repo_project_name") or node.get("source_root_name") or ""
    ).strip()
    if repo_name:
        return repo_name
    parts = _node_source_parts(node)
    return parts[0] if parts else "(root)"


def _node_workspace_label(node: dict, key: str | None = None) -> str:
    label = str(
        node.get("repo_project_name") or node.get("source_root_name") or ""
    ).strip()
    if label:
        return label
    workspace_key = key or _node_workspace_key(node)
    if workspace_key == "(root)":
        return workspace_key
    return Path(workspace_key).name or workspace_key


def _node_cluster_id(node: dict) -> str:
    return _node_workspace_label(node)


def _node_project_relative_parts(node: dict, workspace_key: str) -> list[str]:
    parts = _node_relative_source_parts(node)
    if not parts:
        return []

    has_scope_metadata = any(
        str(node.get(key) or "").strip()
        for key in ("source_root", "repo_project_name", "source_root_name")
    )
    if not has_scope_metadata and parts[0] == workspace_key:
        return parts[1:]
    return parts


def _node_module_group(node: dict, workspace_key: str) -> tuple[str, str]:
    parts = _node_project_relative_parts(node, workspace_key)
    if len(parts) <= 1:
        module = "(root)"
    else:
        module = parts[0]
    return f"{workspace_key}::{module}", module


def _node_path_area(node: dict) -> tuple[str, str] | None:
    parts = _node_relative_source_parts(node)
    if not parts:
        return None
    area = parts[0]
    if len(parts) == 1 and Path(area).suffix:
        return "__workspace_docs__", "Workspace Docs"
    return area, area


def _should_group_summary_by_path(nodes: list[dict]) -> bool:
    """Use path-derived groups when broad scope metadata would collapse the map."""
    if len({_node_workspace_key(node) for node in nodes}) > 1:
        return False
    path_groups = {
        area_label[0]
        for node in nodes
        for area_label in [_node_path_area(node)]
        if area_label is not None
    }
    return len(path_groups) > 1


def _node_path_module_group(node: dict, area: str) -> tuple[str, str] | None:
    parts = _node_relative_source_parts(node)
    if not parts or parts[0] != area:
        return None
    module = parts[1] if len(parts) > 1 else "(root)"
    return f"{area}::{module}", module


def _summary_cluster_getter(
    nodes: list[dict],
    project: str | None = None,
) -> tuple[Callable[[dict], str | None], dict[str, str], dict[str, str]]:
    cluster_labels: dict[str, str] = {}
    cluster_group_types: dict[str, str] = {}
    group_by_path = _should_group_summary_by_path(nodes)
    project_is_path_area = bool(
        project is not None
        and any((area := _node_path_area(n)) is not None and area[0] == project for n in nodes)
    )

    def get_cluster(n: dict) -> str | None:
        if project is None and group_by_path:
            area = _node_path_area(n)
            if area is None:
                return None
            cluster_id, label = area
            cluster_labels.setdefault(cluster_id, label)
            cluster_group_types.setdefault(cluster_id, "repo")
            return cluster_id
        if project_is_path_area and project is not None:
            module = _node_path_module_group(n, project)
            if module is None:
                return None
            module_key, module_label = module
            cluster_labels.setdefault(module_key, module_label)
            cluster_group_types.setdefault(module_key, "module")
            return module_key
        workspace_key = _node_workspace_key(n)
        if project is None:
            cluster_labels.setdefault(workspace_key, _node_workspace_label(n, workspace_key))
            cluster_group_types.setdefault(workspace_key, "repo")
            return workspace_key
        if workspace_key != project:
            return None
        module_key, module_label = _node_module_group(n, workspace_key)
        cluster_labels.setdefault(module_key, module_label)
        cluster_group_types.setdefault(module_key, "module")
        return module_key

    return get_cluster, cluster_labels, cluster_group_types


def _gap_triage(
    *,
    node: dict,
    hidden_counts: Counter[str],
    hidden_link_counts: Counter[str],
    hidden_link_relations: dict[str, set[str]],
    total_link_counts: Counter[str],
) -> dict:
    cluster_id = str(node["id"])
    code_count = int(node.get("code_count") or 0)
    doc_count = int(node.get("doc_count") or 0)
    node_count = int(node.get("node_count") or 0)
    hidden_count = hidden_counts[cluster_id]
    hidden_links = hidden_link_counts[cluster_id]
    relation_list = sorted(hidden_link_relations.get(cluster_id, set()))[:3]

    if cluster_id == "__workspace_docs__" or (
        str(node.get("label") or "").lower() in {"workspace docs", "(root)"}
        and doc_count >= code_count
    ):
        return {
            "gap_type": "root_level_docs_only",
            "gap_detail": "This looks like root-level workspace documentation rather than an isolated project.",
            "gap_evidence": [
                f"{doc_count} document node{'s' if doc_count != 1 else ''} in the group.",
                "No visible cross-group physical links were found.",
            ],
            "gap_actions": ["drill_in", "ask", "monitor", "archive"],
        }

    if hidden_links > 0:
        relation_text = f" ({', '.join(relation_list)})" if relation_list else ""
        return {
            "gap_type": "hidden_by_low_signal_filters",
            "gap_detail": "Low-signal evidence links would connect this group, but default map filters hide those nodes.",
            "gap_evidence": [
                f"{hidden_links} hidden cross-group link{'s' if hidden_links != 1 else ''}{relation_text}.",
                f"{hidden_count} low-signal node{'s' if hidden_count != 1 else ''} in this group.",
            ],
            "gap_actions": ["drill_in", "show_low_signal", "ask", "monitor"],
        }

    if code_count > 0 or node_count > 1:
        return {
            "gap_type": "missing_semantic_extraction",
            "gap_detail": "This group has visible build material, but the stored graph has no cross-group relationships for it.",
            "gap_evidence": [
                f"{code_count} code node{'s' if code_count != 1 else ''} and {doc_count} document node{'s' if doc_count != 1 else ''}.",
                f"{total_link_counts[cluster_id]} total stored link{'s' if total_link_counts[cluster_id] != 1 else ''} touch this group.",
            ],
            "gap_actions": ["drill_in", "ask", "monitor"],
        }

    return {
        "gap_type": "truly_isolated",
        "gap_detail": "No visible or hidden graph relationships connect this group to the current map.",
        "gap_evidence": [
            f"{node_count} visible node{'s' if node_count != 1 else ''} in this group.",
            "No cross-group physical links were found in the stored graph.",
        ],
        "gap_actions": ["drill_in", "ask", "monitor", "archive"],
    }


def _is_node_selected(n: dict, sel_sources: list[str], sel_clusters: list[str] | None) -> bool:
    """Return True if node passes the active source/cluster filter."""
    node_source = n.get("source", "local")
    if node_source not in sel_sources:
        return False
    if sel_clusters is not None:
        cluster = _node_cluster_id(n)
        if cluster and cluster not in sel_clusters:
            return False
    return True


def _map_decision_overlay_context() -> dict:
    try:
        decisions = _load_decisions()
    except Exception:
        decisions = []
    try:
        recommendations = _load_recommendations()
    except Exception:
        recommendations = []
    try:
        actions = _load_all_actions()
    except Exception:
        actions = []
    recommendations = _current_map_recommendations(recommendations)
    current_rec_ids = {str(rec.get("id") or "") for rec in recommendations}
    actions = [
        action for action in actions
        if not action.get("source_recommendation_id")
        or str(action.get("source_recommendation_id") or "") in current_rec_ids
    ]
    return build_decision_overlay_context(
        decisions=decisions,
        recommendations=recommendations,
        actions=actions,
    )


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

def _runtime_deps() -> RuntimeDeps:
    return RuntimeDeps(
        graph_path=_graph_path,
        demo_graph_path=lambda: _DEMO_GRAPH,
        load_graph=_load_graph,
        graphify_status=lambda **kwargs: get_graphify_status(**kwargs),
        ollama_status=ollama_status,
        storage_status=lambda **kwargs: _storage_status(**kwargs),
        connector_readiness=lambda: _connector_readiness(),
        api_key_required=lambda: bool(API_KEY),
        app_version=lambda: app.version,
        count_links=count_links,
        graph_validation_error=GraphValidationError,
        safe_error_message=_safe_error_message,
    )


def health() -> dict:
    return build_health(_runtime_deps())


_runtime_action = runtime_action
_runtime_warning = runtime_warning


def _active_graph_readiness() -> dict:
    return _route_active_graph_readiness(_runtime_deps())


def _connector_readiness() -> dict:
    return _route_connector_readiness(
        list_connectors=list_connectors,
        safe_error_message=_safe_error_message,
    )


def runtime_status() -> dict:
    return build_runtime_status(_runtime_deps())


def get_runtime_status() -> dict:
    return runtime_status()


app.include_router(create_runtime_router(
    health_endpoint=health,
    runtime_status_endpoint=get_runtime_status,
    limiter=_limiter,
))


def _workspace_scope_deps() -> WorkspaceScopeDeps:
    graph_path = _graph_path()
    return WorkspaceScopeDeps(
        inspect_scope=inspect_workspace_scope,
        scope_file=lambda: WORKSPACE_SCOPE_FILE,
        write_json_atomic=write_json_atomic,
        outside_connections=_outside_connections,
        outside_connections_file=lambda: OUTSIDE_CONNECTIONS_FILE,
        suggested_roots=lambda: _workspace_scope_routes.suggested_workspace_roots(
            repo_root=_REPO_ROOT,
            workspace_state=WORKSPACE_STATE,
            graph_path=Path(graph_path) if graph_path else None,
        ),
    )


app.include_router(create_workspace_scope_router(_workspace_scope_deps))


def _ask_deps() -> AskDeps:
    return AskDeps(
        index_file=lambda: LOOKUP_INDEX_FILE,
        sessions_dir=lambda: SESSIONS_DIR,
        write_json_atomic=write_json_atomic,
        prune_sessions=_prune_sessions,
    )


_ask_router, ask = create_ask_router(_ask_deps)
app.include_router(_ask_router)
app.include_router(_graph_query_routes.create_graph_query_router(lambda: LOOKUP_INDEX_FILE))
app.include_router(_findings_routes.create_findings_router(lambda: LOOKUP_INDEX_FILE))


# Key items: the top signal tier, counted per point on the 3D map (plan: "The map as a working tool").
MAP_KEY_SIGNAL_TIER = "overview"


@app.get("/graph/summary")
def graph_summary(project: str | None = None, min_weight: int = 2, include_hidden: bool = False) -> dict:
    """Return a project-level or sub-project-level graph summary.

    At top level (no project param): groups nodes by first path component.
    At project level (?project=agents): groups by second path component within that project.
    Results are cached in memory after first computation.
    """
    global _summary_cache
    selection = _load_cluster_selection()
    sel_sources = selection.get("sources", ["local", "sharepoint", "onenote"])
    sel_clusters = selection.get("clusters")
    sel_hash = hashlib.md5(json.dumps(selection, sort_keys=True).encode()).hexdigest()[:8]
    overlay_context = _map_decision_overlay_context()
    cache_key = f"{project}:{min_weight}:{include_hidden}:{sel_hash}:{overlay_context['hash']}"
    if cache_key in _summary_cache:
        return _summary_cache[cache_key]

    try:
        graph = _load_graph()
    except FileNotFoundError as exc:
        raise HTTPException(
            status_code=503,
            detail=f"Graph not found: {exc}. Run graphify update first.",
        ) from exc
    except GraphValidationError as exc:
        raise HTTPException(status_code=422, detail=f"Invalid graph: {exc}") from exc

    signal_graph = apply_signal_tiers_to_graph(graph)
    excluded_node_count = _workspace_scope_removed_node_count(signal_graph)
    selected_nodes = [
        n for n in signal_graph["nodes"]
        if _is_node_selected(n, sel_sources, sel_clusters)
    ]
    counts_by_signal = signal_counts(selected_nodes)
    counts_by_importance = importance_counts(selected_nodes)
    nodes_raw: list[dict] = [
        n for n in selected_nodes
        if is_visible_signal_node(n, include_low_signal=include_hidden)
    ]
    links_raw: list[dict] = signal_graph["links"]
    node_map: dict[str, dict] = {n["id"]: n for n in nodes_raw}

    get_cluster, cluster_labels, cluster_group_types = _summary_cluster_getter(
        nodes_raw,
        project,
    )

    # Aggregate node counts per cluster
    cluster_stats: dict[str, dict] = defaultdict(
        lambda: {"total": 0, "code": 0, "document": 0, "rationale": 0, "key": 0}
    )
    for n in nodes_raw:
        key = get_cluster(n)
        if key is None:
            continue
        ftype = n.get("file_type", "code")
        cluster_stats[key]["total"] += 1
        cluster_stats[key][ftype] = cluster_stats[key].get(ftype, 0) + 1
        if n.get("signal_tier") == MAP_KEY_SIGNAL_TIER:
            cluster_stats[key]["key"] += 1

    # Build summary node list — filter tiny clusters and the synthetic (root) group
    EXCLUDED_CLUSTERS: set[str] = set()
    min_nodes = 1
    summary_nodes: list[dict] = []
    valid_ids: set[str] = set()
    for cluster_id, stats in sorted(
        cluster_stats.items(), key=lambda x: -x[1]["total"]
    ):
        if stats["total"] < min_nodes or cluster_id in EXCLUDED_CLUSTERS:
            continue
        label = cluster_labels.get(cluster_id) or (cluster_id.split("/")[-1] if "/" in cluster_id else cluster_id)
        code = stats.get("code", 0)
        doc = stats.get("document", 0)
        dominant = "code" if code >= doc else "document"
        summary_nodes.append(
            {
                "id": cluster_id,
                "label": label,
                "group_type": cluster_group_types.get(cluster_id, "group"),
                "node_count": stats["total"],
                "code_count": code,
                "doc_count": doc,
                "rationale_count": stats.get("rationale", 0),
                "key_count": stats["key"],
                "dominant_type": dominant,
                "is_drillable": project is None,
            }
        )
        valid_ids.add(cluster_id)

    selected_node_map: dict[str, dict] = {
        str(n.get("id")): n
        for n in selected_nodes
        if n.get("id")
        and str(n.get("signal_tier") or "evidence") != "excluded"
    }
    hidden_counts: Counter[str] = Counter()
    cluster_overlay_terms: dict[str, set[str]] = defaultdict(set)
    for n in selected_node_map.values():
        cluster = get_cluster(n)
        if cluster in valid_ids:
            cluster_overlay_terms[cluster].update(
                overlay_terms_for_node(
                    n,
                    workspace_label=_node_workspace_label(n),
                    cluster_id=_node_cluster_id(n),
                )
            )
        if is_visible_signal_node(n, include_low_signal=include_hidden):
            continue
        if cluster in valid_ids:
            hidden_counts[cluster] += 1

    # Aggregate inter-cluster edge weights. Summary relationships are undirected:
    # a broad map should show that two visible areas touch, not split the same
    # relationship by source/target direction.
    edge_weights: Counter[tuple[str, str]] = Counter()
    edge_relations: dict[tuple[str, str], set[str]] = defaultdict(set)
    hidden_link_counts: Counter[str] = Counter()
    hidden_link_relations: dict[str, set[str]] = defaultdict(set)
    total_link_counts: Counter[str] = Counter()
    for link in links_raw:
        src_node = node_map.get(link["source"])
        tgt_node = node_map.get(link["target"])
        selected_src = selected_node_map.get(str(link.get("source")))
        selected_tgt = selected_node_map.get(str(link.get("target")))
        if selected_src and selected_tgt:
            src_cluster_all = get_cluster(selected_src)
            tgt_cluster_all = get_cluster(selected_tgt)
            if (
                src_cluster_all
                and tgt_cluster_all
                and src_cluster_all != tgt_cluster_all
                and src_cluster_all in valid_ids
                and tgt_cluster_all in valid_ids
            ):
                total_link_counts[src_cluster_all] += 1
                total_link_counts[tgt_cluster_all] += 1
                if not (is_visible_signal_node(selected_src) and is_visible_signal_node(selected_tgt)):
                    rel = str(link.get("relation") or "")
                    for cluster in (src_cluster_all, tgt_cluster_all):
                        hidden_link_counts[cluster] += 1
                        if rel:
                            hidden_link_relations[cluster].add(rel)
        if not src_node or not tgt_node:
            continue
        src_cluster = get_cluster(src_node)
        tgt_cluster = get_cluster(tgt_node)
        if (
            src_cluster
            and tgt_cluster
            and src_cluster != tgt_cluster
            and src_cluster in valid_ids
            and tgt_cluster in valid_ids
        ):
            pair = tuple(sorted((src_cluster, tgt_cluster)))
            edge_weights[pair] += 1
            rel = link.get("relation", "")
            if rel:
                edge_relations[pair].add(rel)

    summary_edges: list[dict] = [
        {
            "source": src,
            "target": tgt,
            "weight": w,
            "relations": sorted(edge_relations[(src, tgt)])[:4],
        }
        for (src, tgt), w in edge_weights.most_common()
        if w >= min_weight
    ]
    connection_counts: Counter[str] = Counter()
    connection_weights: Counter[str] = Counter()
    connection_details: dict[str, list[dict]] = defaultdict(list)
    summary_labels = {str(node["id"]): str(node["label"]) for node in summary_nodes}
    for edge in summary_edges:
        source = str(edge["source"])
        target = str(edge["target"])
        weight = int(edge.get("weight") or 0)
        relations = list(edge.get("relations") or [])
        connection_counts[source] += 1
        connection_counts[target] += 1
        connection_weights[source] += weight
        connection_weights[target] += weight
        connection_details[source].append(
            {
                "id": target,
                "label": summary_labels.get(target, target),
                "weight": weight,
                "relations": relations,
            }
        )
        connection_details[target].append(
            {
                "id": source,
                "label": summary_labels.get(source, source),
                "weight": weight,
                "relations": relations,
            }
        )
    for node in summary_nodes:
        node_id = str(node["id"])
        overlay_terms = set(cluster_overlay_terms.get(node_id, set()))
        overlay_add_term(overlay_terms, node_id)
        overlay_add_term(overlay_terms, node.get("label"))
        overlay = decision_overlay_for_terms(overlay_terms, overlay_context)
        node["decision_overlay"] = overlay
        node["decision_classification"] = overlay.get("decision_classification", "")
        node["decision_count"] = overlay.get("decision_count", 0)
        node["recommendation_count"] = overlay.get("recommendation_count", 0)
        node["queued_action_count"] = overlay.get("queued_action_count", 0)
        node["connection_count"] = connection_counts[node_id]
        node["hidden_count"] = hidden_counts[node_id]
        node["connection_weight"] = connection_weights[node_id]
        node["is_gap"] = len(summary_nodes) > 1 and connection_counts[node_id] == 0
        if node["is_gap"]:
            triage = _gap_triage(
                node=node,
                hidden_counts=hidden_counts,
                hidden_link_counts=hidden_link_counts,
                hidden_link_relations=hidden_link_relations,
                total_link_counts=total_link_counts,
            )
            node.update(triage)
            node["gap_reason"] = triage["gap_detail"]
        else:
            node["gap_reason"] = ""
            node["gap_type"] = ""
            node["gap_detail"] = ""
            node["gap_evidence"] = []
            node["gap_actions"] = []
        node["connections"] = sorted(
            connection_details[node_id],
            key=lambda item: (-int(item.get("weight") or 0), str(item.get("label") or "")),
        )[:6]

    result = {
        "level": "top" if project is None else "project",
        "project": project,
        "total_nodes": sum(s["total"] for s in cluster_stats.values()),
        "signal_counts": counts_by_signal,
        "importance_counts": counts_by_importance,
        "hidden_node_count": counts_by_signal.get("evidence", 0) + counts_by_signal.get("hidden", 0),
        "excluded_node_count": excluded_node_count,
        "workspace_scope": _workspace_scope_summary_metadata(signal_graph),
        "nodes": summary_nodes,
        "edges": summary_edges,
    }
    _summary_cache[cache_key] = result
    return result


# ---------------------------------------------------------------------------
# Evidence view: scoped reads of the workspace graph
# ---------------------------------------------------------------------------
# The Map's Evidence view asks for one scope at a time (the whole graph when
# it is small, one Overview group, or one node's neighbourhood) and fetches a
# node's excerpt, purpose and decisions only when the node is opened.

EVIDENCE_MAX_NODES = 15000
NEIGHBOURHOOD_MAX_NODES = 300
_evidence_cache: tuple[dict, dict, _evidence.EvidenceGraph] | None = None


def _evidence_graph() -> tuple[dict, _evidence.EvidenceGraph]:
    """The signal-tiered graph and its lookup structure, rebuilt when the loaded graph changes."""
    global _evidence_cache
    try:
        raw = _load_graph()
    except FileNotFoundError as exc:
        raise HTTPException(status_code=503, detail=f"Graph not loaded: {exc}") from exc
    except GraphValidationError as exc:
        raise HTTPException(status_code=422, detail=f"Invalid graph: {exc}") from exc
    if _evidence_cache is None or _evidence_cache[0] is not raw:
        tiered = apply_signal_tiers_to_graph(raw)
        _evidence_cache = (raw, tiered, _evidence.EvidenceGraph(tiered["nodes"], tiered["links"]))
    return _evidence_cache[1], _evidence_cache[2]


def _evidence_visibility(include_low_signal: bool, knowledge_only: bool) -> Callable[[dict], bool]:
    knowledge = knowledge_only and not include_low_signal

    def visible(node: dict) -> bool:
        return is_visible_signal_node(node, include_low_signal=include_low_signal) and (
            not knowledge or is_visible_knowledge_node(node)
        )

    return visible


def _evidence_container(node: dict) -> str:
    _, module_label = _node_module_group(node, _node_workspace_key(node))
    return module_label if module_label != "(root)" else "root"


def _path_is_secret_like(source_file: str) -> bool:
    path = source_file.replace("\\", "/").lower()
    parts = [p for p in path.split("/") if p]
    return any(marker in parts or marker in path for marker in _SECRET_PATH_MARKERS)


def _resolve_node_source(source_file: str, source_root: str = "") -> tuple[Path | None, Path | None, str]:
    """The node's file on disk, the root it was found under, and its path relative to that root."""
    if not source_file:
        return None, None, ""
    raw_path = Path(source_file).expanduser()
    roots: list[Path] = []
    if source_root.strip():
        try:
            roots.append(Path(source_root.strip()).expanduser().resolve())
        except Exception:
            pass
    roots.extend(root for root in _configured_source_roots() if root not in roots)
    for root in roots:
        try:
            root_resolved = root.resolve()
            candidate = raw_path.resolve() if raw_path.is_absolute() else (root_resolved / raw_path).resolve()
            relative = str(candidate.relative_to(root_resolved)).replace("\\", "/")
        except Exception:
            continue
        if candidate.is_file():
            return candidate, root_resolved, relative
    return None, None, ""


def _line_from_location(source_location: str) -> int | None:
    match = re.search(r"L(\d+)", source_location or "")
    return int(match.group(1)) if match else None


def _read_node_excerpt(source_file: str, source_location: str, source_root: str = "", radius: int = 4) -> dict:
    if not source_file:
        return {"start_line": None, "lines": [], "unavailable_reason": "No source file recorded."}
    if _path_is_secret_like(source_file):
        return {"start_line": None, "lines": [], "unavailable_reason": "Source excerpt hidden for secret-like path."}
    source_path, _, _ = _resolve_node_source(source_file, source_root)
    if source_path is None:
        return {"start_line": None, "lines": [], "unavailable_reason": "Source file is outside the active roots or unavailable."}
    try:
        lines = source_path.read_text(errors="replace").splitlines()
    except Exception:
        return {"start_line": None, "lines": [], "unavailable_reason": "Source file could not be read."}
    if not lines:
        return {"start_line": None, "lines": [], "unavailable_reason": "Source file is empty."}
    index = max(0, min(len(lines) - 1, (_line_from_location(source_location) or 1) - 1))
    start, end = max(0, index - radius), min(len(lines), index + radius + 1)
    return {"start_line": start + 1, "lines": [line[:220] for line in lines[start:end]], "unavailable_reason": ""}


def _first_meaningful_excerpt_line(excerpt: dict) -> str:
    for raw in excerpt.get("lines", []):
        line = str(raw).strip()
        if line and line not in {"{", "}", ")", "];"}:
            return line[:160]
    return ""


_PURPOSE_OPENING = {
    "document": "{label} is a document node",
    "rationale": "{label} is a rationale or decision-context node",
}
_PURPOSE_CLUE = {
    "document": "the nearby text starts with",
    "rationale": "the nearby evidence starts with",
}


def _node_purpose(node: dict, excerpt: dict) -> str:
    label = node.get("label") or node.get("id", "This node")
    node_type = node.get("file_type", "code")
    source_file = node.get("source_file", "")
    clue = _first_meaningful_excerpt_line(excerpt)
    if node_type in _PURPOSE_OPENING:
        base = _PURPOSE_OPENING[node_type].format(label=label)
        where = "from"
        clue_text = _PURPOSE_CLUE[node_type]
    else:
        metadata = node.get("metadata") or {}
        descriptor = str(metadata.get("kind", "")).replace("_", " ").strip() or "code symbol"
        language = str(metadata.get("language", "")).strip()
        base = f"{label} appears to be a {language + ' ' if language else ''}{descriptor}"
        where = "in"
        clue_text = "the source nearby starts with"
    if source_file:
        base += f" {where} {source_file}"
    if clue:
        base += f"; {clue_text}: {clue}"
    return base + "."


def _evidence_node(node: dict, overlay_context: dict) -> dict:
    """What the Evidence canvas needs to draw, filter and match a node. No file reads."""
    source_root = str(node.get("source_root") or "").strip()
    source_root_name = str(node.get("source_root_name") or "").strip() or (Path(source_root).name if source_root else "")
    payload = {
        "id": node["id"],
        "label": node.get("label", node["id"]),
        "type": node.get("file_type", "code"),
        "cluster": _node_cluster_id(node),
        "source_file": node.get("source_file", ""),
        "source_location": node.get("source_location", ""),
        "source_root": source_root,
        "source_root_name": source_root_name,
        "repo": _node_workspace_label(node),
        "container": _evidence_container(node),
        "relative_path": "/".join(_node_relative_source_parts(node)) or node.get("source_file", ""),
        "origin": node.get("_origin", ""),
        "signal_tier": node.get("signal_tier", "evidence"),
        "importance_tier": node.get("importance_tier", "evidence"),
        "signal_reason": node.get("signal_reason", "supporting evidence"),
        "importance_reason": node.get("importance_reason", node.get("signal_reason", "supporting evidence")),
    }
    overlay = _evidence_overlay(node, payload, overlay_context)
    payload.update({
        "decision_classification": overlay.get("decision_classification", ""),
        "decision_count": overlay.get("decision_count", 0),
        "recommendation_count": overlay.get("recommendation_count", 0),
        "queued_action_count": overlay.get("queued_action_count", 0),
    })
    return payload


def _evidence_overlay(node: dict, payload: dict, overlay_context: dict) -> dict:
    terms = overlay_terms_for_node({**node, **payload}, workspace_label=payload["repo"], cluster_id=payload["cluster"])
    return decision_overlay_for_terms(terms, overlay_context)


def _evidence_node_detail(node: dict, overlay_context: dict) -> dict:
    """A node with its source excerpt, purpose and provenance, for the inspector."""
    payload = _evidence_node(node, overlay_context)
    source_file, source_location = payload["source_file"], payload["source_location"]
    _, resolved_root, relative_path = _resolve_node_source(source_file, payload["source_root"])
    excerpt = _read_node_excerpt(source_file, source_location, payload["source_root"])
    if resolved_root:
        payload["source_root"] = str(resolved_root)
        payload["relative_path"] = relative_path
    payload.update({
        "metadata": node.get("metadata") or {},
        "symbol": node.get("label", node["id"]),
        "purpose": _node_purpose(node, excerpt),
        "source_excerpt": excerpt,
        "decision_overlay": _evidence_overlay(node, payload, overlay_context),
    })
    return payload


def _evidence_group_test(nodes: Iterable[dict], project: str | None, group: str) -> tuple[Callable[[dict], bool], str]:
    """Membership of one Overview group at the given level, grouped exactly as /graph/summary does."""
    selection = _load_cluster_selection()
    sel_sources = selection.get("sources", ["local", "sharepoint", "onenote"])
    basis = [
        n for n in nodes
        if _is_node_selected(n, sel_sources, selection.get("clusters")) and is_visible_signal_node(n)
    ]
    get_cluster, labels, _ = _summary_cluster_getter(basis, project)
    for n in basis:
        get_cluster(n)  # fills the labels
    return (lambda node: get_cluster(node) == group), labels.get(group, group)


def _evidence_scope(
    index: _evidence.EvidenceGraph,
    visible: Callable[[dict], bool],
    *,
    node_id: str | None,
    depth: int,
    project: str | None,
    group: str | None,
) -> tuple[list[str], dict, bool]:
    """The node IDs of the requested scope, a description of it, and whether it was cut short."""
    if node_id:
        depth = max(1, min(2, depth))
        try:
            ids, truncated = index.neighbourhood(node_id, depth=depth, allowed=visible, limit=NEIGHBOURHOOD_MAX_NODES)
        except KeyError:
            raise HTTPException(status_code=404, detail=f"Node not in the active graph: {node_id}") from None
        label = str(index.nodes[node_id].get("label") or node_id)
        return ids, {"kind": "neighbourhood", "node_id": node_id, "label": label, "depth": depth}, truncated
    if group:
        in_group, label = _evidence_group_test(index.nodes.values(), project, group)
        ids = [i for i, n in index.nodes.items() if visible(n) and in_group(n)]
        return ids, {"kind": "group", "project": project, "group": group, "label": label}, False
    return [i for i, n in index.nodes.items() if visible(n)], {"kind": "all"}, False


def _map_locate(node_id: str) -> dict:
    """The top-level point and the inner point that hold one node, for the 3D map's search."""
    try:
        graph = _load_graph()
    except (FileNotFoundError, GraphValidationError) as exc:
        raise HTTPException(status_code=503, detail=f"Graph not available: {exc}") from exc
    selection = _load_cluster_selection()
    sources = selection.get("sources", ["local", "sharepoint", "onenote"])
    clusters = selection.get("clusters")
    selected = [n for n in apply_signal_tiers_to_graph(graph)["nodes"] if _is_node_selected(n, sources, clusters)]
    node = next((n for n in selected if n.get("id") == node_id), None)
    if node is None or str(node.get("signal_tier") or "") == "excluded":
        raise HTTPException(status_code=404, detail=f"Not on the map: {node_id}")
    hidden = not is_visible_signal_node(node)
    pool = [n for n in selected if is_visible_signal_node(n, include_low_signal=hidden)]
    top = _summary_cluster_getter(pool, None)[0](node)
    inner = _summary_cluster_getter(pool, top)[0](node) if top else None
    return {"node_id": node_id, "label": node.get("label", node_id), "top": top, "inner": inner, "hidden": hidden}


def _map_item(node: Mapping) -> dict:
    """One graph item as the 3D map's details panel names it: kind, folder, path and line."""
    return {
        "id": str(node.get("id")),
        "label": str(node.get("label") or node.get("id")),
        "kind": str(node.get("file_type") or "code"),
        "repo": _node_workspace_label(dict(node)),
        "path": "/".join(_node_relative_source_parts(dict(node))) or str(node.get("source_file") or ""),
        "line": _line_from_location(str(node.get("source_location") or "")),
        "hidden": not is_visible_signal_node(node),
    }


def _map_level(index: _evidence.EvidenceGraph, folder: str | None, include_hidden: bool) -> _map_about_service.Level:
    """The 3D map level for ``folder`` (None for all folders), grouped exactly as /graph/summary groups it."""
    summary = graph_summary(folder, 2, include_hidden)
    labels = {str(n["id"]): str(n.get("label") or n["id"]) for n in summary.get("nodes") or [] if n.get("id")}
    selection = _load_cluster_selection()
    sources = selection.get("sources", ["local", "sharepoint", "onenote"])
    clusters = selection.get("clusters")

    def shown(node: Mapping) -> bool:
        return is_visible_signal_node(node, include_low_signal=include_hidden) and _is_node_selected(node, sources, clusters)

    pool = [n for n in index.nodes.values() if shown(n)]
    return _map_about_service.Level(group_of=_summary_cluster_getter(pool, folder)[0], labels=labels, visible=shown)


def _last_change(node: Mapping) -> str | None:
    path, _, _ = _resolve_node_source(str(node.get("source_file") or ""), str(node.get("source_root") or ""))
    if path is None:
        return None
    try:
        return datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc).isoformat(timespec="seconds")
    except OSError:
        return None


def _overlaps_of(repo: str, path: str | None = None) -> list[dict]:
    conn = _lookup_query.open_index(LOOKUP_INDEX_FILE)
    try:
        return _lookup_query.overlaps_touching(conn, repo, path)
    finally:
        if conn is not None:
            conn.close()


def _overlap_partners(repo: str, overlaps: list[dict]) -> list[dict]:
    """Other folders sharing overlaps with ``repo``, most first, with the kinds of match."""
    partners: dict[str, Counter[str]] = defaultdict(Counter)
    for finding in overlaps:
        for other in {loc["repo"] for loc in finding["locations"]} - {repo}:
            partners[other][finding["method"]] += 1
    ranked = sorted(partners.items(), key=lambda kv: (-sum(kv[1].values()), kv[0]))
    return [{"repo": other, "count": sum(methods.values()), "methods": dict(methods.most_common())} for other, methods in ranked]


def _map_about(
    *,
    node_id: str | None = None,
    point: str | None = None,
    source: str | None = None,
    target: str | None = None,
    folder: str | None = None,
    include_hidden: bool = False,
) -> dict:
    """One thing on the 3D map: an item (``node_id``), a point, or the link between two points."""
    _, index = _evidence_graph()
    if node_id:
        node = index.nodes.get(node_id)
        if node is None or str(node.get("signal_tier") or "") == "excluded":
            raise HTTPException(status_code=404, detail=f"Not on the map: {node_id}")
        answer = _map_about_service.about_item(index, node_id, _map_item)
        detail = _evidence_node_detail(dict(node), _map_decision_overlay_context())
        item = answer["item"]
        answer.update({
            "kind": "item",
            "purpose": detail.get("purpose"),
            "excerpt": detail.get("source_excerpt"),
            "last_change": _last_change(node),
            "copies": _overlaps_of(item["repo"], item["path"]),
        })
        try:
            answer["place"] = _map_locate(node_id)
        except HTTPException:
            answer["place"] = None
        return answer
    level = _map_level(index, folder, include_hidden)
    if source and target:
        for end in (source, target):
            if end not in level.labels:
                raise HTTPException(status_code=404, detail=f"Not a point on this level of the map: {end}")
        return {"kind": "link", "folder": folder, **_map_about_service.about_link(index, level, source, target, _map_item)}
    if point:
        if point not in level.labels:
            raise HTTPException(status_code=404, detail=f"Not a point on this level of the map: {point}")
        answer = {"kind": "point", "folder": folder, **_map_about_service.about_point(index, level, point, _map_item)}
        if folder is None:
            repo = level.labels[point]
            overlaps = _overlaps_of(repo)
            inside = sum(1 for f in overlaps if {loc["repo"] for loc in f["locations"]} == {repo})
            answer["overlaps"] = {"count": len(overlaps), "inside": inside, "partners": _overlap_partners(repo, overlaps)}
        return answer
    raise HTTPException(status_code=422, detail="Give node_id, point, or source and target.")


def map_about_named(
    thing: str | None = None,
    *,
    folder: str | None = None,
    link: tuple[str, str] | None = None,
    include_hidden: bool = False,
) -> dict:
    """``_map_about`` by name, for agents (``python -m backend.lookup about``).

    ``folder`` and the names in ``link`` are point labels as the map shows them
    (or point ids). ``thing`` is a point on the chosen level, or else an item:
    its id, or the best search match for the text.
    """

    def point_id(name: str, level: str | None) -> str | None:
        nodes = graph_summary(level, 2, include_hidden).get("nodes") or []
        for node in nodes:
            if name in (node.get("id"), node.get("label")) or name.casefold() == str(node.get("label") or "").casefold():
                return str(node["id"])
        return None

    level = None
    if folder:
        level = point_id(folder, None)
        if level is None:
            raise HTTPException(status_code=404, detail=f"No folder named {folder} on the map")
    if link:
        ends = [point_id(name, level) for name in link]
        missing = [name for name, end in zip(link, ends) if end is None]
        if missing:
            raise HTTPException(status_code=404, detail=f"Not a point on this level of the map: {', '.join(missing)}")
        return _map_about(source=ends[0], target=ends[1], folder=level, include_hidden=include_hidden)
    if not thing:
        if level is None:
            raise HTTPException(status_code=422, detail="Name a folder, a part, an item or a link.")
        return _map_about(point=level, include_hidden=include_hidden)
    found = point_id(thing, level)
    if found is not None:
        return _map_about(point=found, folder=level, include_hidden=include_hidden)
    _, index = _evidence_graph()
    if thing in index.nodes:
        return _map_about(node_id=thing)
    results = graph_search(thing, limit=1)["results"]
    if not results:
        raise HTTPException(status_code=404, detail=f"Nothing on the map matches {thing}")
    return _map_about(node_id=results[0]["id"])


def _map_elsewhere(refresh: bool) -> dict:
    """Similar items in the folders not chosen on Scope (plan slice M4), kept for an hour."""
    try:
        profile = load_workspace_scope_profile(WORKSPACE_SCOPE_FILE)
    except WorkspaceScopeError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if not profile:
        raise HTTPException(status_code=404, detail="No workspace folders are saved yet. Choose them on Scope first.")
    try:
        return _elsewhere.saved_check(profile, ELSEWHERE_CHECK_FILE, write_json_atomic, refresh=refresh)
    except _elsewhere.ScopeMissing as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


def _map_overlaps(folder: str | None, point_ids: list[str]) -> dict:
    """The overlap layer for one level of the 3D map. An indexed project the map's own rule cannot name
    (one inside a chosen folder, say) is placed by where its files are on disk."""
    return _overlap_layer_for(folder, _map_space_service.point_holding(point_ids, folder))


def _map_coverage(folder: str | None, point_ids: list[str]) -> dict | None:
    """Which chosen folders this map covers and which were compared for copies (plan slice R1)."""
    graph, _ = _evidence_graph()
    meta = graph.get("_meta")
    scope = meta.get("workspace_scope") if isinstance(meta, dict) else None
    if not isinstance(scope, dict):
        return None  # a map not made from chosen folders
    chosen = [Path(str(path)) for path in scope.get("included_paths") or []]
    holding = _map_space_service.point_holding(point_ids, None)
    # Inside one folder, or on a one-folder map that opens on its parts, the points are not folders.
    folders_shown = folder is None and (not point_ids or any(holding(path) for path in chosen))
    return _map_refresh.coverage(scope, _map_refresh.read_index_state(LOOKUP_INDEX_FILE), holding if folders_shown else None)


def _map_families(point_ids: list[str]) -> dict:
    """Overlap findings grouped by the projects holding a copy, for the 3D map's repeated-code view. A
    project is on the map when its folder on disk is inside one of the top level's folders. Folder copies
    are left out: a whole project copied is Stale copies' answer, not repeated code."""
    report, roots, active = _active_overlap_report(with_roots=True)
    if report["status"] != "ok":
        return {"status": report["status"], "reason": report.get("reason"), "families": [], "projects": [], "left_off": 0}
    holding = _map_space_service.point_holding(point_ids, None)

    def folder_of(project: str) -> str | None:
        return holding(roots[project]) if project in roots else None

    def include(finding: dict) -> bool:
        return active(finding) and finding.get("method") != _findings_store.FOLDER_COPY

    return {"status": "ok", "reason": None,
            **_overlap_families.overlap_families(report["overlaps"], include=include, folder_of=folder_of)}


def _map_space_deps() -> _map_space_routes.MapSpaceDeps:
    return _map_space_routes.MapSpaceDeps(
        overlaps=_map_overlaps,
        families=_map_families,
        coverage=_map_coverage,
        summary=lambda folder, include_hidden: graph_summary(folder, 2, include_hidden),
        outside_connections=lambda refresh: _workspace_scope_routes.get_outside_connections(
            _workspace_scope_deps(), refresh=refresh
        ),
        locate=_map_locate,
        about=_map_about,
        elsewhere=_map_elsewhere,
        layout_file=lambda: MAP_LAYOUT_FILE,
        write_json_atomic=write_json_atomic,
    )


app.include_router(_map_space_routes.create_map_space_router(_map_space_deps))


def _project_pairs_deps() -> _project_pairs_routes.ProjectPairsDeps:
    return _project_pairs_routes.ProjectPairsDeps(
        open_index=lambda: _lookup_query.open_index(LOOKUP_INDEX_FILE),
        store=lambda: _project_pairs.DecisionStore(PROJECT_PAIRS_FILE, write_json_atomic),
    )


app.include_router(_project_pairs_routes.create_project_pairs_router(_project_pairs_deps))


def _waste_list(refresh: bool) -> dict:
    """The clean-up list for the chosen folders (plan slice M6), kept for an hour, with the owner's choices and
    kept suggestions (M7); ignored items are set apart."""
    try:
        profile = load_workspace_scope_profile(WORKSPACE_SCOPE_FILE)
    except WorkspaceScopeError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if not profile:
        raise HTTPException(status_code=404, detail="No workspace folders are saved yet. Choose them on Scope first.")
    try:
        answer = _waste.saved_check(profile, LOOKUP_INDEX_FILE, _load_overlap_statuses(), WASTE_CHECK_FILE,
                                    write_json_atomic, refresh=refresh)
    except _waste.ScopeMissing as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return _suggestions.with_choices(answer, _choice_store().load(), _suggestion_store().load())


def _choice_store() -> _suggestions.ChoiceStore:
    return _suggestions.ChoiceStore(WASTE_CHOICES_FILE, write_json_atomic)


def _suggestion_store() -> _suggestions.SuggestionStore:
    return _suggestions.SuggestionStore(SUGGESTIONS_FILE, write_json_atomic)


app.include_router(_waste_routes.create_waste_router(lambda: _waste_routes.WasteDeps(waste=_waste_list)))
app.include_router(_suggestion_routes.create_suggestions_router(lambda: _suggestion_routes.SuggestionDeps(
    waste=lambda: _waste_list(False),
    open_index=lambda: _lookup_query.open_index(LOOKUP_INDEX_FILE),
    pair_store=lambda: _project_pairs.DecisionStore(PROJECT_PAIRS_FILE, write_json_atomic),
    store=_suggestion_store,
    choices=_choice_store,
    work_dir=AGENT_RUNS_DIR,
)))


def _progress_inputs(refresh: bool) -> _progress.Inputs:
    """Today's work lists for the progress check (plan slice M8); a clean-up list that cannot be made is left
    out with the reason."""
    try:
        waste, note = _waste_list(refresh), None
    except HTTPException as exc:
        waste, note = None, f"The clean-up list is left out: {exc.detail}"
    return _progress.read_inputs(waste, note, LOOKUP_INDEX_FILE,
                                 _project_pairs.DecisionStore(PROJECT_PAIRS_FILE, write_json_atomic),
                                 _load_overlap_statuses())


def _progress_decided(since: str | None) -> dict:
    return _progress.decided_since(since, _choice_store().load(),
                                   _project_pairs.DecisionStore(PROJECT_PAIRS_FILE, write_json_atomic).load(),
                                   _load_overlap_statuses())


app.include_router(_progress_routes.create_progress_router(lambda: _progress_routes.ProgressDeps(
    inputs=_progress_inputs,
    store=lambda: _progress.ProgressStore(PROGRESS_FILE, write_json_atomic),
    decided=_progress_decided,
)))


@app.get("/graph/evidence")
def graph_evidence(
    group: str | None = None,
    project: str | None = None,
    node_id: str | None = None,
    depth: int = 1,
    include_low_signal: bool = False,
    knowledge_only: bool = False,
    max_nodes: int = EVIDENCE_MAX_NODES,
) -> dict:
    """Nodes and links for one Evidence scope: a node's neighbourhood, an Overview group, or everything."""
    graph, index = _evidence_graph()
    all_nodes = list(index.nodes.values())
    counts_by_signal = signal_counts(all_nodes)
    visible = _evidence_visibility(include_low_signal, knowledge_only)
    ids, scope, truncated = _evidence_scope(index, visible, node_id=node_id, depth=depth, project=project, group=group)
    effective_knowledge_only = knowledge_only and not include_low_signal
    knowledge_hidden = 0
    if effective_knowledge_only:
        baseline = _evidence_visibility(include_low_signal, False)
        knowledge_hidden = sum(1 for n in all_nodes if baseline(n)) - sum(1 for n in all_nodes if visible(n))
    hidden_low_signal = counts_by_signal.get("evidence", 0) + counts_by_signal.get("hidden", 0)
    limit = max(100, min(50000, int(max_nodes)))
    if len(ids) > limit:
        raise HTTPException(status_code=413, detail={
            "code": "EVIDENCE_TOO_LARGE",
            "message": (
                "This Evidence scope is too large to draw. Open one Overview group in Evidence, "
                "search for a file or symbol, or narrow the workspace scope."
            ),
            "scope": scope,
            "visible_node_count": len(ids),
            "max_nodes": limit,
            "total_node_count": len(all_nodes),
        })
    overlay_context = _map_decision_overlay_context()
    edges = index.edges_among(set(ids))
    return {
        "scope": scope,
        "truncated": truncated,
        "node_count": len(ids),
        "edge_count": len(edges),
        "total_node_count": len(all_nodes),
        "visible_node_count": len(ids),
        "hidden_node_count": 0 if include_low_signal else hidden_low_signal,
        "excluded_node_count": _workspace_scope_removed_node_count(graph),
        "signal_counts": counts_by_signal,
        "importance_counts": importance_counts(all_nodes),
        "include_low_signal": include_low_signal,
        "knowledge_only": effective_knowledge_only,
        "knowledge_hidden_node_count": knowledge_hidden,
        "nodes": [_evidence_node(index.nodes[i], overlay_context) for i in ids],
        "edges": [
            {"source": e.source, "target": e.target, "relation": e.relation, "weight": e.weight}
            for e in edges
        ],
    }


def _location_grouper(
    graph: dict, index: _evidence.EvidenceGraph, project: str | None, roots: Mapping[str, Path] | None = None,
) -> Callable[[str, str], str | None]:
    """Map a finding location (repository, path) to the Overview group holding it at this level.

    Returns None when the repository is not on the map, or is outside the drilled-in project. With ``roots``
    (each indexed repository's folder), a repository that only shares its name with a folder on the map is not on it.
    Groups follow /graph/summary exactly, so the IDs are the Overview's node IDs.
    """
    selection = _load_cluster_selection()
    sel_sources = selection.get("sources", ["local", "sharepoint", "onenote"])
    basis = [
        n for n in index.nodes.values()
        if _is_node_selected(n, sel_sources, selection.get("clusters")) and is_visible_signal_node(n)
    ]
    get_cluster, _, _ = _summary_cluster_getter(basis, project)
    root_fields = ("source_root", "source_root_name", "repo_project_name")
    templates: dict[str, dict] = {}
    for n in basis:
        fields = {key: n[key] for key in root_fields if n.get(key)}
        if fields:
            templates.setdefault(_node_workspace_label(n), fields)
    # A one-repository graph without root metadata: its repository is the generated scope's folder.
    scope = _workspace_scope_summary_metadata(graph) or {}
    rootless = set() if templates else {
        str(path).replace("\\", "/").rstrip("/").rsplit("/", 1)[-1] for path in scope.get("included_paths", [])
    }
    for repo, root in (roots or {}).items():
        shown = templates.get(repo, {}).get("source_root")
        if shown and os.path.normcase(os.path.realpath(shown)) != os.path.normcase(os.path.realpath(root)):
            del templates[repo]

    def group_of(repo: str, path: str) -> str | None:
        if repo in templates:
            return get_cluster({**templates[repo], "source_file": path})
        if repo in rootless:
            return get_cluster({"source_file": path})
        return None

    return group_of


@app.get("/graph/overlap-layer")
def graph_overlap_layer(project: str | None = None) -> dict:
    """Overlap findings as lines between Overview groups, with ghosts for repositories not on the map.

    Known (baseline) and dismissed findings are left out, as in the Map's Overlap panel.
    """
    return _overlap_layer_for(project)


def _active_overlap_report(with_roots: bool) -> tuple[dict, dict[str, Path], Callable[[dict], bool]]:
    """The lookup index's findings report, each indexed project's folder on disk (when asked for), and the
    rule for an active finding: not known (baseline) and not dismissed on Overlaps and gaps."""
    conn = _lookup_query.open_index(LOOKUP_INDEX_FILE)
    try:
        report = _lookup_query.findings_report(
            conn, baseline=_findings_store.load_baseline(_findings_store.baseline_path(LOOKUP_INDEX_FILE)),
        )
        roots = _project_pairs.repo_roots(conn) if conn is not None and with_roots else {}
    finally:
        if conn is not None:
            conn.close()
    reviews = _load_overlap_statuses()

    def active(finding: dict) -> bool:
        return not finding.get("known") and reviews.get(finding["fingerprint"], {}).get("status") != "dismissed"

    return report, roots, active


def _overlap_layer_for(project: str | None, place_by_path: Callable[[Path], str | None] | None = None) -> dict:
    """The overlap layer at one level. With ``place_by_path``, a location in a repository the map's rule
    cannot name is placed by its file's path on disk (the index's folder for the repository plus its path)."""
    graph, index = _evidence_graph()
    report, roots, active = _active_overlap_report(with_roots=place_by_path is not None)
    if report["status"] != "ok":
        return {"status": report["status"], "reason": report.get("reason"), "lines": [], "inside": {},
                "ghosts": [], "shown_findings": 0}
    named = _location_grouper(graph, index, project, roots)

    def group_of(repo: str, path: str) -> str | None:
        group = named(repo, path)
        if group is None and place_by_path is not None and repo in roots:
            group = place_by_path(roots[repo] / path)
        return group

    layer = _overlap_layer.overlap_layer(report["overlaps"], group_of, include=active)
    return {"status": "ok", "reason": None, **layer}


@app.get("/graph/search")
def graph_search(q: str = Query(..., min_length=1, max_length=200), limit: int = 20) -> dict:
    """Nodes in the selected sources and repositories whose label, ID or path match `q`."""
    _, index = _evidence_graph()
    selection = _load_cluster_selection()
    sel_sources = selection.get("sources", ["local", "sharepoint", "onenote"])
    sel_clusters = selection.get("clusters")

    def allowed(node: dict) -> bool:
        return is_visible_signal_node(node, include_low_signal=True) and _is_node_selected(node, sel_sources, sel_clusters)

    matches = index.search(q, allowed=allowed, preferred=is_visible_signal_node, limit=max(1, min(50, limit)))
    return {
        "query": q,
        "results": [
            {
                "id": m.node["id"],
                "label": m.node.get("label", m.node["id"]),
                "type": m.node.get("file_type", "code"),
                "repo": _node_workspace_label(m.node),
                "relative_path": "/".join(_node_relative_source_parts(m.node)) or m.node.get("source_file", ""),
                "source_location": m.node.get("source_location", ""),
                "signal_tier": m.node.get("signal_tier", "evidence"),
                "exact": m.exact,
            }
            for m in matches
        ],
    }


@app.get("/graph/node")
def graph_node(node_id: str) -> dict:
    """One node with its source excerpt, purpose and decision context."""
    _, index = _evidence_graph()
    node = index.nodes.get(node_id)
    if node is None or str(node.get("signal_tier") or "") == "excluded":
        raise HTTPException(status_code=404, detail=f"Node not in the active graph: {node_id}")
    return _evidence_node_detail(dict(node), _map_decision_overlay_context())


# ---------------------------------------------------------------------------
# Decision ledger
# ---------------------------------------------------------------------------

def _decision_deps() -> DecisionDeps:
    return DecisionDeps(
        supabase_client=lambda: _supabase_client,
        decisions_file=lambda: DECISIONS_FILE,
        write_json_atomic=write_json_atomic,
    )


def _load_decisions() -> list[dict]:
    return _route_load_decisions(_decision_deps())


def _save_decisions(decisions: list[dict]) -> None:
    _route_save_decisions(decisions, _decision_deps())


def _upsert_decision(record: dict) -> None:
    """Persist a single decision record to the active backend."""
    _route_upsert_decision(record, _decision_deps())


def list_decisions(request: Request):
    return list_decisions_response(
        request,
        load_records=_load_decisions,
        etag=_etag,
        track_device=_track_device,
    )

def create_decision(req: CreateDecisionRequest, request: Request) -> dict:
    return create_decision_record(req, request, upsert_record=_upsert_decision)

def patch_decision(decision_id: str, req: PatchDecisionRequest) -> dict:
    return patch_decision_record(
        decision_id,
        req,
        load_records=_load_decisions,
        upsert_record=_upsert_decision,
    )


app.include_router(create_decisions_router(
    load_records=_load_decisions,
    upsert_record=_upsert_decision,
    etag=_etag,
    track_device=_track_device,
))


# ---------------------------------------------------------------------------
# Recommendation queue
# ---------------------------------------------------------------------------

RECOMMENDATIONS_DIR = WORKSPACE_STATE / "recommendations"
ACTION_QUEUE_DIR     = WORKSPACE_STATE / "action-queue"
NOTES_DIR            = WORKSPACE_STATE / "notes"
RECOMMEND_MODEL_DEFAULT = _config.RECOMMEND_MODEL_DEFAULT
SEMANTIC_MODEL_DEFAULT = _config.SEMANTIC_MODEL_DEFAULT
OLLAMA_KEEP_ALIVE = _config.OLLAMA_KEEP_ALIVE
GRAPH_REBUILD_TIMEOUT = _config.GRAPH_REBUILD_TIMEOUT
GRAPH_ESCALATION_ENABLED = _config.GRAPH_ESCALATION_ENABLED
GRAPH_ESCALATION_BACKEND = _config.GRAPH_ESCALATION_BACKEND
GRAPH_ESCALATION_MODEL = _config.GRAPH_ESCALATION_MODEL
GRAPH_ESCALATION_MODE = _config.GRAPH_ESCALATION_MODE
GRAPH_ESCALATION_FILE_THRESHOLD = _config.GRAPH_ESCALATION_FILE_THRESHOLD
GRAPH_ESCALATION_ROOT_THRESHOLD = _config.GRAPH_ESCALATION_ROOT_THRESHOLD
GRAPH_ESCALATION_DECIDER_MODEL = _config.GRAPH_ESCALATION_DECIDER_MODEL
GRAPH_ESCALATION_DECIDER_TIMEOUT = _config.GRAPH_ESCALATION_DECIDER_TIMEOUT
GRAPH_ESCALATION_TIMEOUT = _config.GRAPH_ESCALATION_TIMEOUT
GRAPH_ESCALATION_API_TIMEOUT = _config.GRAPH_ESCALATION_API_TIMEOUT
GRAPH_ESCALATION_MAX_CONCURRENCY = _config.GRAPH_ESCALATION_MAX_CONCURRENCY

MODE_PROMPT_FILES: dict[str, str] = {
    "next-build": "recommend_ranked.txt",
    "archive-candidates": "recommend_archive.txt",
    "duplicates": "recommend_duplicates.txt",
}

RecommendationStatus = Literal["pending", "accepted", "rejected", "deferred"]


class GenerateRecommendationRequest(BaseModel):
    mode: Literal["next-build", "archive-candidates", "duplicates"]
    model: Optional[str] = None


class PatchRecommendationRequest(BaseModel):
    status: Optional[RecommendationStatus] = None


def _load_recommendations() -> list[dict]:
    if _supabase_client:
        resp = _supabase_client.table("recommendations").select("*").order("created_at", desc=True).execute()
        return resp.data or []
    if not RECOMMENDATIONS_DIR.exists():
        return []
    recs: list[dict] = []
    for f in RECOMMENDATIONS_DIR.glob("*.json"):
        try:
            recs.append(json.loads(f.read_text()))
        except Exception:
            pass
    return sorted(recs, key=lambda r: r.get("created_at", ""), reverse=True)


def _save_recommendation(rec: dict) -> None:
    if _supabase_client:
        _supabase_client.table("recommendations").upsert(rec).execute()
        return
    write_json_atomic(RECOMMENDATIONS_DIR / f"{rec['id']}.json", rec)


def _load_recommendation(rec_id: str) -> dict | None:
    if _supabase_client:
        resp = _supabase_client.table("recommendations").select("*").eq("id", rec_id).execute()
        return resp.data[0] if resp.data else None
    path = RECOMMENDATIONS_DIR / f"{rec_id}.json"
    if path.exists():
        try:
            return json.loads(path.read_text())
        except Exception:
            pass
    return None


def _recommendation_evidence_terms(rec: dict) -> list[str]:
    raw_items: list[object] = []
    raw_items.extend(rec.get("evidence") if isinstance(rec.get("evidence"), list) else [])
    action_plan = rec.get("action_plan") if isinstance(rec.get("action_plan"), dict) else {}
    raw_items.extend(action_plan.get("source_pairs") if isinstance(action_plan.get("source_pairs"), list) else [])
    overlap = rec.get("overlap") if isinstance(rec.get("overlap"), dict) else {}
    overlap_pairs = overlap.get("top_pairs", []) if isinstance(overlap.get("top_pairs"), list) else []
    for pair in overlap_pairs:
        raw_items.extend([pair.get("label_a"), pair.get("label_b"), pair.get("source"), pair.get("target")])

    terms: list[str] = []
    seen: set[str] = set()
    for raw in raw_items:
        text = str(raw or "").strip()
        if not text:
            continue
        for chunk in re.split(r"↔|<->|->|—", text):
            term = re.sub(r"\s*\(\d+%?\)\s*$", "", chunk).strip(" `[]")
            if term and term not in seen:
                terms.append(term)
                seen.add(term)
    return terms[:20]


def _compact_packet_node(node: dict) -> dict:
    return {
        "id": node.get("id", ""),
        "label": node.get("label", ""),
        "type": node.get("type", ""),
        "cluster": node.get("cluster", ""),
        "repo": node.get("repo", ""),
        "container": node.get("container", ""),
        "relative_path": node.get("relative_path", ""),
        "source_file": node.get("source_file", ""),
        "source_location": node.get("source_location", ""),
        "symbol": node.get("symbol", ""),
        "purpose": node.get("purpose", ""),
    }


def _packet_evidence_nodes(rec: dict) -> list[dict]:
    terms = _recommendation_evidence_terms(rec)
    if not terms:
        return []
    try:
        _, index = _evidence_graph()
    except HTTPException:
        return []

    visible = {node_id: node for node_id, node in index.nodes.items() if is_visible_signal_node(node)}
    by_label: dict[str, dict] = {}
    for node in visible.values():
        by_label.setdefault(str(node.get("label", "")), node)
    overlay_context = _map_decision_overlay_context()
    picked: list[dict] = []
    seen: set[str] = set()
    for term in terms:
        node = visible.get(term) or by_label.get(term)
        if not node or node["id"] in seen:
            continue
        picked.append(_compact_packet_node(_evidence_node_detail(dict(node), overlay_context)))
        seen.add(node["id"])
        if len(picked) >= 8:
            break
    return picked


def _related_packet_decisions(rec: dict, evidence_nodes: list[dict]) -> list[dict]:
    decisions = [d for d in _load_decisions() if d.get("status") == "active"]
    if not decisions:
        return []
    search_parts = [
        rec.get("title", ""),
        rec.get("summary", ""),
        rec.get("proposed_action", ""),
        rec.get("mode", ""),
    ]
    search_parts.extend(_recommendation_evidence_terms(rec))
    for node in evidence_nodes:
        search_parts.extend([node.get("id", ""), node.get("label", ""), node.get("cluster", ""), node.get("container", "")])
    haystack = " ".join(str(part).lower() for part in search_parts if part)

    related: list[dict] = []
    for decision in decisions:
        target = str(decision.get("target_id", "")).lower()
        label = str(decision.get("label", "")).lower()
        if target and (target in haystack or any(target == str(n.get("cluster", "")).lower() for n in evidence_nodes)):
            related.append(decision)
        elif label and label in haystack:
            related.append(decision)
    return related[:6]


def _packet_markdown(packet: dict) -> str:
    rec = packet["recommendation"]
    lines = [
        f"# Decision Packet: {rec.get('title', 'Recommendation')}",
        "",
        "## Evidence",
        "",
        rec.get("summary", ""),
        "",
    ]
    for node in packet["evidence"].get("nodes", []):
        path = node.get("relative_path") or node.get("source_file") or "unknown path"
        lines.append(f"- {node.get('label') or node.get('id')}: {node.get('repo') or 'unknown repo'} / {path}")
    dossier = packet["evidence"].get("overlap_dossier")
    if isinstance(dossier, dict) and dossier.get("evidence_summary"):
        lines += ["", "## Overlap Dossier", "", str(dossier["evidence_summary"])]
    lines += [
        "",
        "## Judgement",
        "",
        f"- Status: {packet['judgement'].get('recommendation_status')}",
        f"- Confidence: {packet['judgement'].get('confidence')}",
        f"- Risk: {packet['judgement'].get('risk')}",
        f"- Effort: {packet['judgement'].get('effort')}",
        "",
        "## Recommendation",
        "",
        rec.get("proposed_action", ""),
    ]
    plan = packet.get("recommendation_plan")
    if isinstance(plan, dict):
        lines += ["", f"Canonical target: {plan.get('canonical_target', 'not specified')}"]
        for step in plan.get("concrete_steps", []) if isinstance(plan.get("concrete_steps"), list) else []:
            lines.append(f"- {step}")
    lines += ["", "## Approval Gate", ""]
    for choice in packet.get("operator_choices", []):
        lines.append(f"- {choice}")
    return "\n".join(lines).strip() + "\n"


@app.get("/decision-packets/recommendations/{rec_id}")
def get_recommendation_decision_packet(rec_id: str) -> dict:
    rec = _load_recommendation(rec_id)
    if rec is None:
        raise HTTPException(status_code=404, detail=f"Recommendation {rec_id} not found.")
    rec = _annotate_recommendation_scope(rec)

    actions = [
        action for action in _load_all_actions()
        if action.get("source_recommendation_id") == rec_id
    ]
    evidence_nodes = _packet_evidence_nodes(rec)
    related_decisions = _related_packet_decisions(rec, evidence_nodes)
    rec_status = rec.get("status", "pending")
    queued_status = actions[0].get("status") if actions else None
    next_gate = (
        "Action has executed; review the result and rollback note in Work Queue."
        if queued_status == "executed"
        else "Action failed; review the failure and recovery note in Work Queue."
        if queued_status == "failed"
        else
        "Review dry-run output in Work Queue before approving execution."
        if queued_status == "dry-run-ready"
        else "Run dry-run in Work Queue before approving execution."
        if queued_status == "pending"
        else "Accept this recommendation before queueing an action."
        if rec_status != "accepted"
        else "Queue an action, then use Work Queue dry-run before execution."
    )

    packet = {
        "schema_version": "1.0",
        "packet_type": "recommendation-decision",
        "id": f"packet-{rec_id}",
        "created_at": datetime.now(tz=timezone.utc).isoformat(),
        "recommendation": rec,
        "evidence": {
            "nodes": evidence_nodes,
            "overlap": rec.get("overlap") if isinstance(rec.get("overlap"), dict) else None,
            "overlap_dossier": rec.get("overlap_dossier") if isinstance(rec.get("overlap_dossier"), dict) else None,
        },
        "judgement": {
            "recommendation_status": rec_status,
            "confidence": rec.get("confidence", 0.0),
            "risk": rec.get("risk", "unknown"),
            "effort": rec.get("effort", "unknown"),
            "model": rec.get("model", ""),
        },
        "recommendation_plan": rec.get("action_plan") if isinstance(rec.get("action_plan"), dict) else None,
        "decisions": {
            "related": related_decisions,
            "count": len(related_decisions),
        },
        "approval": {
            "queued_actions": actions,
            "queued_action_count": len(actions),
            "next_gate": next_gate,
            "execution_locked_to_work_queue": True,
        },
        "operator_choices": [
            "Record or update the decision rationale in the Decisions tab.",
            "Accept, defer, or reject the recommendation in this card.",
            "Queue accepted recommendations from this card.",
            "Run dry-run and approve execution only in Work Queue.",
        ],
    }
    packet["markdown"] = _packet_markdown(packet)
    return packet


def _safe_load_workspace_scope_profile() -> dict | None:
    try:
        return load_workspace_scope_profile(WORKSPACE_SCOPE_FILE)
    except Exception:
        return None


def _build_scope_context(summary: dict) -> dict:
    nodes = summary.get("nodes", []) if isinstance(summary.get("nodes"), list) else []
    signal = summary.get("signal_counts", {}) if isinstance(summary.get("signal_counts"), dict) else {}
    profile = _safe_load_workspace_scope_profile()
    included = [
        {
            "id": str(node.get("id", "")),
            "label": str(node.get("label") or node.get("id") or ""),
            "group_type": str(node.get("group_type") or "group"),
            "node_count": int(node.get("node_count") or 0),
        }
        for node in nodes[:12]
    ]
    excluded_paths: list[str] = []
    exclude_patterns: list[str] = []
    if profile:
        root = Path(str(profile.get("root") or ""))
        for raw_path in profile.get("excluded_paths", [])[:8]:
            path = Path(str(raw_path))
            try:
                excluded_paths.append(path.relative_to(root).as_posix())
            except Exception:
                excluded_paths.append(path.name or str(path))
        exclude_patterns = [
            str(pattern)
            for pattern in profile.get("exclude_patterns", [])
            if isinstance(pattern, str)
        ][:12]

    hidden_count = int(summary.get("hidden_node_count") or 0)
    scoped_excluded_count = int(summary.get("excluded_node_count") or 0)
    visible_nodes = int(summary.get("total_nodes") or 0)
    raw_estimate = visible_nodes + hidden_count + scoped_excluded_count
    estimated_hidden_tokens = max(0, (hidden_count + scoped_excluded_count) * 80)

    context = {
        "scope_name": str(profile.get("profile_name")) if profile else "Active Graph",
        "root": str(profile.get("root")) if profile else "",
        "included_context": included,
        "major_exclusions": {
            "excluded_paths": excluded_paths,
            "default_patterns": exclude_patterns,
            "hidden_low_signal_nodes": hidden_count,
            "scoped_excluded_nodes": scoped_excluded_count,
            "signal_counts": signal,
        },
        "token_savings": {
            "visible_nodes": visible_nodes,
            "estimated_raw_nodes": raw_estimate,
            "estimated_hidden_tokens_per_query": estimated_hidden_tokens,
            "basis": "Hidden low-signal and scoped-excluded graph nodes are kept out of default insight prompts.",
        },
    }
    return _attach_map_context(context, summary=summary)


def _active_map_identity(graph: dict | None = None, summary: dict | None = None) -> dict:
    graph = graph or _load_graph()
    graph_path = _graph_path()
    summary_node_count = None
    if isinstance(summary, dict) and summary.get("total_nodes") is not None:
        try:
            summary_node_count = int(summary.get("total_nodes") or 0)
        except Exception:
            summary_node_count = None
    return {
        "kind": "map",
        "graph_fingerprint": _graph_fingerprint(graph),
        "graph_path": graph_path,
        "graph_name": Path(graph_path).name,
        "graph_node_count": len(graph.get("nodes", [])),
        "summary_node_count": summary_node_count,
    }


def _attach_map_context(context: dict, summary: dict | None = None, graph: dict | None = None) -> dict:
    scoped = dict(context)
    try:
        scoped["map"] = _active_map_identity(graph=graph, summary=summary)
    except Exception:
        scoped["map"] = {"kind": "system", "graph_fingerprint": None}
    return scoped


def _recommendation_scope(rec: dict, current_map: dict | None = None) -> dict:
    context = rec.get("context") if isinstance(rec.get("context"), dict) else {}
    map_context = context.get("map") if isinstance(context.get("map"), dict) else {}
    stored_fingerprint = str(map_context.get("graph_fingerprint") or "")
    if not stored_fingerprint:
        return {
            "kind": "system",
            "label": "System recommendation",
            "matches_current_map": False,
            "graph_name": None,
        }

    current_map = current_map or {}
    current_fingerprint = str(current_map.get("graph_fingerprint") or "")
    graph_name = str(map_context.get("graph_name") or "Saved map")
    matches = bool(current_fingerprint and stored_fingerprint == current_fingerprint)
    return {
        "kind": "current_map" if matches else "other_map",
        "label": "Current map" if matches else f"Other map: {graph_name}",
        "matches_current_map": matches,
        "graph_name": graph_name,
        "graph_node_count": map_context.get("graph_node_count"),
    }


def _annotate_recommendation_scope(rec: dict, current_map: dict | None = None) -> dict:
    return {
        **rec,
        "scope": _recommendation_scope(rec, current_map=current_map),
    }


def _current_map_recommendations(recommendations: list[dict]) -> list[dict]:
    try:
        current_map = _active_map_identity()
    except Exception:
        return []
    return [
        rec
        for rec in recommendations
        if _recommendation_scope(rec, current_map=current_map).get("kind") == "current_map"
    ]


def _build_overlap_action_context() -> str:
    """The findings scan's top overlaps, worded as the agents' findings tool words them (budgeted)."""
    answer = _lookup_tools.run_query(_lookup_tools.FindingsRequest(kind="overlap", budget=800), LOOKUP_INDEX_FILE)
    if answer.status != "ok":
        return ""
    return "Overlap findings (ranked; candidates for review, not proof):\n" + answer.text()


def _build_graph_context(summary: dict) -> str:
    nodes = summary.get("nodes", [])
    edges = summary.get("edges", [])
    scope_context = _build_scope_context(summary)
    major_exclusions = scope_context["major_exclusions"]
    token_savings = scope_context["token_savings"]
    lines = [
        f"Workspace scope: {scope_context['scope_name']}",
        f"Included context: {len(nodes)} project/module groups, {summary.get('total_nodes', '?')} visible signal nodes.",
        (
            "Major exclusions: "
            f"{major_exclusions['hidden_low_signal_nodes']} hidden low-signal nodes, "
            f"{major_exclusions['scoped_excluded_nodes']} scoped-out nodes."
        ),
        (
            "Token-saving frame: "
            f"roughly {token_savings['estimated_hidden_tokens_per_query']} tokens of low-signal context "
            "are excluded from default insight prompts."
        ),
        "",
        "Included project areas (largest first):",
    ]
    for n in nodes[:20]:
        lines.append(
            f"  - {n.get('label') or n['id']} ({n['id']}): "
            f"{n.get('node_count', 0)} nodes, "
            f"group={n.get('group_type', 'group')}, type={n.get('dominant_type', 'code')}"
        )
    excluded_paths = major_exclusions.get("excluded_paths", [])
    if excluded_paths:
        lines.append("")
        lines.append("Explicitly excluded paths:")
        for path in excluded_paths[:8]:
            lines.append(f"  - {path}")
    default_patterns = major_exclusions.get("default_patterns", [])
    if default_patterns:
        lines.append("")
        lines.append(f"Default noisy path filters include: {', '.join(default_patterns[:10])}")
    if edges:
        lines.append("")
        lines.append(f"Top connections ({min(len(edges), 10)} of {len(edges)}):")
        for e in edges[:10]:
            lines.append(f"  - {e['source']} <-> {e['target']} ({e.get('weight', 0)} links)")
    overlap_context = _build_overlap_action_context()
    if overlap_context:
        lines.append("")
        lines.append(overlap_context)
    return "\n".join(lines)


def _build_decisions_context(decisions: list[dict]) -> str:
    active = [d for d in decisions if d.get("status") == "active"]
    if not active:
        return "No workspace decisions recorded yet."
    lines = ["Current decisions:"]
    for d in active:
        note = f" — {d['rationale']}" if d.get("rationale") else ""
        lines.append(f"  - {d['target_id']}: {d['classification']}{note}")
    return "\n".join(lines)


def _extract_json(text: str) -> dict:
    text = re.sub(r"```(?:json)?\s*", "", text).replace("```", "").strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        start = text.find("{")
        end = text.rfind("}") + 1
        if start >= 0 and end > start:
            try:
                return json.loads(text[start:end])
            except Exception:
                pass
    return {}


def _ollama_model_available(models: list[str], model: str) -> bool:
    candidate = model.strip()
    if not candidate:
        return False
    names = {item.strip() for item in models if item.strip()}
    if candidate in names:
        return True
    if ":" not in candidate and f"{candidate}:latest" in names:
        return True
    if candidate.endswith(":latest") and candidate[:-7] in names:
        return True
    return False


def _call_ollama(prompt: str, model: str, timeout: int = 120) -> str:
    import urllib.request as _req
    payload = json.dumps({
        "model": model,
        "prompt": prompt,
        "stream": False,
        "format": "json",
        "keep_alive": OLLAMA_KEEP_ALIVE,
    }).encode("utf-8")
    _ollama_base = os.environ.get("OLLAMA_URL", "http://localhost:11434")
    request = _req.Request(
        f"{_ollama_base}/api/generate",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with _req.urlopen(request, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8")).get("response", "")


@app.get("/recommendations")
def list_recommendations(request: Request):
    try:
        current_map = _active_map_identity()
    except Exception:
        current_map = None
    recs = [
        _annotate_recommendation_scope(rec, current_map=current_map)
        for rec in _load_recommendations()
    ]
    tag = _etag(recs)
    if request.headers.get("if-none-match") == tag:
        return Response(status_code=304)
    _track_device(getattr(request.state, "user_id", "local"))
    return JSONResponse(content=recs, headers={"ETag": tag})


@app.post("/recommendations/generate", status_code=201)
def generate_recommendation(req: GenerateRecommendationRequest, request: Request) -> dict:
    try:
        summary = graph_summary()
    except HTTPException:
        summary = {"nodes": [], "edges": [], "total_nodes": 0}
    decisions = _load_decisions()

    graph_ctx = _build_graph_context(summary)
    scope_context = _build_scope_context(summary)
    dec_ctx = _build_decisions_context(decisions)

    prompt_file = Path(__file__).parent / "prompts" / MODE_PROMPT_FILES[req.mode]
    if not prompt_file.exists():
        raise HTTPException(status_code=500, detail=f"Prompt template missing: {prompt_file.name}")

    template = prompt_file.read_text()
    prompt = template.replace("{graph_context}", graph_ctx).replace("{decisions_context}", dec_ctx)

    model = (req.model or RECOMMEND_MODEL_DEFAULT).strip()
    model_used = model
    parsed: dict = {}

    try:
        raw = _call_ollama(prompt, model)
        parsed = _extract_json(raw)
    except Exception:
        model_used = "graph-only"

    now = datetime.now(tz=timezone.utc).isoformat()
    rec: dict = {
        "id": str(uuid.uuid4()),
        "mode": req.mode,
        "title": parsed.get("title") or f"Recommendation: {req.mode}",
        "summary": parsed.get("summary") or "Ollama unavailable — graph context loaded but no synthesis available.",
        "evidence": parsed.get("evidence") if isinstance(parsed.get("evidence"), list) else [],
        "confidence": float(parsed.get("confidence") or 0.0),
        "risk": parsed.get("risk") or "unknown",
        "effort": parsed.get("effort") or "unknown",
        "proposed_action": parsed.get("proposed_action") or "",
        "status": "pending",
        "created_at": now,
        "updated_at": now,
        "model": model_used,
        "created_by": getattr(request.state, "user_id", "local"),
        "context": scope_context,
    }
    if isinstance(parsed.get("action_plan"), dict):
        rec["action_plan"] = parsed["action_plan"]
    _save_recommendation(rec)
    return _annotate_recommendation_scope(rec)


@app.patch("/recommendations/{rec_id}")
def patch_recommendation(rec_id: str, req: PatchRecommendationRequest) -> dict:
    rec = _load_recommendation(rec_id)
    if rec is None:
        raise HTTPException(status_code=404, detail=f"Recommendation {rec_id} not found.")
    now = datetime.now(tz=timezone.utc).isoformat()
    if req.status is not None:
        rec["status"] = req.status
    rec["updated_at"] = now
    _save_recommendation(rec)
    return _annotate_recommendation_scope(rec)


# ── Missions (Steady Work Mode — AG-003) ──────────────────────────────────

import threading as _threading  # noqa: E402

MISSIONS: dict[str, dict] = {}
_CANCEL_FLAGS: dict[str, _threading.Event] = {}
_MISSIONS_LOCK = _threading.Lock()

MISSION_PROMPT_MAP: dict[str, str] = {
    "archive-candidates": "recommend_archive.txt",
    "rank-builds":        "steady_rank_builds.txt",
    "weak-coverage":      "steady_weak_coverage.txt",
    "duplicates":         "recommend_duplicates.txt",
}

MISSION_MODE_MAP: dict[str, str] = {
    "archive-candidates": "archive-candidates",
    "rank-builds":        "next-build",
    "weak-coverage":      "next-build",
    "duplicates":         "duplicates",
}


def _mission_log(mission_id: str, msg: str) -> None:
    with _MISSIONS_LOCK:
        MISSIONS[mission_id]["log"].append(msg)


def _run_mission(mission_id: str, mission_type: str) -> None:
    cancel = _CANCEL_FLAGS[mission_id]

    def log(msg: str) -> None:
        _mission_log(mission_id, msg)

    def finish(status: str) -> None:
        with _MISSIONS_LOCK:
            MISSIONS[mission_id]["status"]      = status
            MISSIONS[mission_id]["finished_at"] = datetime.now(tz=timezone.utc).isoformat()

    try:
        log(f"Started mission: {mission_type}")

        if cancel.is_set():
            finish("cancelled")
            log("Cancelled before context load.")
            return

        log("Loading graph context…")
        try:
            summary = graph_summary()
        except HTTPException:
            summary = {"nodes": [], "edges": [], "total_nodes": 0}

        decisions = _load_decisions()
        graph_ctx = _build_graph_context(summary)
        scope_context = _build_scope_context(summary)
        dec_ctx   = _build_decisions_context(decisions)
        log(f"Context loaded: {summary.get('total_nodes', 0)} nodes, {len(decisions)} decisions.")

        if cancel.is_set():
            finish("cancelled")
            log("Cancelled before Ollama call.")
            return

        prompt_file = Path(__file__).parent / "prompts" / MISSION_PROMPT_MAP[mission_type]
        if not prompt_file.exists():
            finish("failed")
            log(f"Prompt template missing: {prompt_file.name}")
            return

        template = prompt_file.read_text()
        prompt   = template.replace("{graph_context}", graph_ctx).replace("{decisions_context}", dec_ctx)

        log(f"Calling Ollama ({RECOMMEND_MODEL_DEFAULT})…")
        model_used = RECOMMEND_MODEL_DEFAULT
        parsed: dict = {}
        try:
            raw    = _call_ollama(prompt, RECOMMEND_MODEL_DEFAULT, timeout=60)
            parsed = _extract_json(raw)
            log("Ollama returned structured output.")
        except Exception as exc:
            model_used = "graph-only"
            log(f"Ollama unavailable ({type(exc).__name__}); using graph-only card.")

        if cancel.is_set():
            finish("cancelled")
            log("Cancelled after Ollama call (card not saved).")
            return

        mode = MISSION_MODE_MAP.get(mission_type, "next-build")
        now  = datetime.now(tz=timezone.utc).isoformat()
        rec: dict = {
            "id":              str(uuid.uuid4()),
            "mode":            mode,
            "title":           parsed.get("title") or f"Mission: {mission_type}",
            "summary":         parsed.get("summary") or "Analysis complete; Ollama synthesis unavailable.",
            "evidence":        parsed.get("evidence") if isinstance(parsed.get("evidence"), list) else [],
            "confidence":      float(parsed.get("confidence") or 0.0),
            "risk":            parsed.get("risk") or "unknown",
            "effort":          parsed.get("effort") or "unknown",
            "proposed_action": parsed.get("proposed_action") or "",
            "status":          "pending",
            "created_at":      now,
            "updated_at":      now,
            "model":           model_used,
            "created_by":      "mission-agent",
            "context":         scope_context,
        }
        _save_recommendation(rec)

        with _MISSIONS_LOCK:
            MISSIONS[mission_id]["cards_generated"] += 1

        log(f"Card saved: {rec['title']}")
        finish("completed")

    except Exception as exc:
        with _MISSIONS_LOCK:
            MISSIONS[mission_id]["log"].append(f"Unexpected error: {exc}")
            MISSIONS[mission_id]["status"]      = "failed"
            MISSIONS[mission_id]["finished_at"] = datetime.now(tz=timezone.utc).isoformat()


MissionType = Literal["archive-candidates", "rank-builds", "weak-coverage", "duplicates"]


class StartMissionRequest(BaseModel):
    type: MissionType


@app.get("/missions")
def list_missions() -> list[dict]:
    with _MISSIONS_LOCK:
        return sorted(
            [{**m} for m in MISSIONS.values()],
            key=lambda m: m["started_at"],
            reverse=True,
        )


@app.post("/missions", status_code=201)
def start_mission(req: StartMissionRequest) -> dict:
    mission_id = str(uuid.uuid4())
    now = datetime.now(tz=timezone.utc).isoformat()
    mission: dict = {
        "id":              mission_id,
        "type":            req.type,
        "status":          "running",
        "log":             [],
        "cards_generated": 0,
        "started_at":      now,
        "finished_at":     None,
    }
    cancel = _threading.Event()
    with _MISSIONS_LOCK:
        MISSIONS[mission_id]      = mission
        _CANCEL_FLAGS[mission_id] = cancel
    thread = _threading.Thread(
        target=_run_mission, args=(mission_id, req.type), daemon=True
    )
    thread.start()
    with _MISSIONS_LOCK:
        return {**MISSIONS[mission_id]}


@app.get("/missions/{mission_id}")
def get_mission(mission_id: str) -> dict:
    with _MISSIONS_LOCK:
        if mission_id not in MISSIONS:
            raise HTTPException(status_code=404, detail=f"Mission {mission_id} not found.")
        return {**MISSIONS[mission_id]}


@app.post("/missions/{mission_id}/cancel")
def cancel_mission(mission_id: str) -> dict:
    with _MISSIONS_LOCK:
        if mission_id not in MISSIONS:
            raise HTTPException(status_code=404, detail=f"Mission {mission_id} not found.")
        cancel = _CANCEL_FLAGS.get(mission_id)
        if cancel is not None:
            cancel.set()
        if MISSIONS[mission_id]["status"] == "running":
            MISSIONS[mission_id]["status"]      = "cancelled"
            MISSIONS[mission_id]["finished_at"] = datetime.now(tz=timezone.utc).isoformat()
            MISSIONS[mission_id]["log"].append("Cancellation requested.")
        return {**MISSIONS[mission_id]}


# ── Action Queue (Approved Actions — AG-004) ──────────────────────────────


def _save_action(action: dict) -> None:
    if _supabase_client:
        _supabase_client.table("actions").upsert(action).execute()
        return
    write_json_atomic(ACTION_QUEUE_DIR / f"{action['id']}.json", action)


def _load_action(action_id: str) -> dict | None:
    if _supabase_client:
        resp = _supabase_client.table("actions").select("*").eq("id", action_id).execute()
        return resp.data[0] if resp.data else None
    path = ACTION_QUEUE_DIR / f"{action_id}.json"
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text())
    except Exception:
        return None


def _load_all_actions(status_filter: str | None = None) -> list[dict]:
    if _supabase_client:
        query = _supabase_client.table("actions").select("*").order("created_at", desc=True)
        if status_filter:
            query = query.eq("status", status_filter)
        resp = query.execute()
        return resp.data or []
    if not ACTION_QUEUE_DIR.exists():
        return []
    actions = []
    for p in sorted(ACTION_QUEUE_DIR.glob("*.json"), key=lambda x: x.stat().st_mtime, reverse=True):
        try:
            actions.append(json.loads(p.read_text()))
        except Exception:
            pass
    if status_filter:
        actions = [a for a in actions if a.get("status") == status_filter]
    return actions


def _build_note_content(action: dict) -> str:
    action_plan = action.get("action_plan") if isinstance(action.get("action_plan"), dict) else None
    lines = [
        f"# {action['rec_title']}",
        "",
        f"> Generated by Graphify Workspace Cockpit — {action['created_at'][:10]}",
        "",
        "## Summary",
        "",
        action.get("rec_summary", ""),
        "",
        "## Proposed Action",
        "",
        action.get("proposed_action_text", ""),
        "",
    ]
    if action_plan:
        lines += ["## Action Plan", ""]
        if action_plan.get("canonical_target"):
            lines += ["### Where", "", str(action_plan["canonical_target"]), ""]
        merge_sources = action_plan.get("merge_sources") if isinstance(action_plan.get("merge_sources"), list) else []
        if merge_sources:
            lines += ["### Sources", ""]
            for source in merge_sources:
                lines.append(f"- {source}")
            lines.append("")
        concrete_steps = action_plan.get("concrete_steps") if isinstance(action_plan.get("concrete_steps"), list) else []
        if concrete_steps:
            lines += ["### How", ""]
            for step in concrete_steps:
                lines.append(f"- {step}")
            lines.append("")
        savings = action_plan.get("savings_estimate") if isinstance(action_plan.get("savings_estimate"), dict) else {}
        if savings:
            lines += ["### Savings Estimate", ""]
            for key in ("duplicate_node_count", "affected_files", "semantic_edge_reduction", "rough_context_savings", "caveat"):
                if savings.get(key) is not None:
                    lines.append(f"- {key.replace('_', ' ')}: {savings[key]}")
            lines.append("")
        risks = action_plan.get("risks") if isinstance(action_plan.get("risks"), list) else []
        if risks:
            lines += ["### Risks", ""]
            for risk in risks:
                lines.append(f"- {risk}")
            lines.append("")
        acceptance = action_plan.get("acceptance_criteria") if isinstance(action_plan.get("acceptance_criteria"), list) else []
        if acceptance:
            lines += ["### Done When", ""]
            for item in acceptance:
                lines.append(f"- {item}")
            lines.append("")
        questions = action_plan.get("open_questions") if isinstance(action_plan.get("open_questions"), list) else []
        if questions:
            lines += ["### Open Questions", ""]
            for question in questions:
                lines.append(f"- {question}")
            lines.append("")
        if action_plan.get("rollback_note"):
            lines += ["### Rollback", "", str(action_plan["rollback_note"]), ""]
    if action.get("evidence"):
        lines += ["## Evidence", ""]
        for ev in action["evidence"]:
            lines.append(f"- {ev}")
        lines.append("")
    lines += [
        "---",
        "",
        f"*Action type: `{action['action_type']}`*  ",
        f"*Source recommendation: `{action['source_recommendation_id']}`*",
    ]
    return "\n".join(lines)


def _build_action_from_rec(rec: dict, created_by: str = "local") -> dict:
    mode         = rec.get("mode", "")
    action_type  = "tag_for_archive" if mode == "archive-candidates" else "create_note"
    action_id    = str(uuid.uuid4())
    safe_title   = re.sub(r"[^a-zA-Z0-9_-]", "_", rec.get("title", "note")[:40]).strip("_") or "note"
    filename     = f"{safe_title}_{action_id[:8]}.md"
    target_path  = str(NOTES_DIR / filename)
    target_rel   = f"workspace/state/notes/{filename}"
    now          = datetime.now(tz=timezone.utc).isoformat()
    return {
        "id":                        action_id,
        "source_recommendation_id":  rec["id"],
        "action_type":               action_type,
        "description":               f"{action_type.replace('_', ' ').title()}: {rec.get('title', '')}",
        "target_path":               target_path,
        "dry_run_command":           f"mkdir -p workspace/state/notes && cat > {target_rel}",
        "proposed_action_text":      rec.get("proposed_action", "").strip() or rec.get("title", ""),
        "evidence":                  rec.get("evidence", []),
        "rec_title":                 rec.get("title", ""),
        "rec_summary":               rec.get("summary", ""),
        "action_plan":               rec.get("action_plan") if isinstance(rec.get("action_plan"), dict) else None,
        "confidence":                rec.get("confidence", 0.0),
        "risk":                      rec.get("risk", "unknown"),
        "dry_run_preview":           None,
        "dry_run_at":                None,
        "approval_required":         True,
        "approved_at":               None,
        "executed_at":               None,
        "result":                    None,
        "rollback_note":             f"To undo: delete {target_rel}",
        "status":                    "pending",
        "created_at":                now,
        "updated_at":                now,
        "created_by":                created_by,
    }


@app.post("/recommendations/{rec_id}/queue", status_code=201)
def queue_recommendation(rec_id: str, request: Request) -> dict:
    rec = _load_recommendation(rec_id)
    if rec is None:
        raise HTTPException(status_code=404, detail=f"Recommendation {rec_id} not found.")
    if rec.get("status") != "accepted":
        raise HTTPException(status_code=422, detail="Only accepted recommendations can be queued.")
    action = _build_action_from_rec(rec, created_by=getattr(request.state, "user_id", "local"))
    _save_action(action)
    return action


def _to_uaos_envelope(actions: list[dict]) -> dict:
    """Transform executed action records into the UAOS mission envelope format."""
    now = datetime.now(tz=timezone.utc).isoformat()
    items = []
    for a in actions:
        evidence = a.get("evidence", [])
        desc = a.get("description", "")
        items.append({
            "id": a["id"],
            "source_recommendation_id": a.get("source_recommendation_id"),
            "action_type": a.get("action_type"),
            "description": desc,
            "rec_title": a.get("rec_title", ""),
            "rec_summary": a.get("rec_summary", ""),
            "evidence": evidence,
            "confidence": a.get("confidence", 0.0),
            "risk": a.get("risk", "unknown"),
            "proposed_action_text": a.get("proposed_action_text", ""),
            "action_plan": a.get("action_plan") if isinstance(a.get("action_plan"), dict) else None,
            "result": a.get("result"),
            "rollback_note": a.get("rollback_note"),
            "approved_at": a.get("approved_at"),
            "executed_at": a.get("executed_at"),
            "created_by": a.get("created_by", "adam"),
            "uaos_mission_hint": {
                "proposed_mission_title": desc,
                "stop_triggers": [
                    "stop before deleting files",
                    "stop before external commits",
                    "stop before mutating source outside workspace/state/",
                ],
                "approval_level": "A2",
                "files_in_scope": [e for e in evidence if "/" in str(e)],
                "non_goals": ["destructive action", "external service calls"],
            },
        })
    return {
        "schema_version": "1.0",
        "exported_at": now,
        "actions": items,
    }


@app.get("/actions")
def list_actions(
    request: Request,
    status: str | None = Query(default=None),
    format: str | None = Query(default=None),
):
    actions = _load_all_actions(status_filter=status)
    if format == "uaos":
        executed = [a for a in actions if a.get("status") == "executed"]
        return _to_uaos_envelope(executed)
    tag = _etag(actions)
    if request.headers.get("if-none-match") == tag:
        return Response(status_code=304)
    _track_device(getattr(request.state, "user_id", "local"))
    return JSONResponse(content=actions, headers={"ETag": tag})


@app.get("/actions/{action_id}")
def get_action(action_id: str) -> dict:
    action = _load_action(action_id)
    if action is None:
        raise HTTPException(status_code=404, detail=f"Action {action_id} not found.")
    return action


@app.post("/actions/{action_id}/dry-run")
def dry_run_action(action_id: str) -> dict:
    action = _load_action(action_id)
    if action is None:
        raise HTTPException(status_code=404, detail=f"Action {action_id} not found.")
    if action["status"] == "executed":
        raise HTTPException(status_code=422, detail="Action already executed.")

    target       = Path(action["target_path"])
    file_exists  = target.exists()
    content      = _build_note_content(action)

    now = datetime.now(tz=timezone.utc).isoformat()
    action["dry_run_preview"] = {
        "target_path":    str(target),
        "file_exists":    file_exists,
        "would_create":   not file_exists,
        "preview_content": content,
        "summary": (
            f"Would create {target.name} in workspace/state/notes/"
            if not file_exists
            else f"WARNING: {target.name} already exists — would overwrite."
        ),
    }
    action["dry_run_at"] = now
    action["status"]     = "dry-run-ready"
    action["updated_at"] = now
    _save_action(action)
    return action


class ExecuteActionRequest(BaseModel):
    confirmed: bool


@app.post("/actions/{action_id}/execute")
def execute_action(action_id: str, req: ExecuteActionRequest) -> dict:
    action = _load_action(action_id)
    if action is None:
        raise HTTPException(status_code=404, detail=f"Action {action_id} not found.")
    if action["status"] != "dry-run-ready":
        raise HTTPException(status_code=422, detail="Dry-run must be completed before execution.")
    if not req.confirmed:
        raise HTTPException(status_code=422, detail="confirmed must be true to execute.")

    now = datetime.now(tz=timezone.utc).isoformat()
    action["approved_at"] = now

    target  = Path(action["target_path"])
    preview = action.get("dry_run_preview") or {}
    content = preview.get("preview_content", _build_note_content(action))

    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content)
        action["result"] = {
            "success":      True,
            "file_created": str(target),
            "message":      f"Created {target.name}",
        }
        action["status"] = "executed"
    except Exception as exc:
        action["result"] = {
            "success": False,
            "message": str(exc),
        }
        action["status"] = "failed"

    action["executed_at"] = now
    action["updated_at"]  = now
    _save_action(action)
    return action


# ---------------------------------------------------------------------------
# Chunk Ten — Settings, Ollama status, graph upload
# ---------------------------------------------------------------------------

@app.get("/settings")
def get_settings() -> dict:
    graph_path = _graph_path()
    node_count = 0
    edge_count = 0
    try:
        data = _load_graph()
        node_count = len(data.get("nodes", []))
        edge_count = count_links(data)
    except Exception:
        pass
    return {
        "version": app.version,
        "graph_path": graph_path,
        "graph_name": Path(graph_path).name if graph_path else "No graph yet",
        "graph_configured": bool(graph_path),
        "node_count": node_count,
        "edge_count": edge_count,
        "state_dir": str(WORKSPACE_STATE),
        "api_key_required": bool(API_KEY),
        "graphify": get_graphify_status(),
        "storage": _storage_status(),
    }


@app.get("/status/ollama")
def ollama_status() -> dict:
    import urllib.request as _req2
    _ollama_base = os.environ.get("OLLAMA_URL", "http://localhost:11434")
    chat_model = str(_load_chat_config().get("model") or RECOMMEND_MODEL_DEFAULT).strip() or RECOMMEND_MODEL_DEFAULT
    try:
        with _req2.urlopen(f"{_ollama_base}/api/tags", timeout=3) as r:
            data = json.load(r)
            models = [m["name"] for m in data.get("models", [])]
            return {
                "connected": True,
                "models": models,
                "url": _ollama_base,
                "default_model": RECOMMEND_MODEL_DEFAULT,
                "chat_model": chat_model,
                "chat_model_available": _ollama_model_available(models, chat_model),
                "embedding_model": SEMANTIC_MODEL_DEFAULT,
                "embedding_model_available": _ollama_model_available(models, SEMANTIC_MODEL_DEFAULT),
            }
    except Exception as exc:
        return {
            "connected": False,
            "models": [],
            "url": _ollama_base,
            "default_model": RECOMMEND_MODEL_DEFAULT,
            "chat_model": chat_model,
            "chat_model_available": False,
            "embedding_model": SEMANTIC_MODEL_DEFAULT,
            "embedding_model_available": False,
            "error": str(exc),
        }


@app.post("/graph/upload", status_code=201)
async def upload_graph(file: UploadFile = File(...)) -> dict:
    """Accept a graph.json file, validate it, store it, and activate it without restart."""
    global _graph_cache, _summary_cache
    name = _safe_graph_upload_name(file.filename)

    content = await file.read(GRAPH_UPLOAD_MAX_BYTES + 1)
    if len(content) > GRAPH_UPLOAD_MAX_BYTES:
        limit_mib = GRAPH_UPLOAD_MAX_BYTES // (1024 * 1024)
        raise HTTPException(
            status_code=413,
            detail=f"Graph upload exceeds the {limit_mib} MiB limit.",
        )

    try:
        data = json.loads(content)
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=422, detail=f"Invalid JSON: {exc}") from exc
    try:
        normalized = normalize_graph(data, require_link_targets=True)
    except GraphValidationError as exc:
        raise HTTPException(status_code=422, detail=f"Invalid graph: {exc}") from exc

    graphs_root = GRAPHS_DIR.resolve()
    dest = (GRAPHS_DIR / name).resolve()
    try:
        dest.relative_to(graphs_root)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Graph filename is not safe.") from exc

    write_json_atomic(dest, normalized)
    _activate_rebuild_graph(dest)
    _graph_cache = None
    _summary_cache = {}
    return {
        "filename": name,
        "node_count": len(normalized["nodes"]),
        "link_count": len(normalized["links"]),
        "path": str(dest),
        "active": True,
    }


# ---------------------------------------------------------------------------
# Chunk Eleven — graph management, org settings
# ---------------------------------------------------------------------------

@app.get("/graphs")
def list_graphs() -> list[dict]:
    """Return all available graphs with their activation status."""
    active = _graph_path()
    graphs: list[dict] = []

    # Uploaded graphs in GRAPHS_DIR
    if GRAPHS_DIR.exists():
        for p in sorted(GRAPHS_DIR.glob("*.json"), key=lambda x: x.stat().st_mtime, reverse=True):
            graphs.append({
                "name": p.name,
                "path": str(p),
                "active": str(p) == active,
                "source": "uploaded",
                "uploaded_at": datetime.fromtimestamp(
                    p.stat().st_mtime, tz=timezone.utc
                ).isoformat(),
            })

    # Custom GRAPH_PATH env var not covered above
    active_path = Path(active) if active else None
    if active_path and not any(g["path"] == active for g in graphs) and active_path.is_file():
        graphs.insert(0, {
            "name": active_path.name,
            "path": active,
            "active": True,
            "source": "configured",
            "uploaded_at": None,
        })

    return graphs


def _graph_activation_candidate(name: str) -> Path:
    if not name or name in {".", ".."} or Path(name).name != name or "\\" in name:
        raise HTTPException(
            status_code=400,
            detail="Graph name must match a file name from the graph list.",
        )

    candidate = GRAPHS_DIR / name
    if candidate.is_file():
        return candidate

    raise HTTPException(status_code=404, detail=f"Graph '{name}' not found.")


@app.post("/graphs/{name}/activate")
def activate_graph(name: str) -> dict:
    """Switch the active graph by name. Must exist in GRAPHS_DIR."""
    global _graph_cache, _summary_cache
    candidate = _graph_activation_candidate(name)
    try:
        normalize_graph(json.loads(candidate.read_text(encoding="utf-8")), require_link_targets=True)
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=422, detail=f"Invalid JSON: {exc}") from exc
    except GraphValidationError as exc:
        raise HTTPException(status_code=422, detail=f"Invalid graph: {exc}") from exc
    _activate_rebuild_graph(candidate)
    _graph_cache = None
    _summary_cache = {}
    return {"activated": name, "path": str(candidate)}


@app.get("/settings/org")
def get_org_settings() -> dict:
    """Organisation-level view: active graph, Ollama, storage backend, last-seen devices."""
    graph_path = _graph_path()
    devices: dict = {}
    if DEVICES_FILE.exists():
        try:
            devices = json.loads(DEVICES_FILE.read_text())
        except Exception:
            pass
    return {
        "active_graph": (
            {
                "name": Path(graph_path).name,
                "path": graph_path,
            }
            if graph_path
            else None
        ),
        "ollama_url": os.environ.get("OLLAMA_URL", "http://localhost:11434"),
        "recommend_model_default": RECOMMEND_MODEL_DEFAULT,
        "semantic_model_default": SEMANTIC_MODEL_DEFAULT,
        "storage_backend": STORAGE_BACKEND,
        "storage": _storage_status(),
        "last_seen_devices": (
            [
                {"user": user, "last_seen": ts}
                for user, ts in sorted(devices.items(), key=lambda x: x[1], reverse=True)
            ]
            if graph_path
            else []
        ),
        "graph_stats": _graph_stats(),
    }


def _graph_stats() -> dict:
    """Token savings estimate: (raw_node_count × avg_tokens_per_node) - graph_summary_size."""
    try:
        data = _load_graph()
        raw_node_count = len(data.get("nodes", []))
        avg_tokens_per_node = 80
        # Summary compresses the graph to ~20 cluster groups on average
        summary_token_cost = 20 * avg_tokens_per_node
        tokens_saved = max(0, raw_node_count * avg_tokens_per_node - summary_token_cost)
        return {
            "raw_node_count": raw_node_count,
            "avg_tokens_per_node": avg_tokens_per_node,
            "estimated_tokens_saved_per_query": tokens_saved,
        }
    except Exception:
        return {"raw_node_count": 0, "avg_tokens_per_node": 80, "estimated_tokens_saved_per_query": 0}


# ---------------------------------------------------------------------------
# Chunk Fifteen — Rebuild graph trigger
# ---------------------------------------------------------------------------

import threading as _rebuild_threading  # noqa: E402


def _set_rebuild_error(exc: GraphifyServiceError, ts: str | None = None) -> None:
    _REBUILD_STATUS.update({
        "status": "error",
        "last_run": ts or datetime.now(tz=timezone.utc).isoformat(),
        "error": exc.message,
        "code": exc.code,
        "detail": exc.to_detail(),
    })


def _load_workspace_scope_for_rebuild() -> dict | None:
    try:
        return load_workspace_scope_profile(WORKSPACE_SCOPE_FILE)
    except WorkspaceScopeError as exc:
        raise GraphifyServiceError(
            "WORKSPACE_SCOPE_INVALID",
            str(exc),
            status_code=422,
        ) from exc


def _is_within_path(path: Path, parent: Path) -> bool:
    try:
        path.expanduser().resolve().relative_to(parent.expanduser().resolve())
        return True
    except ValueError:
        return False
    except Exception:
        return False


def _matches_rebuild_exclude(path: Path, root: Path, patterns: list[str]) -> bool:
    try:
        rel = path.resolve().relative_to(root.resolve()).as_posix()
    except Exception:
        rel = path.name
    candidate = f"{rel}/" if path.is_dir() else rel
    name = path.name
    for pattern in patterns:
        raw = str(pattern or "").strip()
        if not raw:
            continue
        normalized = raw.replace("\\", "/")
        if normalized.endswith("/"):
            marker = normalized.rstrip("/")
            parts = rel.split("/")
            if name == marker or marker in parts or candidate.startswith(normalized):
                return True
            continue
        if fnmatch.fnmatch(name, normalized) or fnmatch.fnmatch(rel, normalized):
            return True
    return False


def _estimate_rebuild_source_files(scan_roots: list[Path], profile: dict | None) -> dict:
    limit = max(GRAPH_ESCALATION_FILE_THRESHOLD * 2, GRAPH_ESCALATION_FILE_THRESHOLD + 1, 1)
    patterns = list((profile or {}).get("exclude_patterns") or DEFAULT_EXCLUDE_PATTERNS)
    excluded_paths = [
        Path(raw).expanduser().resolve()
        for raw in (profile or {}).get("excluded_paths", [])
        if isinstance(raw, str) and raw.strip()
    ]
    count = 0
    truncated = False
    for scan_root in scan_roots:
        try:
            root = scan_root.expanduser().resolve()
        except Exception:
            continue
        if any(root == excluded or _is_within_path(root, excluded) for excluded in excluded_paths):
            continue
        for current, dir_names, file_names in os.walk(root):
            current_path = Path(current)
            kept_dirs: list[str] = []
            for dir_name in dir_names:
                dir_path = current_path / dir_name
                if any(dir_path == excluded or _is_within_path(dir_path, excluded) for excluded in excluded_paths):
                    continue
                if _matches_rebuild_exclude(dir_path, root, patterns):
                    continue
                kept_dirs.append(dir_name)
            dir_names[:] = kept_dirs
            for file_name in file_names:
                file_path = current_path / file_name
                if _matches_rebuild_exclude(file_path, root, patterns):
                    continue
                count += 1
                if count >= limit:
                    return {"estimated_files": count, "truncated": True}
    return {"estimated_files": count, "truncated": truncated}


def _fallback_rebuild_route(estimate: dict, scan_root_count: int) -> tuple[str, str]:
    estimated_files = int(estimate.get("estimated_files") or 0)
    if scan_root_count > GRAPH_ESCALATION_ROOT_THRESHOLD:
        return (
            "elevated",
            f"{scan_root_count} scan roots exceed the local routing threshold of {GRAPH_ESCALATION_ROOT_THRESHOLD}.",
        )
    if estimated_files > GRAPH_ESCALATION_FILE_THRESHOLD:
        return (
            "elevated",
            f"{estimated_files} estimated source files exceed the local routing threshold of {GRAPH_ESCALATION_FILE_THRESHOLD}.",
        )
    return (
        "local",
        f"{estimated_files} estimated source files fit the local routing threshold.",
    )


def _decide_rebuild_route(scan_roots: list[Path], profile: dict | None) -> dict:
    estimate = _estimate_rebuild_source_files(scan_roots, profile)
    scan_root_count = len(scan_roots)
    base = {
        "route": "local",
        "enabled": GRAPH_ESCALATION_ENABLED,
        "configured": bool(GRAPH_ESCALATION_BACKEND),
        "backend": GRAPH_ESCALATION_BACKEND or None,
        "model": GRAPH_ESCALATION_MODEL or None,
        "decision_source": "config",
        "reason": "Graph escalation is disabled.",
        "estimated_files": estimate["estimated_files"],
        "estimate_truncated": estimate["truncated"],
        "scan_root_count": scan_root_count,
        "file_threshold": GRAPH_ESCALATION_FILE_THRESHOLD,
        "root_threshold": GRAPH_ESCALATION_ROOT_THRESHOLD,
    }
    if not GRAPH_ESCALATION_ENABLED:
        return base
    if not GRAPH_ESCALATION_BACKEND:
        return {
            **base,
            "decision_source": "config",
            "reason": "Graph escalation is enabled but GRAPH_ESCALATION_BACKEND is not configured.",
        }

    fallback_route, fallback_reason = _fallback_rebuild_route(estimate, scan_root_count)
    prompt = (
        "You are the local routing model for Graphify workspace graph generation. "
        "Choose whether the local AST-only graph build is enough, or whether this selection should be elevated "
        "to the configured Graphify semantic extraction backend. Return JSON only with keys route and reason. "
        "route must be either local or elevated. Prefer local for small, focused selections. Prefer elevated "
        "when the selection is broad, multi-root, likely to timeout locally, or needs semantic LLM extraction.\n"
        f"estimated_source_files={estimate['estimated_files']}\n"
        f"estimate_truncated={estimate['truncated']}\n"
        f"scan_root_count={scan_root_count}\n"
        f"local_file_threshold={GRAPH_ESCALATION_FILE_THRESHOLD}\n"
        f"local_root_threshold={GRAPH_ESCALATION_ROOT_THRESHOLD}\n"
        f"configured_elevation_backend={GRAPH_ESCALATION_BACKEND}\n"
    )
    try:
        raw = _call_ollama(
            prompt,
            GRAPH_ESCALATION_DECIDER_MODEL,
            timeout=GRAPH_ESCALATION_DECIDER_TIMEOUT,
        )
        parsed = _extract_json(raw)
        route = str(parsed.get("route") or "").strip().lower()
        if route not in {"local", "elevated"}:
            raise ValueError("routing model returned an invalid route")
        reason = str(parsed.get("reason") or "").strip()[:300]
        return {
            **base,
            "route": route,
            "decision_source": "ollama",
            "reason": reason or fallback_reason,
            "decider_model": GRAPH_ESCALATION_DECIDER_MODEL,
        }
    except Exception as exc:
        return {
            **base,
            "route": fallback_route,
            "decision_source": "heuristic",
            "reason": fallback_reason,
            "decider_model": GRAPH_ESCALATION_DECIDER_MODEL,
            "decider_error": type(exc).__name__,
        }


NO_CODE_FILES = "No code files found"  # what Graphify prints when a folder holds nothing it can read


def _graph_build_dir(folder: str | Path) -> Path:
    """Where a chosen folder's graph is built: the cockpit's own state, never the folder.

    The folder name keeps the directory readable; the hash of the full path keeps two
    folders with the same name apart.
    """
    resolved = Path(folder).expanduser().resolve()
    digest = hashlib.sha256(os.path.normcase(str(resolved)).encode("utf-8")).hexdigest()[:12]
    name = re.sub(r"[^A-Za-z0-9._-]+", "-", resolved.name).strip("-.")[:40] or "folder"
    return GRAPH_BUILDS_DIR / f"{name}-{digest}"


def _run_graphify_rebuild_command(
    target: str | Path,
    *,
    cwd: str | Path,
    route: dict,
    out_dir: Path | None = None,
) -> GraphifyCommandResult:
    if route.get("route") == "elevated":
        return run_graphify_extract(
            target,
            cwd=cwd,
            backend=GRAPH_ESCALATION_BACKEND,
            model=GRAPH_ESCALATION_MODEL or None,
            mode=GRAPH_ESCALATION_MODE or None,
            timeout=GRAPH_ESCALATION_TIMEOUT,
            api_timeout=GRAPH_ESCALATION_API_TIMEOUT,
            max_concurrency=GRAPH_ESCALATION_MAX_CONCURRENCY,
            no_cluster=True,
            out_dir=out_dir,
        )
    return run_graphify_update(target, cwd=cwd, timeout=GRAPH_REBUILD_TIMEOUT, out_dir=out_dir)


def _dedupe_raw_graphify_node_ids(graph: dict) -> dict:
    """Repair duplicate semantic ids in raw Graphify output before strict activation."""
    nodes = graph.get("nodes")
    if not isinstance(nodes, list):
        return graph

    used_ids: set[str] = set()
    seen_counts: Counter[str] = Counter()
    repaired_nodes: list[object] = []
    changed = False

    for raw_node in nodes:
        if not isinstance(raw_node, dict):
            repaired_nodes.append(raw_node)
            continue
        raw_id = raw_node.get("id")
        if not raw_id:
            repaired_nodes.append(raw_node)
            continue

        node_id = str(raw_id)
        seen_counts[node_id] += 1
        next_id = node_id
        if next_id in used_ids:
            changed = True
            index = seen_counts[node_id]
            next_id = f"{node_id}__duplicate_{index}"
            while next_id in used_ids:
                index += 1
                next_id = f"{node_id}__duplicate_{index}"
            node = dict(raw_node)
            node["id"] = next_id
            node.setdefault("original_graphify_id", node_id)
            repaired_nodes.append(node)
        else:
            repaired_nodes.append(raw_node)
        used_ids.add(next_id)

    if not changed:
        return graph
    repaired = dict(graph)
    repaired["nodes"] = repaired_nodes
    return repaired


def _filtered_scoped_graph_path(
    *,
    source_graph_path: Path,
    destination_path: Path,
    profile: dict,
    scan_root: Path,
) -> tuple[Path, dict]:
    raw_graph = _dedupe_raw_graphify_node_ids(json.loads(source_graph_path.read_text(encoding="utf-8")))
    graph = normalize_graph(raw_graph)
    filtered_graph, stats = filter_workspace_scope_graph(graph, profile, scan_root)
    normalized = normalize_graph(filtered_graph, require_link_targets=True)
    destination_path.parent.mkdir(parents=True, exist_ok=True)
    write_json_atomic(destination_path, normalized)
    return destination_path, stats


def _write_scoped_graph_metadata(
    graph_path: Path,
    *,
    profile: dict,
    scanned_root_count: int,
    removed_node_count: int,
    coverage: dict,
) -> None:
    graph = normalize_graph(json.loads(graph_path.read_text(encoding="utf-8")), require_link_targets=True)
    meta = graph.get("_meta")
    if not isinstance(meta, dict):
        meta = {}
    meta["workspace_scope"] = {
        "profile_name": profile.get("profile_name") or "Workspace Scope",
        "root": profile["root"],
        "included_paths": list(profile.get("included_paths") or []),
        "excluded_paths": list(profile.get("excluded_paths") or []),
        "scanned_root_count": scanned_root_count,
        "removed_node_count": removed_node_count,
        "coverage": coverage,
        "generated_at": datetime.now(tz=timezone.utc).isoformat(),
    }
    graph["_meta"] = meta
    write_json_atomic(graph_path, graph)


def _merge_normalized_graphs(graph_paths: list[str]) -> dict:
    merged_nodes: list[dict] = []
    merged_links: list[dict] = []
    used_ids: set[str] = set()
    seen_counts: Counter[str] = Counter()

    for graph_path in graph_paths:
        graph = normalize_graph(json.loads(Path(graph_path).read_text(encoding="utf-8")), require_link_targets=True)
        id_map: dict[str, str] = {}
        for raw_node in graph["nodes"]:
            node = dict(raw_node)
            node_id = str(node["id"])
            seen_counts[node_id] += 1
            next_id = node_id
            if next_id in used_ids:
                index = seen_counts[node_id]
                next_id = f"{node_id}__duplicate_{index}"
                while next_id in used_ids:
                    index += 1
                    next_id = f"{node_id}__duplicate_{index}"
                node["id"] = next_id
                node.setdefault("original_graphify_id", node_id)
            used_ids.add(next_id)
            id_map[node_id] = next_id
            merged_nodes.append(node)

        for raw_link in graph["links"]:
            link = dict(raw_link)
            source = id_map.get(str(link["source"]), str(link["source"]))
            target = id_map.get(str(link["target"]), str(link["target"]))
            link["source"] = source
            link["target"] = target
            merged_links.append(link)

    return normalize_graph({"nodes": merged_nodes, "links": merged_links}, require_link_targets=True)


def _merge_graph_outputs(graph_paths: list[str], out_path: Path) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if len(graph_paths) == 1:
        import shutil
        shutil.copy(graph_paths[0], str(out_path))
        return
    write_json_atomic(out_path, _merge_normalized_graphs(graph_paths))


def _report_rebuild(phase: str, folder: str | None, number: int | None, total: int | None) -> None:
    """What the running rebuild is on: the phase (map, index or copies) and the folder with its number."""
    _REBUILD_STATUS["progress"] = {"phase": phase, "folder": folder, "number": number, "total": total}


def _skip_reason(exc: Exception) -> str:
    """Why a chosen folder is not on the map, in words for the screen."""
    if not isinstance(exc, GraphifyServiceError):
        return str(exc)
    if exc.code == GRAPHIFY_TIMEOUT:
        return (f"reading it took longer than the limit of {GRAPH_REBUILD_TIMEOUT / 60:g} minutes"
                " (GRAPH_REBUILD_TIMEOUT sets the limit)")
    if NO_CODE_FILES in f"{exc.stdout or ''}{exc.stderr or ''}":  # Graphify exits with an error for an empty folder
        return _map_refresh.NOTHING_TO_MAP
    return f"{exc.code}: {exc.message}"


def _build_scoped_folder(scan_root: Path, destination: Path, profile: dict, route: dict) -> tuple[Path | None, int, str]:
    """One chosen folder's filtered graph, how many items the filter removed, and why it was skipped (or "")."""
    try:
        build_dir = _graph_build_dir(scan_root)
        _run_graphify_rebuild_command(str(scan_root), cwd=scan_root, route=route, out_dir=build_dir)
        source_graph_path = build_dir / "graph.json"
        if not source_graph_path.exists():
            return None, 0, "no graph.json produced"
        filtered_path, stats = _filtered_scoped_graph_path(
            source_graph_path=source_graph_path, destination_path=destination, profile=profile, scan_root=scan_root,
        )
    except Exception as exc:  # one folder must not stop the others; the reason is shown on the map
        return None, 0, _skip_reason(exc)
    if not stats["kept_node_count"]:
        return None, int(stats["removed_node_count"]), _map_refresh.NOTHING_TO_MAP
    return filtered_path, int(stats["removed_node_count"]), ""


def _refresh_lookup_for(folders: list[_map_refresh.ChosenFolder], profile: dict) -> dict[str, str]:
    """The lookup index and copy check for the folders just mapped; the problems by folder path."""
    def semantic(earlier: str) -> _findings_store.SemanticTier | None:
        if earlier == "off":
            return None  # the last check did not compare meaning, so this one does not either
        model = earlier.split(", threshold", 1)[0] if ", threshold" in earlier else SEMANTIC_MODEL_DEFAULT
        url = os.environ.get("OLLAMA_URL", _semantic_findings.DEFAULT_OLLAMA_URL)
        return _semantic_findings.make_tier(LOOKUP_INDEX_FILE, url, model)

    return _map_refresh.refresh_lookup(
        LOOKUP_INDEX_FILE, folders, excluded=[Path(path) for path in profile.get("excluded_paths") or []],
        semantic=semantic, write_json=write_json_atomic, report=_report_rebuild,
    )


def _run_scoped_rebuild(profile: dict, repo_root: Path, route: dict) -> list[str]:
    """Build each chosen folder's graph and merge them, then bring the lookup index and copy check up to
    date for the same folders. Return the folders skipped, with why."""
    scan_roots = workspace_scope_scan_roots(profile)
    if not scan_roots:
        raise GraphifyServiceError(
            "WORKSPACE_SCOPE_EMPTY",
            "Saved workspace scope has no included directories to scan.",
            status_code=422,
        )

    scoped_graph_dir = repo_root / "graphify-out" / "scoped"
    folders: list[_map_refresh.ChosenFolder] = []
    skipped: list[dict] = []
    removed_node_count = 0
    for index, scan_root in enumerate(scan_roots, start=1):
        _report_rebuild("map", scan_root.name, index, len(scan_roots))
        graph_path, removed, reason = _build_scoped_folder(
            scan_root, scoped_graph_dir / f"{index:03d}-{scan_root.name}.json", profile, route,
        )
        removed_node_count += removed
        folders.append(_map_refresh.ChosenFolder(scan_root, graph_path, _graph_build_dir(scan_root)))
        if reason:
            skipped.append({"path": str(scan_root), "name": scan_root.name, "reason": reason})

    graph_paths = [str(folder.graph) for folder in folders if folder.graph is not None]
    skipped_lines = [f"{item['name']}: {item['reason']}" for item in skipped]
    if not graph_paths:
        raise GraphifyServiceError("WORKSPACE_SCOPE_REBUILD_EMPTY", skipped_lines[0], status_code=503)

    # A folder both chosen and excluded is not read; say so rather than leave it out unmentioned.
    skipped += [
        {"path": path, "name": Path(path).name, "reason": "excluded on Scope"}
        for path in profile.get("included_paths") or []
        if not any(Path(path) == root or _is_within_path(Path(path), root) for root in scan_roots)
    ]
    coverage = {"mapped": [str(folder.path) for folder in folders if folder.graph is not None], "skipped": skipped}
    out_path = repo_root / "graphify-out" / "merged-graph.json"

    def save_metadata() -> None:
        _write_scoped_graph_metadata(
            out_path, profile=profile, scanned_root_count=len(graph_paths),
            removed_node_count=removed_node_count, coverage=coverage,
        )

    _merge_graph_outputs(graph_paths, out_path)
    save_metadata()
    _activate_rebuild_graph(out_path)
    # The map is saved and active from here on: a problem with the lookup is reported, never a lost map.
    problems = _refresh_lookup_for(folders, profile)
    if problems:
        coverage["lookup_problems"] = problems
        save_metadata()
        _REBUILD_STATUS["lookup_problems"] = [
            f"{Path(path).name}: {problem}" if path else problem for path, problem in problems.items()
        ]
    return skipped_lines


def _run_rebuild() -> None:
    global _graph_cache, _summary_cache
    _REBUILD_STATUS.update({
        "status": "running",
        "error": None,
        "code": None,
        "detail": None,
        "route": "evaluating",
        "escalation": None,
        "skipped": [],
        "progress": None,
        "lookup_problems": [],
    })
    skipped: list[str] = []
    try:
        repo_root = _REPO_ROOT
        workspace_scope_profile = _load_workspace_scope_for_rebuild()
        scan_dirs = _load_scan_dirs()
        if workspace_scope_profile is not None:
            scan_roots = workspace_scope_scan_roots(workspace_scope_profile)
        elif scan_dirs:
            scan_roots = [Path(d).expanduser().resolve() for d in scan_dirs]
        else:
            scan_roots = [repo_root]
        route = _decide_rebuild_route(scan_roots, workspace_scope_profile)
        _REBUILD_STATUS.update({"route": route["route"], "escalation": route})

        if workspace_scope_profile is not None:
            skipped = _run_scoped_rebuild(workspace_scope_profile, repo_root, route)
        elif not scan_dirs:
            # Default: scan just this repo
            result = _run_graphify_rebuild_command(".", cwd=repo_root, route=route)
            ts = datetime.now(tz=timezone.utc).isoformat()
            if result.returncode != 0:
                _REBUILD_STATUS.update({
                    "status": "error",
                    "last_run": ts,
                    "error": result.stderr[:500],
                    "code": None,
                    "detail": None,
                })
                return
        else:
            # Scan each configured directory, then merge all graphs
            graph_paths: list[str] = []
            scan_errors: list[str] = []
            for d in scan_dirs:
                try:
                    build_dir = _graph_build_dir(d)
                    _run_graphify_rebuild_command(d, cwd=d, route=route, out_dir=build_dir)
                    candidate = build_dir / "graph.json"
                    if candidate.exists():
                        graph_paths.append(str(candidate))
                except GraphifyServiceError as exc:
                    scan_errors.append(f"{Path(d).name}: {exc.code}: {exc.message}")
            ts = datetime.now(tz=timezone.utc).isoformat()
            if not graph_paths:
                reason = scan_errors[0] if scan_errors else "No graphs produced by configured scan directories"
                _REBUILD_STATUS.update({
                    "status": "error",
                    "last_run": ts,
                    "error": reason,
                    "code": None,
                    "detail": None,
                })
                return
            out_path = repo_root / "graphify-out" / "merged-graph.json"
            try:
                _merge_graph_outputs(graph_paths, out_path)
            except GraphifyServiceError as exc:
                _REBUILD_STATUS.update({
                    "status": "error",
                    "last_run": ts,
                    "error": exc.message,
                    "code": exc.code,
                    "detail": exc.to_detail(),
                })
                return
            # Activate the merged graph
            _activate_rebuild_graph(out_path)

        _graph_cache = None
        _summary_cache = {}
        _REBUILD_STATUS.update({
            "status": "complete",
            "last_run": datetime.now(tz=timezone.utc).isoformat(),
            "error": None,
            "code": None,
            "detail": None,
            "route": route["route"],
            "escalation": route,
            "skipped": skipped,
            "progress": None,
        })
    except GraphifyServiceError as exc:
        _set_rebuild_error(exc)
    except Exception as exc:
        ts = datetime.now(tz=timezone.utc).isoformat()
        _REBUILD_STATUS.update({
            "status": "error",
            "last_run": ts,
            "error": str(exc),
            "code": None,
            "detail": None,
        })


@app.post("/graph/rebuild", status_code=202)
def trigger_rebuild() -> dict:
    """Trigger a background graphify update rebuild. Returns 202 immediately."""
    if _REBUILD_STATUS.get("status") == "running":
        raise HTTPException(status_code=409, detail="Rebuild already in progress.")
    graphify_status = get_graphify_status(include_version=False)
    if not graphify_status["available"]:
        raise HTTPException(
            status_code=503,
            detail={
                "code": graphify_status.get("code") or GRAPHIFY_MISSING,
                "message": graphify_status.get("message") or "Graphify CLI is not available.",
            },
        )
    t = _rebuild_threading.Thread(target=_run_rebuild, daemon=True)
    t.start()
    return {"status": "running"}


@app.get("/graph/rebuild/status")
def rebuild_status() -> dict:
    """Return current rebuild status and last run timestamp."""
    return {
        "status": _REBUILD_STATUS.get("status", "idle"),
        "last_run": _REBUILD_STATUS.get("last_run"),
        "error": _REBUILD_STATUS.get("error"),
        "code": _REBUILD_STATUS.get("code"),
        "detail": _REBUILD_STATUS.get("detail"),
        "route": _REBUILD_STATUS.get("route"),
        "escalation": _REBUILD_STATUS.get("escalation"),
        "skipped": _REBUILD_STATUS.get("skipped") or [],
        "progress": _REBUILD_STATUS.get("progress") if _REBUILD_STATUS.get("status") == "running" else None,
        "lookup_problems": _REBUILD_STATUS.get("lookup_problems") or [],
    }


def _load_scan_dirs() -> list[str]:
    if SCAN_DIRS_FILE.exists():
        try:
            return json.loads(SCAN_DIRS_FILE.read_text())
        except Exception:
            pass
    return []


def _save_scan_dirs(dirs: list[str]) -> None:
    write_json_atomic(SCAN_DIRS_FILE, dirs)


@app.get("/graph/scan-dirs")
def get_scan_dirs() -> dict:
    """Return the list of directories currently configured for graphify scanning."""
    return {"dirs": _load_scan_dirs()}


class ScanDirBody(BaseModel):
    path: str


@app.post("/graph/scan-dirs", status_code=201)
def add_scan_dir(body: ScanDirBody) -> dict:
    """Add a directory to the scan list. Path must exist on disk."""
    p = Path(body.path).expanduser().resolve()
    if not p.is_dir():
        raise HTTPException(status_code=422, detail=f"Not a directory: {p}")
    dirs = _load_scan_dirs()
    sp = str(p)
    if sp not in dirs:
        dirs.append(sp)
        _save_scan_dirs(dirs)
    return {"dirs": dirs}


@app.delete("/graph/scan-dirs")
def remove_scan_dir(body: ScanDirBody) -> dict:
    """Remove a directory from the scan list."""
    p = str(Path(body.path).expanduser().resolve())
    dirs = [d for d in _load_scan_dirs() if str(Path(d).resolve()) != p]
    _save_scan_dirs(dirs)
    return {"dirs": dirs}


class CreateOverlapRecommendationRequest(BaseModel):
    fingerprint: str = Field(min_length=1, max_length=200)
    triage_result: Optional[dict] = None


class TriageOverlapRequest(BaseModel):
    fingerprint: str = Field(min_length=1, max_length=200)
    model: Optional[str] = None


_METHOD_TEXT = {
    "exact_file": "identical files",
    "exact_section": "identical Markdown sections",
    "token_clone": "a copied block of code",
    "near_duplicate": "near-duplicate documents",
    "semantic": "documents with similar meaning (local embeddings)",
    "folder_copy": "copies of one project folder",
}


@dataclasses.dataclass(frozen=True)
class OverlapSubject:
    """A stored overlap finding, shaped for the triage prompt, the fallback dossier and the action plan.

    Side A is the first location; side B is the second, or the rest when there are more.
    """

    fingerprint: str
    method: str
    detail: str
    action: str
    handles: tuple[str, ...]
    cluster_a: str
    cluster_b: str
    edge_count: int  # locations besides the first
    avg_similarity: float  # the finding's score
    top_pairs: list[dict]
    triage_result: Optional[dict] = None


def _load_overlap_subject(fingerprint: str) -> OverlapSubject:
    conn = _lookup_query.open_index(LOOKUP_INDEX_FILE)
    try:
        finding = _lookup_query.stored_finding(conn, fingerprint)
    finally:
        if conn is not None:
            conn.close()
    if finding is None or finding["kind"] != "overlap":
        raise HTTPException(status_code=404, detail=f"No stored overlap finding {fingerprint!r}; run a findings scan.")
    if finding["method"] == _findings_store.FOLDER_COPY:
        # Its locations are whole folders, some in metadata-only roots: nothing in them may be read for a triage.
        raise HTTPException(status_code=409, detail="Folder copies are reviewed under Working copies, not triaged.")
    locations = finding["locations"]
    first, others = locations[0], locations[1:]
    top_pairs = [
        {
            "label_a": first["handle"],
            "label_b": other["handle"],
            "file_a": f"{first['repo']}:{first['path']}",
            "file_b": f"{other['repo']}:{other['path']}",
            "similarity": finding["score"],
            "same_name": first["path"].rsplit("/", 1)[-1] == other["path"].rsplit("/", 1)[-1],
        }
        for other in others[:6]
    ]
    side_b = others[0]["handle"] if len(others) == 1 else f"{others[0]['handle']} and {len(others) - 1} more"
    return OverlapSubject(
        fingerprint=fingerprint, method=finding["method"], detail=finding["detail"], action=finding["action"],
        handles=tuple(loc["handle"] for loc in locations), cluster_a=first["handle"], cluster_b=side_b,
        edge_count=len(others), avg_similarity=float(finding["score"]), top_pairs=top_pairs,
    )


def _truncate_text(value: object, max_len: int) -> str:
    text = str(value or "").strip()
    if len(text) <= max_len:
        return text
    return text[: max_len - 1].rstrip() + "…"


def _bounded_text_list(value: object, *, max_items: int = 5, max_len: int = 180) -> list[str]:
    if not isinstance(value, list):
        return []
    items: list[str] = []
    for raw in value:
        text = _truncate_text(raw, max_len)
        if text:
            items.append(text)
        if len(items) >= max_items:
            break
    return items


def _overlap_pair_name(pair: dict) -> str:
    left = pair.get("label_a") or pair.get("source") or "left side"
    right = pair.get("label_b") or pair.get("target") or "right side"
    return f"{left} ↔ {right}"


SEMANTIC_INSIGHT_KINDS = {
    "waste_duplicate",
    "gap_missing_bridge",
    "cross_app_similarity",
    "shared_pattern",
    "drift_risk",
    "intentional_reference",
    "low_value",
    "unknown",
}


def _bounded_score(value: object, fallback: float) -> float:
    try:
        score = float(value)
    except (TypeError, ValueError):
        score = fallback
    return round(min(1.0, max(0.0, score)), 2)


def _heuristic_overlap_insight(req: OverlapSubject, verdict: str = "related") -> dict:
    pairs = req.top_pairs[:6]
    same_name_count = sum(1 for pair in pairs if pair.get("same_name"))
    max_similarity = max((float(pair.get("similarity") or 0) for pair in pairs), default=req.avg_similarity)
    avg = max(0.0, min(1.0, float(req.avg_similarity or 0)))
    density_bonus = min(0.18, req.edge_count / 250)
    score = 0.35 + (avg * 0.32) + density_bonus
    if same_name_count:
        score += 0.16
    if max_similarity >= 0.94:
        score += 0.08
    if verdict == "duplicate":
        score += 0.12
    elif verdict == "reference":
        score -= 0.06

    if verdict == "duplicate" or same_name_count >= 2 or (same_name_count and max_similarity >= 0.88):
        insight_kind = "waste_duplicate"
        decision_impact = "Likely waste: choose a canonical owner or merge repeated content before the overlap spreads."
    elif verdict == "reference":
        insight_kind = "intentional_reference"
        decision_impact = "Likely intentional relationship: make the source-of-truth and reference direction explicit."
    elif req.edge_count >= 18 and avg >= 0.86:
        insight_kind = "cross_app_similarity"
        decision_impact = "Highly similar areas across applications: compare for shared interfaces, standards, or reusable knowledge."
    elif req.edge_count >= 8 and same_name_count == 0 and avg >= 0.80:
        insight_kind = "gap_missing_bridge"
        decision_impact = "Possible gap: related areas are close semantically but need an explicit bridge, owner, or integration decision."
    elif same_name_count:
        # Same-named material that wasn't strong enough for waste_duplicate is the
        # genuine drift case: shared artifact, copies diverging. Reserve drift for
        # this rather than firing on any sparse high-similarity pair.
        insight_kind = "drift_risk"
        decision_impact = "Drift risk: same-named material in different places is similar but not identical and may diverge unless one side owns the canonical wording or behavior."
    elif req.edge_count >= 4:
        insight_kind = "shared_pattern"
        decision_impact = "Shared pattern: likely reusable vocabulary or design that should be named if it matters across apps."
    else:
        insight_kind = "low_value"
        decision_impact = "Low immediate value: similarity appears too thin for a consolidation decision without more evidence."

    return {
        "insight_kind": insight_kind,
        "actionability_score": _bounded_score(score, 0.5),
        "decision_impact": decision_impact,
        "waste_signal": (
            f"{same_name_count} top pair(s) share filenames and max similarity is {round(max_similarity * 100)}%."
            if same_name_count
            else "No same-filename duplicate signal in the top pairs."
        ),
        "gap_signal": (
            "No same-name canonicality signal; inspect whether these related areas need a cross-reference or owner decision."
            if same_name_count == 0 and avg >= 0.80
            else "Gap signal is secondary to stronger duplicate/reference evidence."
        ),
        "cross_app_similarity": f"The findings scan reports {req.detail}.",
    }


def _path_container(path: object) -> str:
    parts = [part for part in str(path or "").replace("\\", "/").split("/") if part]
    if not parts:
        return "unknown"
    return "/".join(parts[:2]) if len(parts) > 1 else parts[0]


def _side_examples(top_pairs: list[dict], side: str) -> str:
    label_key = "label_a" if side == "a" else "label_b"
    file_key = "file_a" if side == "a" else "file_b"
    examples: list[str] = []
    for pair in top_pairs[:4]:
        label = str(pair.get(label_key) or "").strip()
        path = str(pair.get(file_key) or "").strip()
        if label and path:
            examples.append(f"{label} ({path})")
        elif label:
            examples.append(label)
        elif path:
            examples.append(path)
    return "; ".join(examples) if examples else "No concrete node examples were supplied."


def _fallback_overlap_dossier(req: OverlapSubject, verdict: str = "related") -> dict:
    pairs = req.top_pairs[:6]
    insight = _heuristic_overlap_insight(req, verdict)
    same_name_count = sum(1 for pair in pairs if pair.get("same_name"))
    max_pair = max(pairs, key=lambda pair: float(pair.get("similarity") or 0), default={})
    max_pct = round(float(max_pair.get("similarity") or req.avg_similarity or 0) * 100)
    avg_pct = round(req.avg_similarity * 100)

    similarities = [
        f"{_overlap_pair_name(pair)}: {_METHOD_TEXT.get(req.method, req.method)} "
        f"(score {round(float(pair.get('similarity') or 0) * 100)}%)"
        + (" and the same filename" if pair.get("same_name") else "")
        + "."
        for pair in pairs[:3]
    ]
    if not similarities:
        similarities = [f"{req.cluster_a} and {req.cluster_b} have overlapping graph terms, but no top pair details were supplied."]

    differences: list[str] = []
    for pair in pairs[:3]:
        left_container = _path_container(pair.get("file_a"))
        right_container = _path_container(pair.get("file_b"))
        if left_container != right_container:
            differences.append(f"Different containers: {left_container} versus {right_container}.")
        left_label = str(pair.get("label_a") or "").strip()
        right_label = str(pair.get("label_b") or "").strip()
        if left_label and right_label and left_label != right_label:
            differences.append(f"Different node names: {left_label} versus {right_label}.")
        if len(differences) >= 4:
            break
    if not differences:
        differences.append("No meaningful difference is visible from the overlap metadata alone.")

    canonicality_signals: list[str] = []
    if same_name_count:
        canonicality_signals.append(f"{same_name_count} top pair(s) share a filename, which is a strong duplicate/canonical-owner signal.")
    if req.avg_similarity >= 0.9:
        canonicality_signals.append(f"Average similarity is {avg_pct}%, so one side may be a redundant copy.")
    if max_pair:
        canonicality_signals.append(f"Highest-similarity pair is {_overlap_pair_name(max_pair)} at {max_pct}%.")
    if not canonicality_signals:
        canonicality_signals.append("Canonical ownership is not clear from graph data; compare recency, call sites, and owner intent before merging.")

    return {
        "verdict": verdict if verdict in ("duplicate", "reference", "related", "unknown") else "related",
        "confidence": round(min(0.85, max(0.35, req.avg_similarity)), 2),
        **insight,
        "reason": (
            f"{req.cluster_a} and {req.cluster_b}: {req.detail}. "
            f"The scan alone does not prove whether one side should replace the other."
        ),
        "action": "Inspect the named pairs, choose a canonical owner when duplication is confirmed, and preserve explicit references when both sides serve different jobs.",
        "evidence_summary": (
            f"The findings scan reports {req.detail} ({_METHOD_TEXT.get(req.method, req.method)}, score {avg_pct}%). "
            f"The top evidence points to {_overlap_pair_name(max_pair) if max_pair else 'the listed locations'}."
        ),
        "per_side_purpose": {
            "cluster_a": f"{req.cluster_a} appears to cover: {_side_examples(pairs, 'a')}",
            "cluster_b": f"{req.cluster_b} appears to cover: {_side_examples(pairs, 'b')}",
        },
        "similarities": similarities,
        "differences": differences[:5],
        "canonicality_signals": canonicality_signals[:5],
        "open_questions": [
            f"Which side is the intended long-term owner for this knowledge: {req.cluster_a} or {req.cluster_b}?",
            "Are these files duplicates, or is one an intentional summary/reference of the other?",
            "Would merging remove needed context for a specific workflow, repo, or operator?",
        ],
    }


def _normalize_overlap_triage(data: dict, req: OverlapSubject, model: str) -> dict:
    fallback = _fallback_overlap_dossier(req, str(data.get("verdict", "related")))
    verdict = str(data.get("verdict", fallback["verdict"]))
    if verdict not in ("duplicate", "reference", "related"):
        verdict = "related"

    insight_kind = str(data.get("insight_kind", fallback["insight_kind"]))
    if insight_kind not in SEMANTIC_INSIGHT_KINDS:
        insight_kind = fallback["insight_kind"]

    raw_per_side = data.get("per_side_purpose")
    per_side = fallback["per_side_purpose"]
    if isinstance(raw_per_side, dict):
        per_side = {
            "cluster_a": _truncate_text(raw_per_side.get("cluster_a") or raw_per_side.get(req.cluster_a) or per_side["cluster_a"], 320),
            "cluster_b": _truncate_text(raw_per_side.get("cluster_b") or raw_per_side.get(req.cluster_b) or per_side["cluster_b"], 320),
        }

    try:
        confidence = float(data.get("confidence", fallback["confidence"]))
    except (TypeError, ValueError):
        confidence = float(fallback["confidence"])

    return {
        "verdict": verdict,
        "confidence": round(min(1.0, max(0.0, confidence)), 2),
        "insight_kind": insight_kind,
        "actionability_score": _bounded_score(data.get("actionability_score"), fallback["actionability_score"]),
        "decision_impact": _truncate_text(data.get("decision_impact") or fallback["decision_impact"], 520),
        "waste_signal": _truncate_text(data.get("waste_signal") or fallback["waste_signal"], 360),
        "gap_signal": _truncate_text(data.get("gap_signal") or fallback["gap_signal"], 360),
        "cross_app_similarity": _truncate_text(data.get("cross_app_similarity") or fallback["cross_app_similarity"], 360),
        "reason": _truncate_text(data.get("reason") or fallback["reason"], 420),
        "action": _truncate_text(data.get("action") or fallback["action"], 520),
        "evidence_summary": _truncate_text(data.get("evidence_summary") or fallback["evidence_summary"], 520),
        "per_side_purpose": per_side,
        "similarities": _bounded_text_list(data.get("similarities"), max_items=5) or fallback["similarities"],
        "differences": _bounded_text_list(data.get("differences"), max_items=5) or fallback["differences"],
        "canonicality_signals": _bounded_text_list(data.get("canonicality_signals"), max_items=5) or fallback["canonicality_signals"],
        "open_questions": _bounded_text_list(data.get("open_questions"), max_items=5) or fallback["open_questions"],
        "model": model,
    }


def _unique_texts(values: list[object], limit: int = 8) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        text = str(value or "").strip()
        if not text or text in seen:
            continue
        seen.add(text)
        result.append(text)
        if len(result) >= limit:
            break
    return result


def _overlap_action_plan(req: OverlapSubject, verdict: str, proposed_action: str) -> dict:
    pairs = req.top_pairs[:6]
    triage = req.triage_result if isinstance(req.triage_result, dict) else {}
    insight_kind = str(triage.get("insight_kind") or "unknown")
    decision_impact = _truncate_text(triage.get("decision_impact") or "", 260)
    side_purpose = triage.get("per_side_purpose") if isinstance(triage.get("per_side_purpose"), dict) else {}
    open_questions = _bounded_text_list(triage.get("open_questions"), max_items=5)
    risks = _bounded_text_list(triage.get("risks"), max_items=5)

    files = _unique_texts(
        [p.get("file_a") for p in pairs] + [p.get("file_b") for p in pairs],
        limit=10,
    )
    pair_names = [_overlap_pair_name(p) for p in pairs[:5]]
    same_name_count = sum(1 for p in pairs if p.get("same_name"))

    if verdict == "duplicate":
        canonical_target = (
            f"Choose one canonical owner between {req.cluster_a} and {req.cluster_b}; "
            f"start with the side that is newer, more actively maintained, or closer to operator-facing docs."
        )
        concrete_steps = [
            f"Open the top {len(pair_names)} overlap pair(s) and compare source excerpts before editing.",
            "Select the canonical file or container and list the exact source files that will be merged into it.",
            "Move only non-duplicate detail into the canonical target; preserve useful links or history notes.",
            "Update references that still point to the merged-away wording or stale source.",
            "Re-run the findings scan to confirm the finding is gone.",
        ]
        default_risks = [
            "A merge could remove context that is intentionally repo-specific.",
            "Choosing the wrong canonical owner could make future maintenance less obvious.",
            "Cross-references may become stale if only text is merged.",
        ]
    elif verdict == "reference":
        canonical_target = (
            f"Keep both {req.cluster_a} and {req.cluster_b}; make the canonical source of truth explicit in the cross-reference."
        )
        concrete_steps = [
            "Identify which side is source-of-truth and which side is reference, summary, or implementation context.",
            "Add or update cross-links so the relationship is obvious from both sides.",
            "Remove only duplicated wording that creates maintenance drift.",
            "Add a short note explaining why both locations remain.",
            "Re-run overlap review and mark the pair documented if the relationship is intentional.",
        ]
        default_risks = [
            "The pair may be intentional but undocumented, so merging could damage useful context.",
            "Cross-references could create circular or noisy documentation if overdone.",
        ]
    else:
        canonical_target = (
            f"Do not merge yet; document the relationship between {req.cluster_a} and {req.cluster_b} and gather owner evidence."
        )
        concrete_steps = [
            "Review the top overlap pairs and decide whether they are same-problem, reference, or shared vocabulary.",
            "Name the different job each side performs.",
            "Add a lightweight relationship note where future operators will see it.",
            "Defer consolidation until a canonical owner is clear.",
        ]
        default_risks = [
            "Similar vocabulary could be mistaken for duplicate implementation.",
            "Deferring the decision could leave future operators with the same ambiguity.",
        ]

    if not risks:
        risks = default_risks

    acceptance_criteria = [
        "The canonical owner or intentional dual-owner relationship is written down.",
        "Every top overlap pair has been reviewed against its source path, not only its label.",
        "Any merged or retained content still preserves repo-specific context needed by an operator.",
        "A follow-up overlap check shows fewer duplicate signals or a documented reason to keep them.",
    ]

    if side_purpose:
        purpose_a = _truncate_text(side_purpose.get("cluster_a") or "", 180)
        purpose_b = _truncate_text(side_purpose.get("cluster_b") or "", 180)
        if purpose_a or purpose_b:
            concrete_steps.insert(
                1,
                f"Use the triage purpose notes as a starting hypothesis: {req.cluster_a}: {purpose_a or 'unknown'}; {req.cluster_b}: {purpose_b or 'unknown'}.",
            )
    if insight_kind != "unknown" and decision_impact:
        concrete_steps.insert(0, f"Use the insight category `{insight_kind}` as the review frame: {decision_impact}")

    return {
        "canonical_target": canonical_target,
        "merge_sources": files or pair_names,
        "concrete_steps": concrete_steps,
        "savings_estimate": {
            "duplicate_node_count": len(pair_names),
            "affected_files": len(files),
            "rough_context_savings": (
                f"Consolidating could remove up to {req.edge_count} extra "
                f"cop{'y' if req.edge_count == 1 else 'ies'} that agents and reviewers otherwise read separately."
            ),
            "caveat": "Estimate is directional only; verify by rerunning the findings scan after the actual edit.",
        },
        "risks": risks,
        "acceptance_criteria": acceptance_criteria,
        "rollback_note": "Keep the original files until review is accepted; rollback is to restore the pre-merge files and remove added cross-reference notes.",
        "open_questions": open_questions or [
            f"Which side should be treated as canonical: {req.cluster_a} or {req.cluster_b}?",
            "Is the overlap duplicate content, an intentional reference, or shared vocabulary?",
            "Who owns the follow-up edit after this recommendation is accepted?",
        ],
        "source_pairs": pair_names,
        "same_name_count": same_name_count,
        "insight_kind": insight_kind,
        "proposed_action": proposed_action,
    }


OverlapWorkflowStatus = Literal["untriaged", "triaged", "task-created", "dismissed"]


class PatchOverlapStatusRequest(BaseModel):
    status: OverlapWorkflowStatus
    cluster_a: Optional[str] = None
    cluster_b: Optional[str] = None
    triage_result: Optional[dict] = None
    recommendation_id: Optional[str] = None


def _load_overlap_statuses() -> dict[str, dict]:
    return _copy_report.load_reviews(OVERLAP_STATUS_FILE)


def _save_overlap_statuses(statuses: dict[str, dict]) -> None:
    write_json_atomic(OVERLAP_STATUS_FILE, statuses)


@app.get("/overlap/status")
def list_overlap_statuses() -> dict:
    return {"pairs": _load_overlap_statuses()}


@app.patch("/overlap/status/{pair_key:path}")  # :path, so keys containing "/" are not a 404
def patch_overlap_status(pair_key: str, req: PatchOverlapStatusRequest) -> dict:
    statuses = _load_overlap_statuses()
    now = datetime.now(tz=timezone.utc).isoformat()
    current = statuses.get(pair_key, {})
    record = {
        **current,
        "pair_key": pair_key,
        "status": req.status,
        "updated_at": now,
    }
    if "created_at" not in record:
        record["created_at"] = now
    if req.cluster_a is not None:
        record["cluster_a"] = req.cluster_a
    if req.cluster_b is not None:
        record["cluster_b"] = req.cluster_b
    if req.triage_result is not None:
        record["triage_result"] = req.triage_result
    if req.recommendation_id is not None:
        record["recommendation_id"] = req.recommendation_id
    statuses[pair_key] = record
    _save_overlap_statuses(statuses)
    return record


class BulkOverlapStatusRequest(BaseModel):
    keys: list[str] = Field(min_length=1, max_length=5000)
    status: OverlapWorkflowStatus
    note: Optional[str] = Field(default=None, max_length=200)


@app.post("/overlap/status/bulk")
def bulk_overlap_status(req: BulkOverlapStatusRequest) -> dict:
    """Set one review status on many findings at once: the 3D map's "This is intended" marks a whole
    family of repeated files dismissed. ``previous`` holds each finding's record before (null for none),
    which ``/overlap/status/restore`` puts back for "Undo"."""
    statuses = _load_overlap_statuses()
    now = datetime.now(tz=timezone.utc).isoformat()
    previous = {key: statuses.get(key) for key in dict.fromkeys(req.keys)}
    for key in previous:
        record = {**statuses.get(key, {}), "pair_key": key, "status": req.status, "updated_at": now}
        record.setdefault("created_at", now)
        if req.note is not None:
            record["note"] = req.note
        statuses[key] = record
    _save_overlap_statuses(statuses)
    return {"updated": len(previous), "status": req.status, "previous": previous}


class RestoreOverlapStatusRequest(BaseModel):
    previous: dict[str, Optional[dict]] = Field(min_length=1, max_length=5000)


@app.post("/overlap/status/restore")
def restore_overlap_status(req: RestoreOverlapStatusRequest) -> dict:
    """Put back the records a bulk change replaced: a record as it was, or none where there was none."""
    statuses = _load_overlap_statuses()
    for key, record in req.previous.items():
        if record is None:
            statuses.pop(key, None)
        else:
            statuses[key] = record
    _save_overlap_statuses(statuses)
    return {"restored": len(req.previous)}


@app.post("/overlap/triage")
def triage_overlap(req: TriageOverlapRequest) -> dict:
    """Ask the local LLM to classify one stored overlap finding as duplicate, reference or related."""
    subject = _load_overlap_subject(req.fingerprint)
    model = (req.model or RECOMMEND_MODEL_DEFAULT).strip()
    locations_text = "\n".join(f"- {handle}" for handle in subject.handles[:8])
    if len(subject.handles) > 8:
        locations_text += f"\n- and {len(subject.handles) - 8} more"
    prompt = (
        f"You are reviewing an overlap that a deterministic scan found across a developer's repositories.\n"
        f"Method: {_METHOD_TEXT.get(subject.method, subject.method)}.\n"
        f"Finding: {subject.detail}.\n"
        f"Locations (repository:path:lines):\n{locations_text}\n"
        f"The scanner's suggested action: {subject.action}\n\n"
        f"Side A is {subject.cluster_a}. Side B is {subject.cluster_b}.\n\n"
        f"Classify this overlap as exactly ONE of:\n"
        f'- "duplicate": content is nearly identical — should be merged into one canonical location\n'
        f'- "reference": one location intentionally references, extends or copies the other on purpose — keep both\n'
        f'- "related": similar topic but different enough in purpose to keep separate\n\n'
        f"Judge from the paths, repository names and the method. Explain what each side appears to do, "
        f"why the overlap matters to a decision-maker, what looks the same, what differs, whether either "
        f"side looks canonical, and what questions remain before acting.\n\n"
        f"Also classify the decision-useful insight as exactly ONE of:\n"
        f'- "waste_duplicate": duplicated work, wording, behavior, or knowledge that can likely be consolidated\n'
        f'- "gap_missing_bridge": related areas lack an explicit owner, reference, integration, or explanatory bridge\n'
        f'- "cross_app_similarity": highly similar parts of multiple applications should be compared for shared interfaces, standards, or reusable knowledge\n'
        f'- "shared_pattern": similar vocabulary/design appears intentional and should be named as a reusable pattern\n'
        f'- "drift_risk": similar material should stay separate but may diverge unless one side is canonical\n'
        f'- "intentional_reference": one side intentionally references, extends, or summarizes the other\n'
        f'- "low_value": the overlap is boilerplate or generic and is unlikely to drive a useful action\n\n'
        f"Score actionability from 0.0 to 1.0. Give a high score only when the overlap can help cut waste, close a gap, "
        f"or reveal highly similar application areas. Penalize boilerplate and weak evidence.\n\n"
        f"Return ONLY valid JSON with no extra text:\n"
        f'{{"verdict":"duplicate"|"reference"|"related","confidence":0.0-1.0,'
        f'"insight_kind":"waste_duplicate"|"gap_missing_bridge"|"cross_app_similarity"|"shared_pattern"|"drift_risk"|"intentional_reference"|"low_value",'
        f'"actionability_score":0.0-1.0,'
        f'"decision_impact":"why this matters for waste, gaps, or multi-application similarity",'
        f'"waste_signal":"specific evidence for or against waste",'
        f'"gap_signal":"specific evidence for or against a missing bridge/owner/reference",'
        f'"cross_app_similarity":"specific evidence about similar parts across applications",'
        f'"reason":"one sentence decision rationale",'
        f'"action":"one sentence recommended action",'
        f'"evidence_summary":"why this matters",'
        f'"per_side_purpose":{{"cluster_a":"what side A appears to do","cluster_b":"what side B appears to do"}},'
        f'"similarities":["concrete similarity"],'
        f'"differences":["concrete difference"],'
        f'"canonicality_signals":["signal or unclear canonicality"],'
        f'"open_questions":["question to answer before acting"]}}'
    )
    try:
        raw = _call_ollama(prompt, model, timeout=90)
        data = json.loads(raw)
        return _normalize_overlap_triage(data, subject, model)
    except Exception as exc:
        fallback = _fallback_overlap_dossier(subject, "unknown")
        return {
            **fallback,
            "verdict": "unknown",
            "confidence": 0.0,
            "reason": f"Triage failed: {exc}",
            "model": model,
        }


_OVERLAP_TITLE_BY_INSIGHT = {
    "waste_duplicate": "Cut Waste",
    "gap_missing_bridge": "Close Gap",
    "cross_app_similarity": "Compare Apps",
    "shared_pattern": "Name Pattern",
    "drift_risk": "Prevent Drift",
    "intentional_reference": "Clarify Reference",
    "low_value": "Defer Low-Signal",
}
_OVERLAP_TITLE_BY_VERDICT = {"duplicate": "Merge", "reference": "Review Cross-Reference", "related": "Document Relationship"}
_OVERLAP_SUMMARY_TAIL = {
    "duplicate": "These look like copies. Review and keep one canonical location.",
    "reference": "One side intentionally references or extends the other. Verify the cross-references are explicit and current.",
    "related": "The content is similar but serves different purposes. Consider documenting the relationship.",
}


@app.post("/recommendations/from-overlap", status_code=201)
def create_overlap_recommendation(req: CreateOverlapRecommendationRequest, request: Request) -> dict:
    """Create a recommendation from one stored overlap finding, enriched with its triage when given."""
    triage = req.triage_result if isinstance(req.triage_result, dict) else {}
    subject = dataclasses.replace(_load_overlap_subject(req.fingerprint), triage_result=triage or None)
    exact = subject.method in ("exact_file", "exact_section")
    verdict = str(triage.get("verdict") or ("duplicate" if exact else "related"))
    insight_kind = str(triage.get("insight_kind") or "")
    confidence = _bounded_score(triage.get("confidence"), subject.avg_similarity) if triage else subject.avg_similarity
    title_prefix = (_OVERLAP_TITLE_BY_INSIGHT.get(insight_kind)
                    or _OVERLAP_TITLE_BY_VERDICT.get(verdict, "Consolidate"))
    proposed_action = str(triage.get("action") or subject.action)
    now = datetime.now(tz=timezone.utc).isoformat()
    rec: dict = {
        "id": str(uuid.uuid4()),
        "mode": "duplicates",
        "title": f"{title_prefix}: {subject.cluster_a} ↔ {subject.cluster_b}",
        "summary": _overlap_recommendation_summary(subject, triage, verdict, confidence),
        "evidence": list(subject.handles[:8]),
        "confidence": round(confidence, 2),
        "risk": "low",
        "effort": "medium" if len(subject.handles) > 4 else "low",
        "proposed_action": proposed_action,
        "action_plan": _overlap_action_plan(subject, verdict, proposed_action),
        "overlap": {
            "fingerprint": subject.fingerprint,
            "method": subject.method,
            "cluster_a": subject.cluster_a,
            "cluster_b": subject.cluster_b,
            "edge_count": subject.edge_count,
            "avg_similarity": subject.avg_similarity,
            "top_pairs": subject.top_pairs[:5],
        },
        "overlap_dossier": triage or None,
        "status": "pending",
        "created_at": now,
        "updated_at": now,
        "model": "overlap-finding+triage" if triage else "overlap-finding",
        "created_by": getattr(request.state, "user_id", "local"),
    }
    try:
        rec["context"] = _build_scope_context(graph_summary())
    except Exception:
        rec["context"] = _build_scope_context({"nodes": [], "edges": [], "total_nodes": 0})
    _save_recommendation(rec)
    return _annotate_recommendation_scope(rec)


def _overlap_recommendation_summary(subject: OverlapSubject, triage: dict, verdict: str, confidence: float) -> str:
    triage_note = ""
    if triage:
        insight_kind = str(triage.get("insight_kind") or "")
        insight_note = f"; insight: {insight_kind.replace('_', ' ')}" if insight_kind else ""
        actionable = _bounded_score(triage.get("actionability_score"), confidence)
        triage_note = (f"\n\nLLM triage verdict: {verdict.upper()} ({round(confidence * 100)}% confidence"
                       f"{insight_note}; {round(actionable * 100)}% actionable)")
    impact = _truncate_text(triage.get("decision_impact") or "", 420)
    locations = "\n".join(f"- {handle}" for handle in subject.handles[:8])
    tail = _OVERLAP_SUMMARY_TAIL.get(verdict, "Review these files for duplication and consolidate where appropriate.")
    return (
        f"The findings scan reports {subject.detail} ({_METHOD_TEXT.get(subject.method, subject.method)})."
        f"{triage_note}\n\n"
        f"{impact + chr(10) + chr(10) if impact else ''}"
        f"Locations:\n{locations}\n\n{tail}"
    )


# ---------------------------------------------------------------------------
# Working copies (lookup engine Chunk 11, slice 11d): the copy scan's groups, the
# owner's review by fingerprint, and recommendations. The cockpit only reports.
# ---------------------------------------------------------------------------


class PatchWorkingCopyRequest(BaseModel):
    status: Optional[OverlapWorkflowStatus] = None
    current_copy: Optional[str] = Field(default=None, max_length=600)  # null clears the owner's choice
    dismissed_copies: Optional[list[str]] = Field(default=None, max_length=50)
    recommendation_id: Optional[str] = Field(default=None, max_length=100)


class WorkingCopyTaskRequest(BaseModel):
    fingerprint: str = Field(min_length=1, max_length=200)


@app.get("/api/working-copies")
def working_copies() -> dict:
    """Copy groups from the last copy scan, with the owner's review and the suggested next steps."""
    return _copy_report.copy_report(LOOKUP_INDEX_FILE, _load_overlap_statuses())


def _working_copy_group(fingerprint: str) -> dict:
    group = _copy_report.find_group(LOOKUP_INDEX_FILE, fingerprint, _load_overlap_statuses())
    if group is None:
        raise HTTPException(status_code=404, detail=f"No copy group {fingerprint!r}; run the copy scan.")
    return group


@app.patch("/api/working-copies/{fingerprint:path}")
def patch_working_copy(fingerprint: str, req: PatchWorkingCopyRequest) -> dict:
    """Mark a copy current, dismiss copies kept on purpose, or set the group's review status."""
    group = _working_copy_group(fingerprint)
    handles = {copy["handle"] for copy in group["copies"]}
    named = ([req.current_copy] if req.current_copy else []) + list(req.dismissed_copies or [])
    unknown = [handle for handle in named if handle not in handles]
    if unknown:
        raise HTTPException(status_code=422, detail=f"Not a copy in this group: {', '.join(unknown)}")
    statuses = _load_overlap_statuses()
    now = datetime.now(tz=timezone.utc).isoformat()
    record = {**statuses.get(fingerprint, {}), "pair_key": fingerprint, "kind": "working_copies", "updated_at": now}
    record.setdefault("created_at", now)
    record.setdefault("status", "untriaged")
    for name in req.model_fields_set & {"status", "current_copy", "dismissed_copies", "recommendation_id"}:
        if name != "status" or req.status is not None:
            record[name] = getattr(req, name)
    statuses[fingerprint] = record
    _save_overlap_statuses(statuses)
    return record


@app.post("/recommendations/from-working-copy", status_code=201)
def create_working_copy_recommendation(req: WorkingCopyTaskRequest, request: Request) -> dict:
    """A recommendation from one copy group's next steps: fold work into the kept copy, archive the rest."""
    task = _copy_report.copy_task(_working_copy_group(req.fingerprint))
    now = datetime.now(tz=timezone.utc).isoformat()
    rec: dict = {
        "id": str(uuid.uuid4()), "mode": "duplicates", **task, "confidence": 1.0, "status": "pending",
        "created_at": now, "updated_at": now, "model": "copy-scan", "created_by": getattr(request.state, "user_id", "local"),
    }
    try:
        rec["context"] = _build_scope_context(graph_summary())
    except Exception:
        rec["context"] = _build_scope_context({"nodes": [], "edges": [], "total_nodes": 0})
    _save_recommendation(rec)
    return _annotate_recommendation_scope(rec)


# ---------------------------------------------------------------------------
# Chunk Sixteen — Knowledge Base Cluster Selector
# ---------------------------------------------------------------------------

def _clear_summary_cache() -> None:
    global _summary_cache
    _summary_cache = {}


def _cluster_selection_deps() -> ClusterSelectionDeps:
    return ClusterSelectionDeps(
        load_cluster_selection=_load_cluster_selection,
        save_cluster_selection=_save_cluster_selection,
        load_graph=_load_graph,
        workspace_state=lambda: WORKSPACE_STATE,
        is_microsoft_authenticated=is_microsoft_authenticated,
        clear_summary_cache=_clear_summary_cache,
    )


(
    _cluster_selection_router,
    get_cluster_selection,
    update_cluster_selection,
) = create_cluster_selection_router(_cluster_selection_deps)
app.include_router(_cluster_selection_router)


# ---------------------------------------------------------------------------
# Chunk Fourteen — Cloud Knowledge Base Connectors
# ---------------------------------------------------------------------------

_SYNC_STATUS = SYNC_STATUS
_SYNC_LOCK = SYNC_LOCK
_CONNECTOR_CONFIG_PATH = CONNECTOR_CONFIG_PATH


def _connector_deps() -> ConnectorDeps:
    return ConnectorDeps(
        workspace_state=lambda: WORKSPACE_STATE,
        connectors_dir=lambda: CONNECTORS_DIR,
        graphs_dir=lambda: GRAPHS_DIR,
        settings_file=lambda: SETTINGS_FILE,
        graph_path=_graph_path,
        write_json_atomic=write_json_atomic,
        clear_graph_caches=_clear_graph_caches,
    )


def _clear_graph_caches() -> None:
    global _graph_cache, _summary_cache
    _graph_cache = None
    _summary_cache = {}


def _load_connector_config() -> dict:
    return _route_load_connector_config()


def _connector_status_path() -> Path:
    return _route_connector_status_path(_connector_deps())


def _load_sync_status() -> dict:
    return _route_load_sync_status(_connector_deps())


def _save_sync_status(status: dict) -> None:
    _route_save_sync_status(status, _connector_deps())


def _run_connector_sync(connector_id: str) -> None:
    _route_run_connector_sync(connector_id, _connector_deps())


def list_connectors() -> list[dict]:
    """List configured connectors with authentication and sync status."""
    return _route_list_connectors(_connector_deps())


def start_microsoft_auth() -> dict:
    """Initiate Microsoft device code flow. Returns user_code + verification_uri."""
    return _route_start_microsoft_auth(_connector_deps())


def poll_microsoft_auth() -> dict:
    """Poll for device code completion. Returns {status: pending|complete|error}."""
    return _route_poll_microsoft_auth(_connector_deps())


def sync_connector(connector_id: str) -> dict:
    """Trigger a background sync for the given connector."""
    return _route_sync_connector(connector_id, _connector_deps())


def connector_sync_status(connector_id: str) -> dict:
    """Return the last sync status for a connector."""
    return _route_connector_sync_status(connector_id, _connector_deps())


def revoke_connector_auth(connector_id: str) -> dict:
    """Revoke Microsoft token and clear cache. Re-auth required afterward."""
    return _route_revoke_connector_auth(connector_id, _connector_deps())


app.include_router(create_connectors_router(_connector_deps))


# ---------------------------------------------------------------------------
# Chunk Seventeen — In-Cockpit AI Assistant
# ---------------------------------------------------------------------------


def _chat_deps() -> ChatDeps:
    return ChatDeps(
        load_chat_config=_load_chat_config,
        chat_config_file=lambda: CHAT_CONFIG_FILE,
        chat_sessions_dir=lambda: CHAT_SESSIONS_DIR,
        write_json_atomic=write_json_atomic,
        prune_chat_sessions=_prune_chat_sessions,
        recommend_model_default=lambda: RECOMMEND_MODEL_DEFAULT,
        default_system_prompt=lambda: _CHAT_DEFAULT_SYSTEM_PROMPT,
        graph_summary=graph_summary,
        build_graph_context=_build_graph_context,
        ollama_url=lambda: os.environ.get("OLLAMA_URL", "http://localhost:11434"),
        ollama_keep_alive=lambda: OLLAMA_KEEP_ALIVE,
    )


(
    _chat_router,
    get_chat_config,
    update_chat_config,
    chat_stream,
) = create_chat_router(_chat_deps)
app.include_router(_chat_router)
