import { createContext, useContext, useMemo, useState, type ReactNode } from "react";
import type { Optimization } from "@/lib/types";

/** Holds the most recent optimization so Comparison / Quality pages can show it immediately. */
interface WorkspaceState {
  current: Optimization | null;
  setCurrent: (o: Optimization | null) => void;
}

const WorkspaceContext = createContext<WorkspaceState | null>(null);
const KEY = "po_current_id";

export function WorkspaceProvider({ children }: { children: ReactNode }) {
  const [current, setCurrentState] = useState<Optimization | null>(null);
  const value = useMemo<WorkspaceState>(() => ({
    current,
    setCurrent: (o) => {
      setCurrentState(o);
      if (o?.id) sessionStorage.setItem(KEY, String(o.id));
    },
  }), [current]);
  return <WorkspaceContext.Provider value={value}>{children}</WorkspaceContext.Provider>;
}

export function useWorkspace() {
  const ctx = useContext(WorkspaceContext);
  if (!ctx) throw new Error("useWorkspace must be used inside WorkspaceProvider");
  return ctx;
}

export const lastOptimizationId = () => {
  const v = sessionStorage.getItem(KEY);
  return v ? Number(v) : null;
};
