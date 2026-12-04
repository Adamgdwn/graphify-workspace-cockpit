import { useState } from "react";
import { trail, type Connection } from "./harbor";

const sourceGroup = new Map(trail.nodes.map(node => [node.id, node.repository || "Operations"]));
export const harborGroups = [...new Set(sourceGroup.values())];
const storageKey = "graphify.harbor.hiddenGroups";

function groupsFor(item: string | Connection) {
  const ids = typeof item === "string" ? [item] : [item.source, item.target];
  return ids.map(id => sourceGroup.get(id));
}

export function useHarborLayers(initialFocus?: string | Connection) {
  const [hidden, setHidden] = useState<string[]>(() => {
    try {
      const saved: unknown = JSON.parse(sessionStorage.getItem(storageKey) || "[]");
      const needed = initialFocus ? groupsFor(initialFocus) : [];
      return harborGroups.filter(group => Array.isArray(saved) && saved.includes(group) && !needed.includes(group));
    } catch {
      return [];
    }
  });
  function update(groups: string[]) {
    setHidden(groups);
    try { sessionStorage.setItem(storageKey, JSON.stringify(groups)); } catch { /* View still works in memory. */ }
  }
  return {
    hidden,
    visible: (item: string | Connection) => groupsFor(item).every(group => !group || !hidden.includes(group)),
    toggle: (group: string) => update(hidden.includes(group) ? hidden.filter(g => group !== g) : [...hidden, group]),
    showAll: () => update([]),
    reveal: (item: string | Connection) => {
      const needed = groupsFor(item);
      if (hidden.some(group => needed.includes(group))) update(hidden.filter(group => !needed.includes(group)));
    },
  };
}
export type HarborLayers = ReturnType<typeof useHarborLayers>;
