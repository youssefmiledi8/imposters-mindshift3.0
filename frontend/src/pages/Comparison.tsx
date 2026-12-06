import { useState } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { ArrowRight, Columns2, Loader2, Play } from "lucide-react";
import { api, ApiError } from "@/lib/api";
import { fmtDate, fmtInt, fmtMs, fmtPct, methodLabel, tokenMethodLabel } from "@/lib/format";
import type { LLMResponse, Optimization } from "@/lib/types";
import { useSelectedOptimization } from "@/hooks/useSelectedOptimization";
import {
  ConfigNotice, CopyButton, DiffView, EmptyState, ExactBadge, Notice, PageHeader, ResultPicker, StatCard,
} from "@/components/common";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { Switch } from "@/components/ui/switch";

export default function Comparison() {
  const sel = useSelectedOptimization();
  return (
    <div className="fade-in">
      <PageHeader
        title="Comparison"
        description="Original and compressed prompts side by side, with removed content highlighted, and the responses each one produced."
        actions={<ResultPicker value={sel.id} onChange={sel.setId} />}
      />
      {sel.empty && (
        <EmptyState icon={Columns2} title="Nothing to compare yet" action={<Button asChild><Link to="/playground">Open Playground</Link></Button>}>
          Optimize a prompt in the Playground; saved results appear here.
        </EmptyState>
      )}
      {sel.isLoading && <Skeleton className="h-96 w-full" />}
      {sel.error && <Notice tone="error">{(sel.error as Error).message}</Notice>}
      {sel.data && <ComparisonView o={sel.data} />}
    </div>
  );
}

function ComparisonView({ o }: { o: Optimization }) {
  const [highlight, setHighlight] = useState(true);
  const qc = useQueryClient();
  const t = o.tokens;
  const removedWords = o.diff.filter((s) => s.op === "removed").reduce((n, s) => n + s.text.trim().split(/\s+/).filter(Boolean).length, 0);

  const generate = useMutation({
    mutationFn: () => api.evaluate({ optimization_id: o.id!, mode: "economy", temperature: o.inference?.temperature, max_output_tokens: o.inference?.max_output_tokens }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["history"] });
      qc.invalidateQueries({ queryKey: ["analytics"] });
      toast.success("Responses generated");
    },
    onError: (e: Error) => !(e instanceof ApiError && e.code === "provider_not_configured") && toast.error(e.message),
  });

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
        <Badge variant="secondary">#{o.id}</Badge>
        <span>{fmtDate(o.created_at)}</span>·<span>{o.provider} / <span className="font-mono">{o.model}</span></span>·
        <Badge variant={o.compression.method === "llmlingua2" ? "violet" : "warning"}>{methodLabel[o.compression.method] ?? o.compression.method}</Badge>
        <ExactBadge exact={t.exact} method={tokenMethodLabel(t.method)} />
      </div>

      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <StatCard label="Original tokens" value={fmtInt(t.original_tokens)} />
        <StatCard label="Compressed tokens" value={fmtInt(t.compressed_tokens)} accent="text-violet" />
        <StatCard label="Tokens saved" value={fmtInt(t.tokens_saved)} sub={`${removedWords} words removed`} />
        <StatCard label="Compression" value={fmtPct(t.reduction_percentage)} sub={`target keep ${Math.round(o.compression.target_rate * 100)}%`} />
      </div>

      <div className="flex items-center gap-2">
        <Switch id="hl" checked={highlight} onCheckedChange={setHighlight} />
        <Label htmlFor="hl" className="text-foreground">Highlight removed content</Label>
        <span className="ml-2 inline-flex items-center gap-1.5 text-[11px] text-muted-foreground"><span className="diff-removed px-1">removed</span> by cleaning or LLMLingua-2</span>
      </div>

      <div className="grid gap-5 lg:grid-cols-2">
        <PromptPanel title="Original prompt" tokens={t.original_tokens} copy={o.original_prompt}>
          {highlight ? <DiffView segments={o.diff} mode="before" /> : <Plain text={o.original_prompt} />}
        </PromptPanel>
        <PromptPanel title="Compressed prompt" tokens={t.compressed_tokens} copy={o.compressed_prompt} accent>
          {highlight ? <DiffView segments={o.diff} mode="after" /> : <Plain text={o.compressed_prompt} />}
        </PromptPanel>
      </div>

      <div className="flex items-center justify-between pt-2">
        <h2 className="text-base font-semibold">Generated responses</h2>
        {o.id && !o.inference?.baseline && (
          <Button size="sm" onClick={() => generate.mutate()} disabled={generate.isPending}>
            {generate.isPending ? <Loader2 className="animate-spin" /> : <Play />} Generate both responses
          </Button>
        )}
      </div>
      {generate.error instanceof ApiError && generate.error.code === "provider_not_configured" && <ConfigNotice provider={o.provider} />}
      {o.inference ? (
        <div className="grid gap-5 lg:grid-cols-2">
          <ResponsePanel title="Baseline · cleaned prompt" r={o.inference.baseline} err={o.inference.errors.baseline} />
          <ResponsePanel title="Optimized · compressed prompt" r={o.inference.optimized} err={o.inference.errors.optimized} accent />
        </div>
      ) : (
        <EmptyState icon={Play} title="No responses generated for this optimization">
          Generate both responses with identical settings to compare output quality and measured token usage.
        </EmptyState>
      )}
      {o.inference?.baseline && o.inference.optimized && (
        <Card>
          <CardHeader><CardTitle>Measured usage (provider-reported)</CardTitle><CardDescription>Exact token counts returned by {o.provider}</CardDescription></CardHeader>
          <CardContent className="grid grid-cols-2 gap-4 text-sm sm:grid-cols-4">
            <Metric k="Input tokens" a={o.inference.baseline.input_tokens} b={o.inference.optimized.input_tokens} />
            <Metric k="Output tokens" a={o.inference.baseline.output_tokens} b={o.inference.optimized.output_tokens} />
            <Metric k="Latency (ms)" a={o.inference.baseline.latency_ms} b={o.inference.optimized.latency_ms} />
            <div className="flex items-end">
              <Button asChild variant="outline" size="sm"><Link to={`/quality?id=${o.id}`}>Quality evaluation <ArrowRight /></Link></Button>
            </div>
          </CardContent>
        </Card>
      )}
    </div>
  );
}

function Plain({ text }: { text: string }) {
  return <div className="font-mono text-[12.5px] leading-relaxed whitespace-pre-wrap break-words">{text}</div>;
}

function PromptPanel({ title, tokens, copy, children, accent }: { title: string; tokens: number; copy: string; children: React.ReactNode; accent?: boolean }) {
  return (
    <Card className={accent ? "ring-1 ring-violet/20" : ""}>
      <div className="flex items-center justify-between border-b px-4 py-2.5">
        <div className="text-sm font-medium">{title} <span className="ml-1 text-xs font-normal text-muted-foreground tabular">{fmtInt(tokens)} tokens</span></div>
        <CopyButton text={copy} />
      </div>
      <div className="max-h-[480px] overflow-auto px-4 py-3">{children}</div>
    </Card>
  );
}

function ResponsePanel({ title, r, err, accent }: { title: string; r: LLMResponse | null; err?: string; accent?: boolean }) {
  return (
    <Card className={accent ? "ring-1 ring-violet/20" : ""}>
      <div className="flex flex-wrap items-center justify-between gap-2 border-b px-4 py-2.5">
        <div className="text-sm font-medium">{title}</div>
        {r && <div className="flex items-center gap-1 text-[11px] text-muted-foreground tabular">{fmtInt(r.input_tokens)} in · {fmtInt(r.output_tokens)} out · {fmtMs(r.latency_ms)}<CopyButton text={r.text} label="" /></div>}
      </div>
      {r ? (
        <pre className="max-h-[420px] overflow-auto px-4 py-3 text-[12.5px] leading-relaxed whitespace-pre-wrap break-words">{r.text}</pre>
      ) : (
        <div className="px-4 py-4 text-sm text-destructive">{err ?? "Not generated"}</div>
      )}
    </Card>
  );
}

function Metric({ k, a, b }: { k: string; a: number | null; b: number | null }) {
  const delta = a != null && b != null ? b - a : null;
  return (
    <div>
      <div className="text-xs text-muted-foreground">{k}</div>
      <div className="mt-1 tabular">{fmtInt(a)} → <span className="font-medium">{fmtInt(b)}</span></div>
      {delta != null && <div className={delta <= 0 ? "text-xs text-success tabular" : "text-xs text-warning tabular"}>{delta > 0 ? "+" : ""}{fmtInt(delta)}</div>}
    </div>
  );
}
