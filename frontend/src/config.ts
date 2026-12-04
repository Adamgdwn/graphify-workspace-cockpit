export const API = (import.meta.env.VITE_API_URL as string | undefined) ?? "http://localhost:8000";
export const personalWorkspace = import.meta.env.VITE_WORKSPACE_HOME === "true"
  || new URLSearchParams(window.location.search).has("workspace");
