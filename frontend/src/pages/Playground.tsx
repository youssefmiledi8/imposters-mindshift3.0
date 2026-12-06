import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Bar, BarChart, Cell, LabelList, ResponsiveContainer, Tooltip as RTooltip, XAxis, YAxis } from "recharts";
import { toast } from "sonner";
import {
  ArrowRight, ClipboardPaste, Clock, Coins, Cpu, Eraser, FileText, Gauge, Loader2, Play, ShieldCheck,
  SlidersHorizontal, Sparkles, Wand2,
} from "lucide-react";
import { api, ApiError, type RunParams } from "@/lib/api";
import { fmtInt, fmtMs, fmtPct, fmtScore, fmtUsd, methodLabel, tokenMethodLabel, verdictLabel } from "@/lib/format";
import type { EvalMode, Optimization, Provider } from "@/lib/types";
import { cn } from "@/lib/utils";
import { useSettings } from "@/hooks/queries";
import { useWorkspace } from "@/context/workspace";
import {
  chartTooltipStyle, ConfigNotice, CopyButton, EstimateBadge, ExactBadge, Notice, PageHeader, scoreColor,
} from "@/components/common";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Separator } from "@/components/ui/separator";
import { Slider } from "@/components/ui/slider";
import { Switch } from "@/components/ui/switch";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Textarea } from "@/components/ui/textarea";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";

const EXAMPLE = `Hello! I was wondering if you could please help me write a short product announcement email for our customers.

The email must announce the launch of our new analytics dashboard, version 3.2, which will be available to all customers on March 15, 2026. The main new features are real-time KPI tracking, custom report scheduling, and an export to CSV and PDF. Please do not mention pricing, and do not promise any features that are not listed above.

Basically, the tone should be friendly but professional, and the email should be under 150 words. Include a clear call to action that links to https://example.com/dashboard. Also, please make sure to add a subject line at the very top.

Thank you so much in advance!`;

const PROVIDERS: { id: Provider; label: string }[] = [
  { id: "gemini", label: "Gemini" },
  { id: "groq", label: "Groq" },
];

function useDebounced<T>(value: T, ms: number) {
  const [v, setV] = useState(value);
  useEffect(() => {
    const t = setTimeout(() => setV(value), ms);
    return () => clearTimeout(t);
  }, [value, ms]);
  return v;
}

export default function Playground() {
  const { data: settings } = useSettings();
  const prefs = settings?.preferences;
  const { current, setCurrent } = useWorkspace();
  const qc = useQueryClient();

  const [prompt, setPrompt] = useState("");
  const [provider, setProvider] = useState<Provider>("gemini");
  const [model, setModel] = useState("gemini-2.5-flash");
  const [rate, setRate] = useState(0.5);
  const [minTokens, setMinTokens] = useState(0);
  const [temperature, setTemperature] = useState(0.2);
  const [maxTokens, setMaxTokens] = useState(1024);
  const [preserveConstraints, setPreserveConstraints] = useState(true);
  const [preserveEntities, setPreserveEntities] = useState(true);
  const [removeFillers, setRemoveFillers] = useState(true);
  const [terms, setTerms] = useState("");
  const [runBaseline, setRunBaseline] = useState(true);
  const [evalMode, setEvalMode] = useState<EvalMode | "none">("economy");
  const [initialized, setInitialized] = useState(false);

  // Apply user defaults once settings arrive.
  useEffect(() => {
    if (!prefs || initialized) return;
    setProvider(prefs.default_provider);
    setModel(prefs.default_models[prefs.default_provider]);
    setRate(prefs.default_rate);
    setTemperature(prefs.default_temperature);
    setMaxTokens(prefs.default_max_output_tokens);
    setPreserveConstraints(prefs.preserve_constraints);
    setPreserveEntities(prefs.preserve_entities);
    setRemoveFillers(prefs.remove_fillers);
    setEvalMode(prefs.default_eval_mode);
    setInitialized(true);
  }, [prefs, initialized]);

  const providerStatus = settings?.providers.find((p) => p.provider === provider);
  const liveModels = useQuery({
    queryKey: ["models", provider, providerStatus?.configured],
    queryFn: () => api.providerModels(provider),
    enabled: !!providerStatus?.configured,
    staleTime: 5 * 60_000,
  });
  const modelOptions = useMemo(() => {
    const set = new Set<string>(providerStatus?.models.map((m) => m.id) ?? []);
    liveModels.data?.models.forEach((m) => set.add(m));
    set.add(model);
    return [...set];
  }, [providerStatus, liveModels.data, model]);

  const debounced = useDebounced(prompt, 600);
  const liveCount = useQuery({
    queryKey: ["count", debounced],
    queryFn: () => api.countTokens([debounced]),
    enabled: debounced.trim().length > 0,
    staleTime: Infinity,
  });

  const params = (): RunParams => ({
    prompt, provider, model, rate, min_tokens_kept: minTokens,
    preserve_terms: terms.split(",").map((t) => t.trim()).filter(Boolean),
    preserve_constraints: preserveConstraints, preserve_entities: preserveEntities, remove_fillers: removeFillers,
    temperature, max_output_tokens: maxTokens, run_baseline: runBaseline,
    eval_mode: evalMode === "none" ? null : evalMode,
  });

  const onSuccess = (o: Optimization) => {
    setCurrent(o);
    qc.invalidateQueries({ queryKey: ["history"] });
    qc.invalidateQueries({ queryKey: ["analytics"] });
  };
  const onError = (e: Error) => {
    if (e instanceof ApiError && e.code === "provider_not_configured") return; // shown inline
    toast.error(e.message);
  };
  const optimize = useMutation({ mutationFn: () => api.optimize(params()), onSuccess, onError });
  const run = useMutation({ mutationFn: () => api.optimizeAndRun(params()), onSuccess, onError });
  const busy = optimize.isPending || run.isPending;
  const notConfigured = run.error instanceof ApiError && run.error.code === "provider_not_configured";

  return (
    <div className="fade-in">
      <PageHeader
        title="Prompt Playground"
        description="Clean and compress a prompt with LLMLingua-2, measure the token reduction, then optionally run it against Gemini or Groq and compare with the baseline."
      />

      <div className="grid gap-5 xl:grid-cols-[minmax(0,1fr)_360px]">
        {/* ----- Editor ----- */}
        <Card className="flex flex-col overflow-hidden">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b px-4 py-2.5">
            <div className="flex items-center gap-2 text-sm font-medium">
              <FileText className="size-4 text-primary" /> Original prompt
            </div>
            <div className="flex items-center gap-1">
              <Button variant="ghost" size="sm" className="h-7 text-muted-foreground" onClick={() => setPrompt(EXAMPLE)}>
                <Wand2 /> Example
              </Button>
              <Button
                variant="ghost" size="sm" className="h-7 text-muted-foreground"
                onClick={async () => {
                  try {
                    setPrompt(await navigator.clipboard.readText());
                  } catch {
                    toast.error("Clipboard access was denied by the browser");
                  }
                }}
              >
                <ClipboardPaste /> Paste
              </Button>
              <Button variant="ghost" size="sm" className="h-7 text-muted-foreground" onClick={() => setPrompt("")} disabled={!prompt}>
                <Eraser /> Clear
              </Button>
            </div>
          </div>
          <Textarea
            value={prompt}
            onChange={(e) => setPrompt(e.target.value)}
            placeholder="Paste or write the prompt you want to optimize…"
            spellCheck={false}
            className="min-h-[340px] flex-1 resize-y rounded-none border-0 bg-transparent px-4 py-3.5 font-mono text-[13px] leading-relaxed focus-visible:ring-0 xl:min-h-[460px]"
          />
          <div className="flex flex-wrap items-center justify-between gap-2 border-t bg-muted/20 px-4 py-2 text-[11px] text-muted-foreground tabular">
            <span>{fmtInt(prompt.length)} characters · {fmtInt(prompt.trim() ? prompt.trim().split(/\s+/).length : 0)} words</span>
            <span className="flex items-center gap-1.5">
              {liveCount.isFetching && <Loader2 className="size-3 animate-spin" />}
              {liveCount.data && prompt.trim() ? `≈ ${fmtInt(liveCount.data.counts[0])} tokens · ${tokenMethodLabel(liveCount.data.method)}` : "—"}
            </span>
          </div>
        </Card>

        {/* ----- Configuration ----- */}
        <Card>
          <CardHeader className="pb-1">
            <CardTitle className="flex items-center gap-2"><SlidersHorizontal className="size-4 text-primary" /> Configuration</CardTitle>
          </CardHeader>
          <CardContent className="space-y-5">
            <div className="space-y-2">
              <Label>Provider</Label>
              <div className="grid grid-cols-2 gap-1 rounded-lg border bg-muted/40 p-1">
                {PROVIDERS.map((p) => {
                  const st = settings?.providers.find((s) => s.provider === p.id);
                  return (
                    <button
                      key={p.id}
                      onClick={() => { setProvider(p.id); setModel(prefs?.default_models[p.id] ?? st?.default_model ?? ""); }}
                      className={cn(
                        "flex items-center justify-center gap-2 rounded-md py-1.5 text-[13px] font-medium transition-all cursor-pointer",
                        provider === p.id ? "bg-card text-foreground shadow-sm" : "text-muted-foreground hover:text-foreground",
                      )}
                    >
                      <span className={cn("size-1.5 rounded-full", st?.configured ? "bg-success" : "bg-muted-foreground/50")} />
                      {p.label}
                    </button>
                  );
                })}
              </div>
              {providerStatus && !providerStatus.configured && (
                <p className="text-[11px] text-warning">
                  No API key — optimization works, generation needs a key. <Link to="/settings" className="underline">Configure</Link>
                </p>
              )}
            </div>

            <div className="space-y-2">
              <Label>Model</Label>
              <Select value={model} onValueChange={setModel}>
                <SelectTrigger><SelectValue /></SelectTrigger>
                <SelectContent>
                  {modelOptions.map((m) => <SelectItem key={m} value={m}>{m}</SelectItem>)}
                </SelectContent>
              </Select>
              <p className="text-[11px] text-muted-foreground">
                {liveModels.data?.source === "provider_api" ? "Live list from provider API" : "Catalog list (add a key for the live list)"}
              </p>
            </div>

            <Separator />

            <div className="space-y-3">
              <div className="flex items-center justify-between">
                <Label>Target retention</Label>
                <span className="text-xs font-medium tabular">keep ≈{Math.round(rate * 100)}% · cut ≈{Math.round((1 - rate) * 100)}%</span>
              </div>
              <Slider min={0.1} max={0.95} step={0.05} value={[rate]} onValueChange={([v]) => setRate(v)} />
              <div className="flex justify-between text-[10px] text-muted-foreground"><span>Aggressive</span><span>Conservative</span></div>
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div className="space-y-1.5">
                <Tooltip>
                  <TooltipTrigger asChild><Label className="cursor-help">Min. tokens kept</Label></TooltipTrigger>
                  <TooltipContent>Absolute floor on retained content. Raises the effective rate for short prompts.</TooltipContent>
                </Tooltip>
                <Input type="number" min={0} value={minTokens} onChange={(e) => setMinTokens(Math.max(0, Number(e.target.value)))} />
              </div>
              <div className="space-y-1.5">
                <Label>Max output tokens</Label>
                <Input type="number" min={1} max={32768} value={maxTokens} onChange={(e) => setMaxTokens(Math.max(1, Number(e.target.value)))} />
              </div>
            </div>

            <div className="space-y-3">
              <div className="flex items-center justify-between">
                <Label>Temperature</Label>
                <span className="text-xs font-medium tabular">{temperature.toFixed(2)}</span>
              </div>
              <Slider min={0} max={2} step={0.05} value={[temperature]} onValueChange={([v]) => setTemperature(v)} />
            </div>

            <details className="group rounded-lg border bg-muted/20 px-3 py-2">
              <summary className="cursor-pointer list-none text-xs font-medium text-muted-foreground group-open:mb-3">
                Advanced compression options
              </summary>
              <div className="space-y-3">
                {([
                  ["Constraint guard", "Re-insert negations, numbers, constraints and identifiers the model dropped", preserveConstraints, setPreserveConstraints],
                  ["Preserve named entities", "Keep capitalised names mid-sentence", preserveEntities, setPreserveEntities],
                  ["Remove filler phrases", "Rule-based removal of greetings / politeness filler", removeFillers, setRemoveFillers],
                ] as const).map(([label, tip, v, set]) => (
                  <div key={label} className="flex items-center justify-between gap-3">
                    <Tooltip>
                      <TooltipTrigger asChild><span className="cursor-help text-xs">{label}</span></TooltipTrigger>
                      <TooltipContent>{tip}</TooltipContent>
                    </Tooltip>
                    <Switch checked={v} onCheckedChange={set} />
                  </div>
                ))}
                <div className="space-y-1.5">
                  <Label>Always keep terms (comma-separated)</Label>
                  <Input value={terms} onChange={(e) => setTerms(e.target.value)} placeholder="e.g. GDPR, Acme Corp" className="h-8 text-xs" />
                </div>
              </div>
            </details>

            <details className="group rounded-lg border bg-muted/20 px-3 py-2" open>
              <summary className="cursor-pointer list-none text-xs font-medium text-muted-foreground group-open:mb-3">
                Run & evaluation
              </summary>
              <div className="space-y-3">
                <div className="flex items-center justify-between">
                  <Tooltip>
                    <TooltipTrigger asChild><span className="cursor-help text-xs">Generate baseline response</span></TooltipTrigger>
                    <TooltipContent>Also send the cleaned (uncompressed) prompt with identical settings, for comparison.</TooltipContent>
                  </Tooltip>
                  <Switch checked={runBaseline} onCheckedChange={setRunBaseline} />
                </div>
                <div className="space-y-1.5">
                  <Label>Quality evaluation</Label>
                  <Select value={evalMode} onValueChange={(v) => setEvalMode(v as EvalMode | "none")}>
                    <SelectTrigger className="h-8 text-xs"><SelectValue /></SelectTrigger>
                    <SelectContent>
                      <SelectItem value="full">Full — embeddings + LLM judge (+1 call)</SelectItem>
                      <SelectItem value="economy">Economy — embeddings only</SelectItem>
                      <SelectItem value="prompt_only">Prompt-only — no extra calls</SelectItem>
                      <SelectItem value="none">Skip evaluation</SelectItem>
                    </SelectContent>
                  </Select>
                </div>
              </div>
            </details>

            <div className="grid gap-2 pt-1">
              <Button size="lg" disabled={!prompt.trim() || busy} onClick={() => optimize.mutate()}>
                {optimize.isPending ? <Loader2 className="animate-spin" /> : <Sparkles />} Optimize
              </Button>
              <Button size="lg" variant="secondary" disabled={!prompt.trim() || busy} onClick={() => run.mutate()}>
                {run.isPending ? <Loader2 className="animate-spin" /> : <Play />} Optimize & run on {provider === "gemini" ? "Gemini" : "Groq"}
              </Button>
              {busy && (
                <p className="text-center text-[11px] text-muted-foreground">
                  {run.isPending ? "Compressing, generating responses and evaluating…" : "Cleaning and compressing…"} First run may take longer while the model loads.
                </p>
              )}
            </div>
          </CardContent>
        </Card>
      </div>

      {notConfigured && <div className="mt-5"><ConfigNotice provider={provider} /></div>}

      {current && <Results o={current} />}
    </div>
  );
}

function Results({ o }: { o: Optimization }) {
  const t = o.tokens;
  const chart = [
    { name: "Original", tokens: t.original_tokens, fill: "var(--chart-1)" },
    { name: "Cleaned", tokens: t.cleaned_tokens, fill: "color-mix(in oklab, var(--chart-1) 55%, var(--chart-2))" },
    { name: "Compressed", tokens: t.compressed_tokens, fill: "var(--chart-2)" },
  ];
  const fallback = o.compression.method === "rule_based_fallback";

  return (
    <section className="mt-8 space-y-5 fade-in">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <h2 className="text-base font-semibold">Result</h2>
          <Badge variant={fallback ? "warning" : "violet"}>{methodLabel[o.compression.method] ?? o.compression.method}</Badge>
          <ExactBadge exact={t.exact} method={tokenMethodLabel(t.method)} />
          {o.id && <span className="text-xs text-muted-foreground">Saved as #{o.id}</span>}
        </div>
        {o.id && (
          <div className="flex gap-2">
            <Button asChild size="sm" variant="outline"><Link to={`/comparison?id=${o.id}`}>Side-by-side comparison <ArrowRight /></Link></Button>
            <Button asChild size="sm" variant="outline"><Link to={`/quality?id=${o.id}`}><ShieldCheck /> Quality</Link></Button>
          </div>
        )}
      </div>

      {o.warnings.map((w, i) => (
        <Notice key={i} tone={w.includes("unavailable") ? "error" : "warning"}>{w}</Notice>
      ))}

      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-5">
        <StatTile icon={FileText} label="Original tokens" value={fmtInt(t.original_tokens)} />
        <StatTile icon={Cpu} label="Compressed tokens" value={fmtInt(t.compressed_tokens)} sub={`${fmtInt(t.tokens_saved)} saved`} />
        <StatTile icon={Gauge} label="Reduction" value={fmtPct(t.reduction_percentage)} accent="text-violet"
          sub={`cleaning ${fmtInt(t.cleaning_saved)} · model ${fmtInt(t.compression_saved)}`} />
        <StatTile icon={Clock} label="Processing time" value={fmtMs(o.timings.total_ms)}
          sub={`compress ${fmtMs(o.timings.compression_ms)}`} />
        <StatTile icon={Coins} label="Input cost saved / call" value={fmtUsd(o.eco.input_cost_saved_usd)} accent="text-chart-5"
          sub={o.eco.price_input_per_m != null ? `@ $${o.eco.price_input_per_m}/1M input` : "no pricing for model"} estimate />
      </div>

      <div className="grid items-start gap-5 lg:grid-cols-[minmax(0,1fr)_340px]">
        <Card>
          <Tabs defaultValue="compressed">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b px-4 py-2.5">
              <TabsList>
                <TabsTrigger value="original">Original</TabsTrigger>
                <TabsTrigger value="cleaned">Cleaned</TabsTrigger>
                <TabsTrigger value="compressed">Compressed</TabsTrigger>
              </TabsList>
            </div>
            {([
              ["original", o.original_prompt, t.original_tokens],
              ["cleaned", o.cleaned_prompt, t.cleaned_tokens],
              ["compressed", o.compressed_prompt, t.compressed_tokens],
            ] as const).map(([k, text, n]) => (
              <TabsContent key={k} value={k}>
                <div className="flex items-center justify-between px-4 pt-3 text-[11px] text-muted-foreground tabular">
                  <span>{fmtInt(n)} tokens · {fmtInt(text.length)} chars</span>
                  <CopyButton text={text} />
                </div>
                <pre className="max-h-[420px] overflow-auto px-4 pt-1 pb-4 font-mono text-[12.5px] leading-relaxed whitespace-pre-wrap break-words">{text}</pre>
              </TabsContent>
            ))}
          </Tabs>
        </Card>

        <div className="space-y-5">
          <Card>
            <CardHeader>
              <CardTitle>Token comparison</CardTitle>
              <CardDescription>{tokenMethodLabel(t.method)}</CardDescription>
            </CardHeader>
            <CardContent className="h-44 pt-2">
              <ResponsiveContainer>
                <BarChart data={chart} layout="vertical" margin={{ left: 4, right: 48 }}>
                  <XAxis type="number" hide />
                  <YAxis type="category" dataKey="name" width={78} fontSize={11} tickLine={false} axisLine={false} stroke="var(--muted-foreground)" />
                  <RTooltip {...chartTooltipStyle} formatter={(v: number) => [fmtInt(v), "tokens"]} />
                  <Bar dataKey="tokens" radius={[0, 4, 4, 0]} barSize={18}>
                    {chart.map((c) => <Cell key={c.name} fill={c.fill} />)}
                    <LabelList dataKey="tokens" position="right" fontSize={11} fill="var(--foreground)" formatter={(v: number) => fmtInt(v)} />
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </CardContent>
          </Card>
          <Card>
            <CardHeader><CardTitle>Compression details</CardTitle></CardHeader>
            <CardContent className="space-y-2 text-xs">
              <Row k="Model" v={<span className="font-mono">{o.compression.model ?? "—"}</span>} />
              <Row k="Target / effective rate" v={`${Math.round(o.compression.target_rate * 100)}% / ${Math.round(o.compression.effective_rate * 100)}%`} />
              <Row k="Words" v={`${fmtInt(o.compression.words_before)} → ${fmtInt(o.compression.words_after)}`} />
              <Row k="Segments compressed" v={`${o.compression.segments_compressed} / ${o.compression.segments_total}`} />
              <Row k="Protected spans (code, URLs)" v={o.compression.protected_spans} />
              <Row k="Cleaning operations" v={Object.values(o.cleaning.operations ?? {}).reduce((a, b) => a + b, 0)} />
              {o.compression.guard_rescued_count > 0 && (
                <div className="pt-1">
                  <div className="mb-1.5 text-muted-foreground">Restored by constraint guard</div>
                  <div className="flex flex-wrap gap-1">
                    {o.compression.guard_rescued_words.slice(0, 24).map((w, i) => <Badge key={i} variant="secondary" className="font-mono">{w}</Badge>)}
                  </div>
                </div>
              )}
            </CardContent>
          </Card>
        </div>
      </div>

      {o.inference && <InferenceSummary o={o} />}
    </section>
  );
}

function InferenceSummary({ o }: { o: Optimization }) {
  const inf = o.inference!;
  const q = o.quality;
  return (
    <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_340px]">
      <Card>
        <CardHeader>
          <CardTitle>Responses · {inf.model}</CardTitle>
          <CardDescription>Temperature {inf.temperature} · max {inf.max_output_tokens} output tokens · identical settings for both</CardDescription>
        </CardHeader>
        <CardContent className="grid gap-4 md:grid-cols-2">
          {(["baseline", "optimized"] as const).map((side) => {
            const r = inf[side];
            return (
              <div key={side} className="min-w-0 rounded-lg border bg-muted/20">
                <div className="flex items-center justify-between border-b px-3 py-2 text-xs">
                  <span className="font-medium">{side === "baseline" ? "Baseline (cleaned prompt)" : "Optimized (compressed prompt)"}</span>
                  {r && <span className="text-muted-foreground tabular">{fmtInt(r.input_tokens)} in · {fmtInt(r.output_tokens)} out · {fmtMs(r.latency_ms)}</span>}
                </div>
                {r ? (
                  <pre className="max-h-64 overflow-auto px-3 py-2.5 text-[12.5px] leading-relaxed whitespace-pre-wrap break-words">{r.text}</pre>
                ) : (
                  <div className="px-3 py-4 text-xs text-destructive">{inf.errors[side] ?? "Not generated"}</div>
                )}
              </div>
            );
          })}
        </CardContent>
      </Card>
      <Card>
        <CardHeader>
          <CardTitle>Quality</CardTitle>
          <CardDescription>{q ? `${q.mode} mode` : "Not evaluated"}</CardDescription>
        </CardHeader>
        <CardContent>
          {q ? (
            <div className="space-y-3">
              <div className="flex items-baseline gap-2">
                <span className={cn("text-3xl font-semibold tabular", scoreColor(q.overall_score))}>{fmtScore(q.overall_score)}</span>
                <span className="text-xs text-muted-foreground">/ 100 · {verdictLabel[q.verdict]}</span>
              </div>
              <Row k="Semantic similarity" v={fmtScore(q.semantic_similarity)} />
              <Row k="Instruction preservation" v={fmtScore(q.instruction_preservation)} />
              <Row k="Relevance" v={fmtScore(q.relevance)} />
              <Row k="Factual consistency" v={fmtScore(q.factual_consistency)} />
              <Row k="Completeness" v={fmtScore(q.completeness)} />
              <Button asChild size="sm" variant="outline" className="mt-2 w-full"><Link to={`/quality?id=${o.id}`}>Details <ArrowRight /></Link></Button>
            </div>
          ) : (
            <p className="text-xs text-muted-foreground">Run an evaluation from the Quality page.</p>
          )}
        </CardContent>
      </Card>
    </div>
  );
}

function StatTile({ icon: Icon, label, value, sub, accent = "text-primary", estimate }: {
  icon: typeof FileText; label: string; value: string; sub?: string; accent?: string; estimate?: boolean;
}) {
  return (
    <Card className="p-3.5">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-1.5 text-[11px] font-medium text-muted-foreground"><Icon className={cn("size-3.5", accent)} />{label}</div>
        {estimate && <EstimateBadge tip="List-price estimate for one call with this prompt." />}
      </div>
      <div className="mt-2 text-xl font-semibold tabular">{value}</div>
      {sub && <div className="mt-0.5 truncate text-[11px] text-muted-foreground tabular">{sub}</div>}
    </Card>
  );
}

function Row({ k, v }: { k: string; v: React.ReactNode }) {
  return (
    <div className="flex items-center justify-between gap-3 text-xs">
      <span className="text-muted-foreground">{k}</span>
      <span className="text-right tabular">{v}</span>
    </div>
  );
}
