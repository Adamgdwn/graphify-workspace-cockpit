import { useCallback, useEffect, useMemo, useRef, useState, type CSSProperties, type FormEvent } from "react";
import { apiErrorMessage, apiFetch } from "../api/client";
import { rebuildProgressText, type RebuildProgress } from "../domain/rebuildProgress";
import { useToast } from "./Toast";
import { WorkingStatus } from "./WorkingStatus";
import "./workspaceScope.css";

type WorkspaceScopeState = "included" | "excluded" | "partial";

export interface WorkspaceScopeNode {
  name: string;
  path: string;
  relative_path: string;
  kind: "directory" | "file" | "symlink" | "other";
  state: WorkspaceScopeState;
  project_type: string | null;
  is_repo: boolean;
  reasons: string[];
  warnings: string[];
  estimated_file_count: number;
  estimated_included_count: number;
  estimated_excluded_count: number;
  children: WorkspaceScopeNode[];
}

export interface WorkspaceScopeProfile {
  root: string;
  profile_name: string;
  included_paths: string[];
  excluded_paths: string[];
  exclude_patterns: string[];
  signal: {
    hide_low_signal: boolean;
    show_generated: boolean;
    min_visible_signal: string;
  };
}

interface WorkspaceRootSuggestions {
  platform: string;
  initial_root: string;
  roots: string[];
  repo_root: string;
  state_dir: string;
  graph_path: string;
}

interface WorkspaceScopeInspect {
  root: {
    name: string;
    path: string;
    exists: boolean;
    kind: string;
    state: WorkspaceScopeState;
    project_type: string | null;
    estimated_file_count: number;
    estimated_included_count: number;
    estimated_excluded_count: number;
  };
  max_depth: number;
  exclude_patterns: string[];
  tree: WorkspaceScopeNode;
}

interface RebuildStatus {
  status: "idle" | "running" | "complete" | "error";
  last_run: string | null;
  error?: string | null;
  /** Chosen folders left out of the map, each with the reason. */
  skipped?: string[];
  progress?: RebuildProgress | null;
  /** What went wrong in the lookup and copy check; the map itself is fine. */
  lookup_problems?: string[];
  code?: string | null;
  route?: "evaluating" | "local" | "elevated" | null;
  escalation?: {
    route?: "local" | "elevated";
    decision_source?: string;
    reason?: string;
    backend?: string | null;
    model?: string | null;
  } | null;
}

interface WorkspaceScopePickerProps {
  mode?: "settings" | "startup";
  title?: string;
  intro?: string;
  generateLabel?: string;
  autoInspectSavedProfile?: boolean;
  restoreSavedSelection?: boolean;
  initialRoot?: string;
  onGenerated?: () => void;
  onProfileSaved?: (profile: WorkspaceScopeProfile) => void;
}

const EVIDENCE_NODE_LIMIT = 15000;

const pendingScopeInspections = new Map<string, Promise<WorkspaceScopeInspect>>();

function scopePathLabel(node: WorkspaceScopeNode): string {
  return node.relative_path || node.name || node.path;
}

function collectScopePaths(
  node: WorkspaceScopeNode,
  predicate: (node: WorkspaceScopeNode) => boolean,
  includeRoot = false,
): string[] {
  const paths: string[] = [];
  if (includeRoot || node.relative_path) {
    if (predicate(node)) paths.push(node.path);
  }
  for (const child of node.children) {
    paths.push(...collectScopePaths(child, predicate));
  }
  return paths;
}

function isDefaultExcludedNode(node: WorkspaceScopeNode): boolean {
  return node.state === "excluded" || node.reasons.length > 0 || node.kind !== "directory";
}

function uniqueOptions(values: Array<string | null | undefined>): string[] {
  return [...new Set(values.map((value) => value?.trim()).filter(Boolean) as string[])];
}

function rebuildStatusText(status: RebuildStatus): string {
  const progress = rebuildProgressText(status.progress);
  if (progress) return progress;
  if (status.route === "elevated") {
    const backend = status.escalation?.backend ? ` via ${status.escalation.backend}` : "";
    return `Elevated graph extraction is running${backend}.`;
  }
  if (status.route === "local") return "Local graph generation is running.";
  return "Choosing the graph generation route...";
}

function normalizedPathList(values: Iterable<string> | undefined): string[] {
  return [...new Set(Array.from(values ?? []).map((value) => value.trim()).filter(Boolean))].sort();
}

function samePathList(left: Iterable<string> | undefined, right: Iterable<string> | undefined): boolean {
  const a = normalizedPathList(left);
  const b = normalizedPathList(right);
  return a.length === b.length && a.every((value, index) => value === b[index]);
}

function indexScopeNodes(node: WorkspaceScopeNode, nodes = new Map<string, WorkspaceScopeNode>()): Map<string, WorkspaceScopeNode> {
  nodes.set(node.path, node);
  for (const child of node.children) {
    indexScopeNodes(child, nodes);
  }
  return nodes;
}

function isDescendantPath(path: string, possibleParent: string): boolean {
  const windowsPath = /^(?:[A-Za-z]:[\\/]|\\\\)/.test(possibleParent);
  const normalize = (value: string) => windowsPath ? value.replace(/\\/g, "/").toLowerCase() : value;
  return normalize(path).startsWith(normalize(possibleParent).replace(/\/$/, "") + "/");
}

function topLevelSelectedPaths(paths: Iterable<string>): string[] {
  const selected = normalizedPathList(paths).sort((left, right) => left.length - right.length || left.localeCompare(right));
  const topLevel: string[] = [];
  for (const path of selected) {
    if (topLevel.some((parent) => path !== parent && isDescendantPath(path, parent))) continue;
    topLevel.push(path);
  }
  return topLevel;
}

function excludedPathsForSave(excludedPaths: Iterable<string>, includedPaths: Iterable<string>): string[] {
  const included = normalizedPathList(includedPaths);
  return normalizedPathList(excludedPaths).filter(
    (path) => !included.some((includedPath) => includedPath !== path && isDescendantPath(includedPath, path)),
  );
}

function selectedScopeTotals(tree: WorkspaceScopeNode, selectedPaths: Iterable<string>) {
  const nodes = indexScopeNodes(tree);
  return topLevelSelectedPaths(selectedPaths).reduce(
    (totals, path) => {
      const node = nodes.get(path);
      if (!node) {
        totals.missingSelected += 1;
        return totals;
      }
      totals.estimatedFiles += node.estimated_file_count;
      totals.ignoredByDefault += node.estimated_excluded_count;
      return totals;
    },
    { estimatedFiles: 0, ignoredByDefault: 0, missingSelected: 0 },
  );
}

function titleFromPath(path: string): string {
  const segment = path.split(/[\\/]/).filter(Boolean).pop() ?? path;
  const words = segment.replace(/[_-]+/g, " ").trim().split(/\s+/).filter(Boolean);
  if (!words.length) return "Workspace";
  return words.map((word) => word.charAt(0).toUpperCase() + word.slice(1)).join(" ");
}

function draftProfileNameForSelection(includedPaths: Iterable<string>): string {
  const paths = normalizedPathList(includedPaths);
  if (paths.length === 1) return `${titleFromPath(paths[0])} Scope`;
  if (paths.length > 1) return `${paths.length.toLocaleString()} Folder Scope`;
  return "Workspace Scope";
}

function requestWorkspaceScopeInspection(root: string, maxDepth: number): Promise<WorkspaceScopeInspect> {
  const key = `${root}::${maxDepth}`;
  const pending = pendingScopeInspections.get(key);
  if (pending) return pending;

  const request = apiFetch(`/workspace-scope/inspect`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ root, max_depth: maxDepth }),
  })
    .then(async (response) => {
      if (!response.ok) throw new Error(await apiErrorMessage(response));
      return response.json() as Promise<WorkspaceScopeInspect>;
    })
    .finally(() => {
      pendingScopeInspections.delete(key);
    });

  pendingScopeInspections.set(key, request);
  return request;
}

async function requestWorkspaceRootSuggestions(): Promise<WorkspaceRootSuggestions> {
  const response = await apiFetch(`/workspace-scope/suggested-roots`);
  if (!response.ok) throw new Error(await apiErrorMessage(response));
  return response.json() as Promise<WorkspaceRootSuggestions>;
}

export function WorkspaceScopePicker({
  mode = "settings",
  title = "Workspace Scope",
  intro = "Choose a parent folder, inspect the bounded repo tree, select included folders, and generate a scoped map.",
  generateLabel = "Generate map",
  autoInspectSavedProfile,
  restoreSavedSelection,
  initialRoot,
  onGenerated,
  onProfileSaved,
}: WorkspaceScopePickerProps) {
  const { addToast } = useToast();
  const pollRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const inspectRequestRef = useRef(0);
  const [rootInput, setRootInput] = useState("");
  const [selectedRootOption, setSelectedRootOption] = useState("");
  const [profileName, setProfileName] = useState("Workspace Scope");
  const [profileNameTouched, setProfileNameTouched] = useState(false);
  const [scope, setScope] = useState<WorkspaceScopeInspect | null>(null);
  const [profile, setProfile] = useState<WorkspaceScopeProfile | null>(null);
  const [included, setIncluded] = useState<Set<string>>(() => new Set());
  const [excluded, setExcluded] = useState<Set<string>>(() => new Set());
  const [expanded, setExpanded] = useState<Set<string>>(() => new Set());
  const [inspecting, setInspecting] = useState(false);
  const [saving, setSaving] = useState(false);
  const [generating, setGenerating] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [rootSuggestions, setRootSuggestions] = useState<WorkspaceRootSuggestions | null>(null);
  const suggestedInitialRoot = rootSuggestions?.initial_root || initialRoot || "";

  const rootOptions = useMemo(
    () => uniqueOptions([profile?.root, selectedRootOption, initialRoot, ...(rootSuggestions?.roots ?? [])]),
    [initialRoot, profile?.root, rootSuggestions?.roots, selectedRootOption],
  );

  const includedCount = included.size;
  const excludedCount = excluded.size;
  const selectedTotals = useMemo(
    () => scope ? selectedScopeTotals(scope.tree, included) : { estimatedFiles: 0, ignoredByDefault: 0, missingSelected: 0 },
    [included, scope],
  );
  const selectionEstimateExceedsEvidenceLimit = selectedTotals.estimatedFiles > EVIDENCE_NODE_LIMIT;
  const selectionEstimateApproachesEvidenceLimit = (
    selectedTotals.estimatedFiles > Math.floor(EVIDENCE_NODE_LIMIT * 0.8)
    && !selectionEstimateExceedsEvidenceLimit
  );
  const draftRoot = scope?.root.path ?? rootInput.trim();
  // Folders ignored by default (caches, .git, generated output) are not the
  // owner's choice, so they do not make the selection differ from the saved one.
  const defaultExcluded = useMemo(
    () => new Set(scope ? collectScopePaths(scope.tree, isDefaultExcludedNode) : []),
    [scope],
  );
  const sameChoices = useCallback(
    (current: Iterable<string>, saved: Iterable<string>) => samePathList(
      Array.from(current).filter((path) => !defaultExcluded.has(path)),
      Array.from(saved).filter((path) => !defaultExcluded.has(path)),
    ),
    [defaultExcluded],
  );
  const hasUnsavedScopeChanges = Boolean(
    profile
    && (
      draftRoot !== profile.root
      || !samePathList(included, profile.included_paths)
      || !sameChoices(excluded, profile.excluded_paths)
      || profileName.trim() !== profile.profile_name
    ),
  );
  const hasDraftSelection = hasUnsavedScopeChanges || (!profile && includedCount > 0);
  const shouldAutoInspectSavedProfile = autoInspectSavedProfile ?? mode === "settings";
  const shouldRestoreSavedSelection = restoreSavedSelection ?? mode === "settings";
  const generateDisabledReason = !scope || inspecting || rootInput.trim() !== scope.root.path
    ? "Inspect a parent folder first."
    : includedCount === 0
    ? "Select at least one code folder."
    : null;

  const applyInspection = useCallback((data: WorkspaceScopeInspect, nextProfile: WorkspaceScopeProfile | null) => {
    setScope(data);
    setRootInput(data.root.path);
    setSelectedRootOption(data.root.path);
    const restored = nextProfile?.root === data.root.path ? nextProfile : null;
    const openPaths = restored ? collectScopePaths(data.tree, node =>
      restored.included_paths.some(path => isDescendantPath(path, node.path))) : [];
    setExpanded(new Set([data.tree.path, ...openPaths]));
    setIncluded(new Set(restored?.included_paths));
    setExcluded(new Set([...(restored?.excluded_paths ?? []), ...collectScopePaths(data.tree, isDefaultExcludedNode)]));
  }, []);

  useEffect(() => {
    if (profileNameTouched) return;
    if (
      profile
      && draftRoot === profile.root
      && samePathList(included, profile.included_paths)
      && sameChoices(excluded, profile.excluded_paths)
    ) {
      setProfileName(profile.profile_name);
      return;
    }
    setProfileName(draftProfileNameForSelection(included));
  }, [draftRoot, excluded, included, profile, profileNameTouched, sameChoices]);

  const inspectRoot = useCallback(async (root: string, nextProfile: WorkspaceScopeProfile | null = null) => {
    const path = root.trim();
    if (!path) return;
    const requestId = inspectRequestRef.current + 1;
    inspectRequestRef.current = requestId;
    setInspecting(true);
    setError(null);
    setMessage(null);
    try {
      const data = await requestWorkspaceScopeInspection(path, 3);
      if (inspectRequestRef.current !== requestId) return;
      applyInspection(data, nextProfile);
    } catch (err: unknown) {
      if (inspectRequestRef.current !== requestId) return;
      const text = err instanceof Error ? err.message : "Workspace inspection failed";
      setScope(null);
      setIncluded(new Set());
      setError(text);
    } finally {
      if (inspectRequestRef.current === requestId) {
        setInspecting(false);
      }
    }
  }, [applyInspection]);

  useEffect(() => {
    let active = true;
    apiFetch(`/workspace-scope`)
      .then(async (response) => {
        if (!response.ok) throw new Error(await apiErrorMessage(response));
        return response.json() as Promise<{ profile: WorkspaceScopeProfile | null }>;
      })
      .then((data) => {
        if (!active) return;
        setProfile(data.profile);
        if (!data.profile) return;
        setRootInput(data.profile.root);
        setSelectedRootOption(data.profile.root);
        setProfileName(data.profile.profile_name);
        setProfileNameTouched(false);
        setIncluded(shouldRestoreSavedSelection ? new Set(data.profile.included_paths) : new Set());
        setExcluded(shouldRestoreSavedSelection ? new Set(data.profile.excluded_paths) : new Set());
        if (shouldAutoInspectSavedProfile) {
          void inspectRoot(data.profile.root, shouldRestoreSavedSelection ? data.profile : null);
        }
      })
      .catch((err: unknown) => {
        if (active) setError(err instanceof Error ? err.message : "Could not load saved workspace folders.");
      });
    return () => {
      active = false;
      inspectRequestRef.current++;
      if (pollRef.current) clearInterval(pollRef.current);
    };
  }, [inspectRoot, shouldAutoInspectSavedProfile, shouldRestoreSavedSelection]);

  useEffect(() => {
    let alive = true;
    requestWorkspaceRootSuggestions()
      .then((data) => {
        if (!alive) return;
        setRootSuggestions(data);
      })
      .catch(() => {
        if (!alive) return;
        setRootSuggestions(null);
      });
    return () => {
      alive = false;
    };
  }, []);

  function handleRootOption(value: string) {
    setSelectedRootOption(value);
    if (value) setRootInput(value);
  }

  async function handleInspect(e: FormEvent) {
    e.preventDefault();
    setProfileNameTouched(false);
    await inspectRoot(rootInput, profile);
  }

  function togglePath(node: WorkspaceScopeNode, include: boolean) {
    if (isDefaultExcludedNode(node)) return;
    setIncluded((prev) => {
      const next = new Set(prev);
      if (include) {
        next.add(node.path);
      } else {
        for (const path of next) {
          if (path === node.path || isDescendantPath(path, node.path)) next.delete(path);
        }
      }
      return next;
    });
    setExcluded((prev) => {
      const next = new Set(prev);
      if (include) next.delete(node.path);
      else if (Array.from(included).some(path => isDescendantPath(node.path, path))) next.add(node.path);
      return next;
    });
  }

  function toggleExpanded(path: string) {
    setExpanded((prev) => {
      const next = new Set(prev);
      if (next.has(path)) next.delete(path);
      else next.add(path);
      return next;
    });
  }

  async function saveProfile(): Promise<WorkspaceScopeProfile | null> {
    if (generateDisabledReason) return null;
    const root = scope?.root.path ?? rootInput.trim();
    if (!root || included.size === 0) return null;
    setSaving(true);
    setError(null);
    setMessage(null);
    try {
      const excludedForSave = excludedPathsForSave(excluded, included);
      const response = await apiFetch(`/workspace-scope`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          root,
          profile_name: profileName.trim() || "Workspace Scope",
          included_paths: Array.from(included),
          excluded_paths: excludedForSave,
          exclude_patterns: profile?.root === root ? profile.exclude_patterns : scope?.exclude_patterns,
          signal: profile?.signal ?? {
            hide_low_signal: true,
            show_generated: false,
            min_visible_signal: "important",
          },
        }),
      });
      if (!response.ok) throw new Error(await apiErrorMessage(response));
      const data = await response.json() as { profile: WorkspaceScopeProfile };
      setProfile(data.profile);
      setProfileName(data.profile.profile_name);
      setProfileNameTouched(false);
      setIncluded(new Set(data.profile.included_paths));
      setExcluded(new Set(data.profile.excluded_paths));
      onProfileSaved?.(data.profile);
      return data.profile;
    } catch (err: unknown) {
      const text = err instanceof Error ? err.message : "Failed to save workspace scope";
      setError(text);
      addToast(text, "error");
      return null;
    } finally {
      setSaving(false);
    }
  }

  async function handleSaveOnly() {
    const saved = await saveProfile();
    if (!saved) return;
    setMessage("Workspace scope saved.");
    addToast("Workspace scope saved", "success");
  }

  async function handleGenerate() {
    const saved = await saveProfile();
    if (!saved) return;
    setGenerating(true);
    setMessage("Workspace scope saved. Generating map...");
    try {
      const response = await apiFetch(`/graph/rebuild`, { method: "POST" });
      if (!response.ok) throw new Error(await apiErrorMessage(response));
      addToast("Graph generation started", "info");
      if (pollRef.current) clearInterval(pollRef.current);
      pollRef.current = setInterval(async () => {
        try {
          const statusResponse = await apiFetch(`/graph/rebuild/status`);
          if (!statusResponse.ok) throw new Error(await apiErrorMessage(statusResponse));
          const status = await statusResponse.json() as RebuildStatus;
          if (status.status === "running") {
            setMessage(rebuildStatusText(status));
          }
          if (status.status === "complete") {
            clearInterval(pollRef.current!);
            pollRef.current = null;
            setGenerating(false);
            const skipped = status.skipped ?? [];
            const problems = status.lookup_problems ?? [];
            if (skipped.length || problems.length) {
              const text = [
                skipped.length ? `Map generated without ${skipped.length} ${skipped.length === 1 ? "folder" : "folders"}: ${skipped.join("; ")}` : "Map generated",
                ...problems,
              ].join(". ");
              setMessage(null);
              setError(text);
              addToast(text, "error");
            } else {
              setMessage("Scoped map generated, and its folders checked for copies.");
              addToast("Scoped map generated", "success");
            }
            onGenerated?.();
          } else if (status.status === "error") {
            clearInterval(pollRef.current!);
            pollRef.current = null;
            setGenerating(false);
            const text = status.error || "Graph generation failed";
            setError(text);
            addToast(text, "error");
          }
        } catch (err: unknown) {
          clearInterval(pollRef.current!);
          pollRef.current = null;
          setGenerating(false);
          const text = err instanceof Error ? err.message : "Graph generation failed";
          setError(text);
          addToast(text, "error");
        }
      }, 2000);
    } catch (err: unknown) {
      setGenerating(false);
      const text = err instanceof Error ? err.message : "Graph generation failed";
      setError(text);
      addToast(text, "error");
    }
  }

  function renderNode(node: WorkspaceScopeNode, depth = 0, parentChecked = false, parentExcluded = false) {
    const disabled = isDefaultExcludedNode(node) || parentExcluded;
    const isExcluded = excluded.has(node.path) || disabled;
    const checked = !isExcluded && (included.has(node.path) || parentChecked);
    const state = isExcluded ? "excluded" : checked ? "included" : "available";
    const isOpen = expanded.has(node.path);
    const hasChildren = node.children.length > 0;
    const label = scopePathLabel(node);
    const meta = [
      node.project_type,
      `${node.estimated_file_count.toLocaleString()} ${node.estimated_file_count === 1 ? "file" : "files"}`,
      node.estimated_excluded_count > 0 ? `${node.estimated_excluded_count.toLocaleString()} ignored` : null,
    ].filter(Boolean).join(" · ");

    return (
      <div key={node.path}>
        <div
          className="scope-row"
          data-state={state}
          data-disabled={disabled || undefined}
          style={{ "--scope-depth": depth } as CSSProperties}
        >
          <button
            type="button"
            className="scope-expand"
            onClick={() => toggleExpanded(node.path)}
            disabled={!hasChildren}
            aria-expanded={hasChildren ? isOpen : undefined}
            aria-label={`${isOpen ? "Collapse" : "Expand"} ${label}`}
          >
            <span aria-hidden="true">›</span>
          </button>
          <label className="scope-toggle">
            <input
              type="checkbox"
              checked={checked}
              disabled={disabled}
              onChange={(event) => togglePath(node, event.target.checked)}
            />
            <span className="scope-name">{label}</span>
            <span className="scope-meta">{meta || node.kind}</span>
            {disabled ? (
              <span className="gf-chip" data-tone="muted">Ignored</span>
            ) : isExcluded ? (
              <span className="gf-chip" data-tone="warn">Left out</span>
            ) : null}
            {(node.reasons.length > 0 || node.warnings.length > 0) && (
              <span className="scope-why">
                {node.reasons.join(" ")}
                {node.warnings.map((warning) => <span key={warning} data-tone="warn"> {warning}</span>)}
              </span>
            )}
          </label>
        </div>
        {hasChildren && isOpen && node.children.map((child) => renderNode(child, depth + 1, checked, isExcluded))}
      </div>
    );
  }

  return (
    <div className="gf-page">
      <header className="gf-page-head">
        <div>
          <h1>{title}</h1>
          <p>{intro}</p>
        </div>
        {hasDraftSelection ? (
          <span className="gf-chip" data-tone="warn">Unsaved changes</span>
        ) : profile ? (
          <span className="gf-chip" data-tone="good">Saved</span>
        ) : null}
      </header>

      <form onSubmit={handleInspect}>
        <label className="gf-label" htmlFor={`workspace-root-${mode}`}>Parent folder</label>
        <div className="scope-root-form">
          <select
            className="gf-input"
            value={rootOptions.includes(selectedRootOption) ? selectedRootOption : ""}
            onChange={(event) => handleRootOption(event.target.value)}
            aria-label="Suggested parent folders"
          >
            <option value="">Choose a suggested folder…</option>
            {rootOptions.map((option) => (
              <option key={option} value={option}>{option}</option>
            ))}
          </select>
          <input
            id={`workspace-root-${mode}`}
            className="gf-input gf-mono"
            value={rootInput}
            onChange={(event) => { setRootInput(event.target.value); setSelectedRootOption(""); }}
            placeholder={suggestedInitialRoot || "Paste a local folder path"}
            type="text"
          />
          <button type="submit" className="gf-btn" disabled={inspecting || !rootInput.trim()}>
            {inspecting ? "Inspecting…" : "Inspect folder"}
          </button>
        </div>
      </form>

      <section className="gf-panel" aria-label="Folders">
        <div className="gf-panel-head">
          <span className="gf-panel-title">Folders</span>
          <span className="scope-meta">
            {inspecting
              ? "Loading folders…"
              : scope
              ? `${includedCount.toLocaleString()} selected · ${excludedCount.toLocaleString()} ignored`
              : "Nothing inspected yet"}
          </span>
        </div>
        {scope ? (
          <div className="scope-tree">{renderNode(scope.tree)}</div>
        ) : (
          <div className="scope-tree-empty">
            {inspecting
              ? <WorkingStatus label="Inspecting folders" detail={rootInput || suggestedInitialRoot} />
              : "Choose a parent folder above, then select Inspect folder to list the folders inside it."}
          </div>
        )}
      </section>

      {scope && (
        <div className="gf-stats">
          <div className="gf-stat">
            <strong>{selectedTotals.estimatedFiles.toLocaleString()}</strong>
            <span>source files, estimated</span>
          </div>
          <div className="gf-stat">
            <strong>{includedCount.toLocaleString()}</strong>
            <span>{includedCount === 1 ? "folder selected" : "folders selected"}</span>
          </div>
          <div className="gf-stat">
            <strong>{selectedTotals.ignoredByDefault.toLocaleString()}</strong>
            <span>paths ignored by default</span>
          </div>
        </div>
      )}
      {scope && selectedTotals.missingSelected > 0 && (
        <p className="gf-message" data-tone="info">
          {selectedTotals.missingSelected.toLocaleString()} selected folder{selectedTotals.missingSelected === 1 ? " is" : "s are"} deeper than this list shows, so {selectedTotals.missingSelected === 1 ? "its" : "their"} files are not in the estimate.
        </p>
      )}
      {scope && (selectionEstimateExceedsEvidenceLimit || selectionEstimateApproachesEvidenceLimit) && (
        <p className="gf-message" data-tone={selectionEstimateExceedsEvidenceLimit ? "danger" : "warn"}>
          This selection has about {selectedTotals.estimatedFiles.toLocaleString()} source files. The evidence view shows at most {EVIDENCE_NODE_LIMIT.toLocaleString()} items, so choose fewer folders if you need every file on the map at once.
        </p>
      )}

      <div className="scope-finish">
        <div>
          <label className="gf-label" htmlFor={`workspace-profile-name-${mode}`}>Scope name</label>
          <input
            id={`workspace-profile-name-${mode}`}
            className="gf-input"
            value={profileName}
            onChange={(event) => {
              setProfileNameTouched(true);
              setProfileName(event.target.value);
            }}
            placeholder="Workspace Scope"
          />
        </div>
        <div className="scope-finish-actions">
          {generateDisabledReason && <p className="gf-help">{generateDisabledReason}</p>}
          {mode === "settings" && (
            <button
              type="button"
              className="gf-btn"
              onClick={handleSaveOnly}
              disabled={saving || generating || Boolean(generateDisabledReason)}
            >
              {saving ? "Saving…" : "Save scope"}
            </button>
          )}
          <button
            type="button"
            className="gf-btn gf-btn-primary"
            onClick={handleGenerate}
            disabled={saving || generating || Boolean(generateDisabledReason)}
          >
            {generating ? "Generating…" : generateLabel}
          </button>
        </div>
      </div>

      {scope && (
        <details className="gf-details">
          <summary>Always ignored</summary>
          <p className="gf-mono">{scope.exclude_patterns.join(", ")}</p>
        </details>
      )}

      {message && <p className="gf-message" data-tone="good" role="status">{message}</p>}
      {generating && (
        <WorkingStatus
          label="Generating workspace map"
          detail={message || "Watching the scoped rebuild"}
        />
      )}
      {error && <p className="gf-message" data-tone="danger" role="alert">{error}</p>}
    </div>
  );
}
