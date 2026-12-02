import type { DecisionClassification } from "./decision";

export type ActiveCockpitContext =
  | {
      kind: "node";
      source: "ask" | "map" | "recommendations" | "dashboard";
      nodeId: string;
      label?: string;
      nodeType?: string;
      clusterId?: string;
      viewMode?: "summary" | "full";
      // Related handles (repo:path[:line]): when the node is not on the Map, a dashed line is drawn to it
      // from the first of these that is.
      anchors?: string[];
    }
  | {
      kind: "cluster";
      source: "ask" | "map" | "recommendations" | "settings" | "dashboard";
      clusterId: string;
      label?: string;
    }
  | {
      kind: "overlap-finding";
      source: "map" | "findings" | "dashboard";
      fingerprint: string;
      method: string;
      detail: string;
      locations: string[];
      action?: string;
    }
  | {
      kind: "recommendation";
      source: "recommendations";
      recommendationId: string;
      label?: string;
    }
  | {
      kind: "decision";
      source: "decisions" | "map";
      decisionId: string;
      targetId: string;
      label?: string;
      classification?: DecisionClassification;
    };

export type ActiveCockpitContextHandler = (context: ActiveCockpitContext | null) => void;
