import { useEffect } from "react";
import { useSearchParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { lastOptimizationId, useWorkspace } from "@/context/workspace";
import { useOptimization } from "@/hooks/queries";

/** Resolve which saved optimization a page shows: ?id=, else the current one, else the latest. */
export function useSelectedOptimization() {
  const [params, setParams] = useSearchParams();
  const { current } = useWorkspace();
  const fromUrl = params.get("id") ? Number(params.get("id")) : null;
  const fallbackId = current?.id ?? lastOptimizationId();
  const latest = useQuery({
    queryKey: ["history", "latest"],
    queryFn: () => api.history({ page_size: 1 }),
    enabled: !fromUrl && !fallbackId,
  });
  const id = fromUrl ?? fallbackId ?? latest.data?.items[0]?.id ?? null;
  const query = useOptimization(id);

  useEffect(() => {
    if (!fromUrl && id) setParams({ id: String(id) }, { replace: true });
  }, [fromUrl, id, setParams]);

  return {
    id,
    setId: (v: number) => setParams({ id: String(v) }),
    data: query.data,
    isLoading: query.isLoading || latest.isLoading,
    error: query.error,
    empty: !id && latest.isSuccess,
  };
}
