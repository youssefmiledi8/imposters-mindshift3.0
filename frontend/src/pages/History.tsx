import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { keepPreviousData, useMutation, useQuery, useQueries, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { ChevronLeft, ChevronRight, Columns2, Eye, GitCompare, History as HistoryIcon, Search, Trash2 } from "lucide-react";
import { api } from "@/lib/api";
import { fmtDate, fmtEnergy, fmtInt, fmtMs, fmtPct, fmtScore, fmtUsd, methodLabel } from "@/lib/format";
import type { HistoryItem, Optimization } from "@/lib/types";
import { cn } from "@/lib/utils";
import { EmptyState, Notice, PageHeader, scoreColor } from "@/components/common";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";

const PAGE_SIZE = 15;

export default function History() {
  const [search, setSearch] = useState("");
  const [debounced, setDebounced] = useState("");
  const [provider, setProvider] = useState("all");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [page, setPage] = useState(1);
  const [selected, setSelected] = useState<number[]>([]);
  const [confirm, setConfirm] = useState<HistoryItem | null>(null);
  const [compareOpen, setCompareOpen] = useState(false);
  const qc = useQueryClient();
  const navigate = useNavigate();

  useEffect(() => {
    const t = setTimeout(() => { setDebounced(search); setPage(1); }, 350);
    return () => clearTimeout(t);
  }, [search]);

  const { data, isLoading, error } = useQuery({
    queryKey: ["history", "list", debounced, provider, from, to, page],
    queryFn: () => api.history({
      search: debounced, provider: provider === "all" ? undefined : provider, date_from: from, date_to: to, page, page_size: PAGE_SIZE,
    }),
    placeholderData: keepPreviousData,
  });

  const del = useMutation({
    mutationFn: (id: number) => api.deleteHistory(id),
    onSuccess: (_, id) => {
      toast.success(`Deleted #${id}`);
      setSelected((s) => s.filter((x) => x !== id));
      qc.invalidateQueries({ queryKey: ["history"] });
      qc.invalidateQueries({ queryKey: ["analytics"] });
    },
    onError: (e: Error) => toast.error(e.message),
  });

  const toggle = (id: number) =>
    setSelected((s) => (s.includes(id) ? s.filter((x) => x !== id) : s.length >= 2 ? [s[1], id] : [...s, id]));
  const pages = data ? Math.max(1, Math.ceil(data.total / PAGE_SIZE)) : 1;
  const filtered = !!(debounced || provider !== "all" || from || to);

  return (
    <div className="fade-in">
      <PageHeader
        title="History"
        description="Every saved optimization. Search, filter, open, compare two runs or delete entries."
        actions={
          <Button variant="secondary" disabled={selected.length !== 2} onClick={() => setCompareOpen(true)}>
            <GitCompare /> Compare selected ({selected.length}/2)
          </Button>
        }
      />

      <Card className="mb-4 p-3">
        <div className="grid gap-2 md:grid-cols-[minmax(0,1fr)_150px_150px_150px]">
          <div className="relative">
            <Search className="absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground" />
            <Input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search prompts or models…" className="pl-8" />
          </div>
          <Select value={provider} onValueChange={(v) => { setProvider(v); setPage(1); }}>
            <SelectTrigger><SelectValue /></SelectTrigger>
            <SelectContent>
              <SelectItem value="all">All providers</SelectItem>
              <SelectItem value="gemini">Gemini</SelectItem>
              <SelectItem value="groq">Groq</SelectItem>
            </SelectContent>
          </Select>
          <Input type="date" value={from} onChange={(e) => { setFrom(e.target.value); setPage(1); }} aria-label="From date" />
          <Input type="date" value={to} onChange={(e) => { setTo(e.target.value); setPage(1); }} aria-label="To date" />
        </div>
      </Card>

      {error && <Notice tone="error">{(error as Error).message}</Notice>}
      {isLoading ? <Skeleton className="h-96" /> : data && data.items.length === 0 ? (
        <EmptyState icon={HistoryIcon} title={filtered ? "No matching entries" : "No history yet"}
          action={!filtered && <Button asChild><Link to="/playground">Open Playground</Link></Button>}>
          {filtered ? "Try a different search or clear the filters." : "Optimizations you save appear here."}
        </EmptyState>
      ) : data && (
        <Card className="overflow-hidden">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead className="w-8" />
                <TableHead>Prompt</TableHead>
                <TableHead>Provider / model</TableHead>
                <TableHead className="text-right">Tokens</TableHead>
                <TableHead className="text-right">Reduction</TableHead>
                <TableHead className="text-right">Cost saved</TableHead>
                <TableHead className="text-right">Quality</TableHead>
                <TableHead className="text-right">Actions</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {data.items.map((it) => (
                <TableRow key={it.id} data-state={selected.includes(it.id) ? "selected" : undefined}>
                  <TableCell>
                    <input type="checkbox" aria-label={`Select #${it.id}`} className="size-3.5 cursor-pointer accent-[var(--primary)]"
                      checked={selected.includes(it.id)} onChange={() => toggle(it.id)} />
                  </TableCell>
                  <TableCell className="max-w-[340px]">
                    <div className="truncate">{it.preview}</div>
                    <div className="mt-0.5 flex items-center gap-1.5 text-[11px] text-muted-foreground">
                      #{it.id} · {fmtDate(it.created_at)}
                      {it.compression_method !== "llmlingua2" && <Badge variant="warning">{methodLabel[it.compression_method] ?? it.compression_method}</Badge>}
                      {it.has_inference && <Badge variant="secondary">run</Badge>}
                    </div>
                  </TableCell>
                  <TableCell>
                    <div className="text-xs capitalize">{it.provider}</div>
                    <div className="font-mono text-[11px] text-muted-foreground">{it.model}</div>
                  </TableCell>
                  <TableCell className="text-right tabular">
                    {fmtInt(it.original_tokens)} → {fmtInt(it.compressed_tokens)}
                    {!it.token_count_exact && <span className="ml-1 text-[10px] text-muted-foreground">est.</span>}
                  </TableCell>
                  <TableCell className="text-right tabular">{fmtPct(it.compression_percentage)}</TableCell>
                  <TableCell className="text-right tabular">{fmtUsd(it.estimated_cost_saved)}</TableCell>
                  <TableCell className={cn("text-right tabular", scoreColor(it.overall_score))}>{fmtScore(it.overall_score)}</TableCell>
                  <TableCell className="text-right">
                    <div className="flex justify-end gap-0.5">
                      <Button size="icon-sm" variant="ghost" aria-label="View" onClick={() => navigate(`/comparison?id=${it.id}`)}><Eye /></Button>
                      <Button size="icon-sm" variant="ghost" aria-label="Delete" className="hover:text-destructive" onClick={() => setConfirm(it)}><Trash2 /></Button>
                    </div>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
          <div className="flex items-center justify-between border-t px-4 py-2.5 text-xs text-muted-foreground">
            <span>{fmtInt(data.total)} entries</span>
            <div className="flex items-center gap-2">
              <Button size="icon-sm" variant="ghost" disabled={page <= 1} onClick={() => setPage(page - 1)} aria-label="Previous page"><ChevronLeft /></Button>
              <span className="tabular">{page} / {pages}</span>
              <Button size="icon-sm" variant="ghost" disabled={page >= pages} onClick={() => setPage(page + 1)} aria-label="Next page"><ChevronRight /></Button>
            </div>
          </div>
        </Card>
      )}

      <Dialog open={!!confirm} onOpenChange={(o) => !o && setConfirm(null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Delete optimization #{confirm?.id}?</DialogTitle>
            <DialogDescription>The prompts, responses, quality evaluation and eco metrics of this entry are permanently removed.</DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="outline" onClick={() => setConfirm(null)}>Cancel</Button>
            <Button variant="destructive" onClick={() => { if (confirm) del.mutate(confirm.id); setConfirm(null); }}><Trash2 /> Delete</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <Dialog open={compareOpen} onOpenChange={setCompareOpen}>
        <DialogContent className="sm:max-w-3xl">
          <DialogHeader>
            <DialogTitle>Compare operations</DialogTitle>
            <DialogDescription>Side-by-side metrics of the two selected optimizations.</DialogDescription>
          </DialogHeader>
          {compareOpen && selected.length === 2 && <CompareTwo ids={selected as [number, number]} />}
        </DialogContent>
      </Dialog>
    </div>
  );
}

function CompareTwo({ ids }: { ids: [number, number] }) {
  const results = useQueries({ queries: ids.map((id) => ({ queryKey: ["history", "item", id], queryFn: () => api.historyItem(id) })) });
  if (results.some((r) => r.isLoading)) return <Skeleton className="h-64" />;
  const [a, b] = results.map((r) => r.data) as [Optimization | undefined, Optimization | undefined];
  if (!a || !b) return <Notice tone="error">Could not load both entries.</Notice>;
  const rows: [string, (o: Optimization) => string, ((o: Optimization) => number | null)?, boolean?][] = [
    ["Provider / model", (o) => `${o.provider} / ${o.model}`],
    ["Date", (o) => fmtDate(o.created_at)],
    ["Compression method", (o) => methodLabel[o.compression.method] ?? o.compression.method],
    ["Target retention", (o) => `${Math.round(o.compression.target_rate * 100)}%`],
    ["Original tokens", (o) => fmtInt(o.tokens.original_tokens)],
    ["Compressed tokens", (o) => fmtInt(o.tokens.compressed_tokens), (o) => o.tokens.compressed_tokens, false],
    ["Reduction", (o) => fmtPct(o.tokens.reduction_percentage), (o) => o.tokens.reduction_percentage, true],
    ["Processing time", (o) => fmtMs(o.timings.total_ms), (o) => o.timings.total_ms ?? null, false],
    ["Energy saved (est.)", (o) => fmtEnergy(o.eco.energy_wh), (o) => o.eco.energy_wh, true],
    ["Cost saved (est.)", (o) => fmtUsd(o.eco.cost_saved_usd), (o) => o.eco.cost_saved_usd, true],
    ["Overall quality", (o) => fmtScore(o.quality?.overall_score), (o) => o.quality?.overall_score ?? null, true],
  ];
  return (
    <div className="max-h-[65vh] overflow-auto">
      <Table>
        <TableHeader>
          <TableRow><TableHead>Metric</TableHead><TableHead>#{a.id}</TableHead><TableHead>#{b.id}</TableHead></TableRow>
        </TableHeader>
        <TableBody>
          {rows.map(([label, fmt, num, higherBetter]) => {
            const va = num?.(a), vb = num?.(b);
            const win = va != null && vb != null && va !== vb ? ((va > vb) === higherBetter ? "a" : "b") : null;
            return (
              <TableRow key={label}>
                <TableCell className="text-muted-foreground">{label}</TableCell>
                <TableCell className={cn("tabular", win === "a" && "text-success font-medium")}>{fmt(a)}</TableCell>
                <TableCell className={cn("tabular", win === "b" && "text-success font-medium")}>{fmt(b)}</TableCell>
              </TableRow>
            );
          })}
        </TableBody>
      </Table>
      <div className="mt-4 grid gap-3 md:grid-cols-2">
        {[a, b].map((o) => (
          <div key={o.id} className="rounded-lg border bg-muted/20 p-3">
            <div className="mb-1.5 flex items-center justify-between text-xs text-muted-foreground">
              <span>#{o.id} compressed prompt</span>
              <Link to={`/comparison?id=${o.id}`} className="inline-flex items-center gap-1 text-primary hover:underline"><Columns2 className="size-3" />Open</Link>
            </div>
            <pre className="max-h-40 overflow-auto font-mono text-[11.5px] whitespace-pre-wrap break-words">{o.compressed_prompt}</pre>
          </div>
        ))}
      </div>
    </div>
  );
}
