import { useState } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { PolarAngleAxis, PolarGrid, PolarRadiusAxis, Radar, RadarChart, ResponsiveContainer, Legend, Tooltip as RTooltip } from "recharts";
import { toast } from "sonner";
import { AlertTriangle, CheckCircle2, CircleSlash, Loader2, Play, ShieldCheck } from "lucide-react";
import { api, ApiError } from "@/lib/api";
import { fmtDate, fmtScore, verdictLabel } from "@/lib/format";
import type { EvalMode, Optimization, Quality } from "@/lib/types";
import { cn } from "@/lib/utils";
import { useAnalytics } from "@/hooks/queries";
import { useSelectedOptimization } from "@/hooks/useSelectedOptimization";
import {
  chartTooltipStyle, ConfigNotice, EmptyState, Notice, PageHeader, ResultPicker, ScoreRing, scoreBg, scoreColor,
} from "@/components/common";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { Switch } from "@/components/ui/switch";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";

const METRICS: { key: keyof Quality; label: string; help: string }[] = [
  { key: "semantic_similarity", label: "Semantic similarity", help: "Cosine similarity of Sentence-Transformers embeddings of the two responses. Closeness of meaning — not factual correctness." },
  { key: "instruction_preservation", label: "Instruction preservation", help: "LLM judge: does the optimized response respect every instruction of the original prompt? Without a judge: share of constraints (numbers, negations, formats, identifiers) retained in the compressed prompt." },
  { key: "relevance", label: "Answer relevance", help: "LLM judge: does the optimized response address the task?" },
  { key: "factual_consistency", label: "Factual consistency", help: "LLM judge: are the optimized response's claims consistent with the baseline response? Consistency with the baseline, not ground truth." },
  { key: "completeness", label: "Completeness", help: "LLM judge: are all parts of the task covered?" },
];

const SOURCE_LABEL = (s?: string) =>
  !s ? "" : s.startsWith("llm_judge") ? `LLM judge · ${s.split(":").slice(1).join(":")}` :
  s.startsWith("sentence-transformers") ? "Sentence-Transformers" :
  s === "structural_constraint_retention" ? "Structural check" : s;

export default function QualityPage() {
  const sel = useSelectedOptimization();
  const { data: agg } = useAnalytics("all");
  return (
    <div className="fade-in">
      <PageHeader
        title="Quality Evaluation"
        description="Does the compressed prompt still get the same answer? Baseline (cleaned prompt) and optimized (compressed prompt) responses are generated with identical settings and compared."
        actions={<ResultPicker value={sel.id} onChange={sel.setId} />}
      />

      {agg && agg.totals.with_quality > 0 && (
        <Card className="mb-5 p-4">
          <div className="mb-3 text-xs text-muted-foreground">Averages across {agg.totals.with_quality} evaluated optimization(s)</div>
          <div className="grid grid-cols-3 gap-3 sm:grid-cols-6">
            {[...METRICS, { key: "overall_score" as keyof Quality, label: "Overall", help: "" }].map((m) => {
              const v = agg.quality_averages[m.key as string];
              return (
                <div key={m.key as string}>
                  <div className="truncate text-[11px] text-muted-foreground">{m.label}</div>
                  <div className={cn("text-lg font-semibold tabular", scoreColor(v))}>{fmtScore(v)}</div>
                  <div className="text-[10px] text-muted-foreground">n = {agg.quality_samples[m.key as string] ?? 0}</div>
                </div>
              );
            })}
          </div>
        </Card>
      )}

      {sel.empty && (
        <EmptyState icon={ShieldCheck} title="No optimizations yet" action={<Button asChild><Link to="/playground">Open Playground</Link></Button>}>
          Optimize a prompt first, then evaluate it here.
        </EmptyState>
      )}
      {sel.isLoading && <Skeleton className="h-96 w-full" />}
      {sel.data && <Evaluation o={sel.data} />}
    </div>
  );
}

function Evaluation({ o }: { o: Optimization }) {
  const qc = useQueryClient();
  const [mode, setMode] = useState<EvalMode>(o.quality?.mode ?? "full");
  const [regenerate, setRegenerate] = useState(false);
  const run = useMutation({
    mutationFn: () => api.evaluate({
      optimization_id: o.id!, mode, regenerate,
      temperature: o.inference?.temperature, max_output_tokens: o.inference?.max_output_tokens,
    }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["history"] });
      qc.invalidateQueries({ queryKey: ["analytics"] });
      toast.success("Evaluation complete");
    },
    onError: (e: Error) => !(e instanceof ApiError && e.code === "provider_not_configured") && toast.error(e.message),
  });
  const q = o.quality;
  const calls = mode === "full" ? (o.inference?.baseline && !regenerate ? "1 judge call" : "2 generations + 1 judge call")
    : mode === "economy" ? (o.inference?.baseline && !regenerate ? "no API calls" : "2 generations") : "no API calls";

  return (
    <div className="space-y-5">
      <Card className="p-4">
        <div className="flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
          <div className="text-xs text-muted-foreground">
            <Badge variant="secondary" className="mr-2">#{o.id}</Badge>
            {fmtDate(o.created_at)} · {o.provider} / <span className="font-mono">{o.model}</span>
          </div>
          <div className="flex flex-wrap items-center gap-3">
            <Select value={mode} onValueChange={(v) => setMode(v as EvalMode)}>
              <SelectTrigger className="h-8 w-60 text-xs"><SelectValue /></SelectTrigger>
              <SelectContent>
                <SelectItem value="full">Full — embeddings + LLM judge</SelectItem>
                <SelectItem value="economy">Economy — embeddings + structural</SelectItem>
                <SelectItem value="prompt_only">Prompt-only — no API calls</SelectItem>
              </SelectContent>
            </Select>
            {mode !== "prompt_only" && (
              <label className="flex items-center gap-2 text-xs text-muted-foreground">
                <Switch checked={regenerate} onCheckedChange={setRegenerate} /> Regenerate responses
              </label>
            )}
            <Button size="sm" onClick={() => run.mutate()} disabled={run.isPending}>
              {run.isPending ? <Loader2 className="animate-spin" /> : <Play />} Run evaluation
            </Button>
            <span className="text-[11px] text-muted-foreground">Cost: {calls}</span>
          </div>
        </div>
      </Card>
      {run.error instanceof ApiError && run.error.code === "provider_not_configured" && <ConfigNotice provider={o.provider} />}

      {!q ? (
        <EmptyState icon={ShieldCheck} title="Not evaluated yet">Choose a mode and run the evaluation.</EmptyState>
      ) : (
        <Report q={q} />
      )}
    </div>
  );
}

function Report({ q }: { q: Quality }) {
  const radar = q.judge ? [
    { metric: "Instructions", baseline: q.judge.reference_scores.instruction_following, optimized: q.instruction_preservation },
    { metric: "Relevance", baseline: q.judge.reference_scores.relevance, optimized: q.relevance },
    { metric: "Completeness", baseline: q.judge.reference_scores.completeness, optimized: q.completeness },
    { metric: "Consistency", baseline: 1, optimized: q.factual_consistency },
    { metric: "Similarity", baseline: 1, optimized: q.semantic_similarity },
  ].map((r) => ({ ...r, baseline: (r.baseline ?? 0) * 100, optimized: (r.optimized ?? 0) * 100 })) : null;

  return (
    <div className="space-y-5">
      {q.errors.map((e, i) => <Notice key={i} tone="error">{e}</Notice>)}

      <div className="grid gap-5 lg:grid-cols-[300px_minmax(0,1fr)]">
        <Card className="flex flex-col items-center justify-center gap-3 p-6 text-center">
          <ScoreRing value={q.overall_score} size={132} label="overall" />
          <div className={cn("text-sm font-medium", scoreColor(q.overall_score))}>{verdictLabel[q.verdict]}</div>
          <div className="text-[11px] text-muted-foreground">
            {q.mode} mode · weighted mean of {METRICS.filter((m) => q[m.key] != null).length} available metric(s)
          </div>
          {q.prompt_level_score != null && (
            <div className="mt-1 w-full rounded-md border bg-muted/30 px-3 py-2 text-left text-[11px]">
              <div className="flex justify-between"><span className="text-muted-foreground">Prompt similarity</span><span className="tabular">{fmtScore(q.prompt_similarity)}</span></div>
              <div className="flex justify-between"><span className="text-muted-foreground">Constraint retention</span><span className="tabular">{fmtScore(q.constraint_retention.score)}</span></div>
            </div>
          )}
        </Card>

        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
          {METRICS.map((m) => {
            const v = q[m.key] as number | null;
            return (
              <Card key={m.key as string} className="p-4">
                <div className="flex items-center justify-between">
                  <Tooltip>
                    <TooltipTrigger asChild><span className="cursor-help text-xs font-medium text-muted-foreground">{m.label}</span></TooltipTrigger>
                    <TooltipContent>{m.help}</TooltipContent>
                  </Tooltip>
                  {v != null ? <CheckCircle2 className={cn("size-3.5", scoreColor(v))} /> : <CircleSlash className="size-3.5 text-muted-foreground" />}
                </div>
                <div className={cn("mt-2 text-2xl font-semibold tabular", scoreColor(v))}>{fmtScore(v)}</div>
                <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-muted">
                  <div className={cn("h-full rounded-full transition-all duration-700", scoreBg(v))} style={{ width: `${(v ?? 0) * 100}%` }} />
                </div>
                <div className="mt-2 text-[11px] text-muted-foreground">
                  {v != null ? SOURCE_LABEL(q.sources[m.key as string]) : <span className="text-warning">Not computed: {q.missing[m.key as string] ?? "unavailable"}</span>}
                </div>
              </Card>
            );
          })}
        </div>
      </div>

      <div className="grid gap-5 lg:grid-cols-2">
        {radar && (
          <Card>
            <CardHeader><CardTitle>Baseline vs optimized (judge scores)</CardTitle><CardDescription>Similarity & consistency are relative to the baseline (= 100)</CardDescription></CardHeader>
            <CardContent className="h-72">
              <ResponsiveContainer>
                <RadarChart data={radar} outerRadius="72%">
                  <PolarGrid stroke="var(--border)" />
                  <PolarAngleAxis dataKey="metric" tick={{ fill: "var(--muted-foreground)", fontSize: 11 }} />
                  <PolarRadiusAxis domain={[0, 100]} tick={false} axisLine={false} />
                  <Radar name="Baseline" dataKey="baseline" stroke="var(--chart-1)" fill="var(--chart-1)" fillOpacity={0.12} />
                  <Radar name="Optimized" dataKey="optimized" stroke="var(--chart-2)" fill="var(--chart-2)" fillOpacity={0.25} />
                  <Legend wrapperStyle={{ fontSize: 11 }} />
                  <RTooltip {...chartTooltipStyle} formatter={(v: number) => Math.round(v)} />
                </RadarChart>
              </ResponsiveContainer>
            </CardContent>
          </Card>
        )}

        <Card>
          <CardHeader><CardTitle>Findings</CardTitle><CardDescription>What the evaluators flagged</CardDescription></CardHeader>
          <CardContent className="space-y-4 text-sm">
            {q.judge?.summary && <p className="text-[13px] text-foreground/85">{q.judge.summary}</p>}
            <FindingList title="Violated instructions" items={q.judge?.violated_instructions} />
            <FindingList title="Contradictions with baseline" items={q.judge?.contradictions} />
            <div>
              <div className="mb-1.5 text-xs font-medium text-muted-foreground">
                Constraints missing from compressed prompt ({q.constraint_retention.missing.length} of {q.constraint_retention.total})
              </div>
              {q.constraint_retention.missing.length === 0 ? (
                <div className="flex items-center gap-1.5 text-xs text-success"><CheckCircle2 className="size-3.5" />All detected constraints retained</div>
              ) : (
                <div className="flex flex-wrap gap-1">
                  {q.constraint_retention.missing.map((m, i) => <Badge key={i} variant="destructive" className="font-mono">{m.type}: {m.value}</Badge>)}
                </div>
              )}
            </div>
            {Object.keys(q.missing).length > 0 && (
              <div>
                <div className="mb-1.5 text-xs font-medium text-muted-foreground">Metrics not computed</div>
                <ul className="space-y-1 text-xs">
                  {Object.entries(q.missing).map(([k, v]) => <li key={k}><span className="font-mono text-foreground/80">{k}</span> — <span className="text-muted-foreground">{v}</span></li>)}
                </ul>
              </div>
            )}
          </CardContent>
        </Card>
      </div>

      <Notice tone="info" title="How to read these scores">{q.disclaimer}</Notice>
    </div>
  );
}

function FindingList({ title, items }: { title: string; items?: string[] }) {
  if (!items) return null;
  return (
    <div>
      <div className="mb-1.5 text-xs font-medium text-muted-foreground">{title}</div>
      {items.length === 0 ? (
        <div className="flex items-center gap-1.5 text-xs text-success"><CheckCircle2 className="size-3.5" />None</div>
      ) : (
        <ul className="space-y-1">
          {items.map((it, i) => <li key={i} className="flex gap-1.5 text-xs"><AlertTriangle className="mt-0.5 size-3 shrink-0 text-warning" />{it}</li>)}
        </ul>
      )}
    </div>
  );
}
