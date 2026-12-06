import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";

export const useSettings = () => useQuery({ queryKey: ["settings"], queryFn: api.settings, staleTime: 30_000 });
export const useHealth = () =>
  useQuery({ queryKey: ["health"], queryFn: api.health, refetchInterval: (q) =>
    q.state.data?.compression_model.status === "loading" ? 3000 : 30_000 });
export const useAnalytics = (period: string, provider?: string) =>
  useQuery({ queryKey: ["analytics", period, provider], queryFn: () => api.analytics(period, provider) });
export const useOptimization = (id: number | null) =>
  useQuery({ queryKey: ["history", "item", id], queryFn: () => api.historyItem(id!), enabled: !!id });
