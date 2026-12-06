import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Area, AreaChart, Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip as RTooltip, XAxis, YAxis } from "recharts";
import { Activity, CloudFog, Coins, Droplets, Leaf, Shuffle, Zap } from "lucide-react";
import { fmtBucket, fmtCarbon, fmtCompact, fmtEnergy, fmtInt, fmtUsd, fmtWater } from "@/lib/format";
import type { SeriesPoint } from "@/lib/types";
import { api } from "@/lib/api";
import { useAnalytics, useSettings } from "@/hooks/queries";
import { axisProps, chartTooltipStyle, EmptyState, EstimateBadge, Notice, PageHeader, StatCard } from "@/components/common";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { Switch } from "@/components/ui/switch";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";

type Metric = keyof Pick<SeriesPoint, "energy_wh" | "water_ml" | "cost_usd" | "tokens_saved" | "carbon_g">;

export default function EcoAnalytics() {
  const [period, setPeriod] = useState("month");
  const [provider, setProvider] = useState<string>("all");
  const [cumulative, setCumulative] = useState(false);
  const [sampleVersion, setSampleVersion] = useState(0);
  const { data, isLoading, error } = useAnalytics(period, provider === "all" ? undefined : provider);
  const { data: settings } = useSettings();
  const sample = useQuery({
    queryKey: ["measurements", "sample", sampleVersion],
    queryFn: () => api.measurementSample(),
    refetchOnWindowFocus: false,
  });
  const eco = settings?.preferences.eco;

  const series = useMemo(() => {
    if (!data) return [];
    if (!cumulative) return data.timeseries;
    const acc = { energy_wh: 0, water_ml: 0, cost_usd: 0, tokens_saved: 0, carbon_g: 0 };
    return data.timeseries.map((p) => {
      (Object.keys(acc) as Metric[]).forEach((k) => (acc[k] += p[k]));
      return { ...p, ...acc };
    });
  }, [data, cumulative]);

  const t = data?.totals;
  return (
    <div className="fade-in">
      <PageHeader
        title="Eco Analytics"
        description="Estimated energy, water, carbon and cost avoided by sending fewer tokens. Token counts can be measured; environmental figures are always modelled estimates."
        actions={
          <>
            <Select value={provider} onValueChange={setProvider}>
              <SelectTrigger className="h-8 w-36 text-xs"><SelectValue /></SelectTrigger>
              <SelectContent>
                <SelectItem value="all">All providers</SelectItem>
                <SelectItem value="gemini">Gemini</SelectItem>
                <SelectItem value="groq">Groq</SelectItem>
              </SelectContent>
            </Select>
            <Tabs value={period} onValueChange={setPeriod}>
              <TabsList>
                <TabsTrigger value="day">Daily</TabsTrigger>
                <TabsTrigger value="week">Weekly</TabsTrigger>
                <TabsTrigger value="month">Monthly</TabsTrigger>
                <TabsTrigger value="year">Yearly</TabsTrigger>
              </TabsList>
            </Tabs>
          </>
        }
      />
      {error && <Notice tone="error">{(error as Error).message}</Notice>}

      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-5">
        {!t ? Array.from({ length: 5 }, (_, i) => <Skeleton key={i} className="h-[104px]" />) : (
          <>
            <StatCard label="Energy saved" icon={Zap} accent="text-chart-3" value={fmtEnergy(t.energy_wh)} badge={<EstimateBadge />}
              sub={`${fmtEnergy(t.energy_wh_low)} – ${fmtEnergy(t.energy_wh_high)}`} />
            <StatCard label="Water saved" icon={Droplets} accent="text-chart-4" value={fmtWater(t.water_ml)} badge={<EstimateBadge />}
              sub={eco?.include_offsite_water ? "on-site + off-site" : "on-site cooling only"} />
            <StatCard label="Carbon avoided" icon={CloudFog} accent="text-chart-6" value={fmtCarbon(t.carbon_g)} badge={<EstimateBadge />}
              sub={eco ? `@ ${eco.carbon_g_per_kwh} g/kWh` : undefined} />
            <StatCard label="Cost saved" icon={Coins} accent="text-chart-5" value={fmtUsd(t.cost_usd)}
              badge={<EstimateBadge tip="Token savings × list prices. Exact when provider-reported usage is available." />} />
            <StatCard label="Tokens saved" icon={Activity} value={fmtCompact(t.tokens_saved)}
              badge={<Badge variant={t.provider_usage_eco ? "success" : "secondary"}>{t.provider_usage_eco}/{t.prompts_optimized} measured</Badge>} />
          </>
        )}
      </div>

      <Card className="mt-6">
        <CardHeader>
          <div className="flex items-start justify-between gap-3">
            <div className="space-y-1">
              <CardTitle>Random measurements from the local dataset</CardTitle>
              <CardDescription>
                Samples come only from measurements_clean_nodate.csv and are separate from your saved prompt runs.
              </CardDescription>
            </div>
            <Button size="sm" variant="outline" onClick={() => setSampleVersion((version) => version + 1)}
              disabled={sample.isFetching}>
              <Shuffle />{sample.isFetching ? "Selecting…" : "New sample"}
            </Button>
          </div>
        </CardHeader>
        <CardContent>
          {sample.error && <Notice tone="error">{(sample.error as Error).message}</Notice>}
          {sample.isLoading ? <Skeleton className="h-40" /> : sample.data && (
            <>
              <p className="mb-3 text-xs text-muted-foreground">
                {sample.data.records.length} random rows from {fmtInt(sample.data.total_records)} records in {sample.data.source}.
                Outliers are marked; these are reference measurements, not estimates for your prompts.
              </p>
              <div className="overflow-x-auto">
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>Company / model</TableHead><TableHead>Hardware</TableHead><TableHead>Length</TableHead>
                      <TableHead>Output tokens</TableHead><TableHead>Energy</TableHead><TableHead>Carbon</TableHead>
                      <TableHead>Water (site / source)</TableHead><TableHead>Flag</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {sample.data.records.map((record, index) => (
                      <TableRow key={`${record.api_id}-${record.length_class}-${index}`}>
                        <TableCell>
                          <div>{record.company}</div>
                          <div className="font-mono text-[11px] text-muted-foreground">{record.model}</div>
                        </TableCell>
                        <TableCell className="text-xs">{record.hardware}</TableCell>
                        <TableCell>{record.length_class}</TableCell>
                        <TableCell>{fmtInt(record.output_tokens)}</TableCell>
                        <TableCell>{fmtEnergy(record.energy_wh)}</TableCell>
                        <TableCell>{fmtCarbon(record.carbon_g)}</TableCell>
                        <TableCell className="whitespace-nowrap">
                          {fmtWater(record.water_site_ml)} / {fmtWater(record.water_source_ml)}
                        </TableCell>
                        <TableCell>
                          <Badge variant={record.is_outlier ? "warning" : "secondary"}>
                            {record.is_outlier ? "Outlier" : "Normal"}
                          </Badge>
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </div>
            </>
          )}
        </CardContent>
      </Card>

      {t && t.prompts_optimized === 0 ? (
        <div className="mt-6"><EmptyState icon={Leaf} title="No optimizations in this period">Change the period or optimize prompts in the Playground.</EmptyState></div>
      ) : (
        <>
          <div className="mt-6 flex items-center justify-between">
            <h2 className="text-base font-semibold">Historical evolution</h2>
            <label className="flex items-center gap-2 text-xs text-muted-foreground"><Switch checked={cumulative} onCheckedChange={setCumulative} /> Cumulative</label>
          </div>
          <div className="mt-3 grid gap-5 md:grid-cols-2">
            <SeriesCard title="Energy" desc="Estimated Wh avoided (axis in Wh)" metric="energy_wh" color="var(--chart-3)" data={series} unit={data?.bucket_unit} fmt={fmtEnergy} loading={isLoading} bar={!cumulative} />
            <SeriesCard title="Water" desc="Estimated mL avoided (axis in mL)" metric="water_ml" color="var(--chart-4)" data={series} unit={data?.bucket_unit} fmt={fmtWater} loading={isLoading} bar={!cumulative} />
            <SeriesCard title="Cost" desc="USD saved at list prices (axis in $)" metric="cost_usd" color="var(--chart-5)" data={series} unit={data?.bucket_unit} fmt={fmtUsd} loading={isLoading} bar={!cumulative} />
            <SeriesCard title="Tokens" desc="Input tokens saved" metric="tokens_saved" color="var(--chart-1)" data={series} unit={data?.bucket_unit} fmt={fmtInt} loading={isLoading} bar={!cumulative} />
          </div>
        </>
      )}

      <div className="mt-6 grid gap-5 lg:grid-cols-2">
        <Card>
          <CardHeader><CardTitle>Measured vs estimated</CardTitle><CardDescription>What each number is based on</CardDescription></CardHeader>
          <CardContent className="px-2">
            <Table>
              <TableHeader><TableRow><TableHead>Quantity</TableHead><TableHead>Basis</TableHead><TableHead>Status</TableHead></TableRow></TableHeader>
              <TableBody>
                <TableRow><TableCell>Prompt tokens (pre-inference)</TableCell><TableCell className="text-xs whitespace-normal text-muted-foreground">Gemini countTokens or tiktoken</TableCell>
                  <TableCell><Badge variant={t?.exact_token_counts ? "success" : "secondary"}>{t ? `${t.exact_token_counts}/${t.prompts_optimized} exact` : "—"}</Badge></TableCell></TableRow>
                <TableRow><TableCell>Tokens used in inference</TableCell><TableCell className="text-xs whitespace-normal text-muted-foreground">Provider usage metadata</TableCell>
                  <TableCell><Badge variant="success">Measured</Badge></TableCell></TableRow>
                <TableRow><TableCell>API cost</TableCell><TableCell className="text-xs whitespace-normal text-muted-foreground">Tokens × list price ({settings?.pricing_as_of ?? "…"})</TableCell>
                  <TableCell><Badge variant="warning">Computed</Badge></TableCell></TableRow>
                <TableRow><TableCell>Energy, water, carbon</TableCell><TableCell className="text-xs whitespace-normal text-muted-foreground">Linear per-token coefficients</TableCell>
                  <TableCell><Badge variant="warning">Estimate</Badge></TableCell></TableRow>
              </TableBody>
            </Table>
          </CardContent>
        </Card>
        <Card>
          <CardHeader><CardTitle>Estimation model in use</CardTitle><CardDescription>linear-token-coefficients-v1 · edit in Settings</CardDescription></CardHeader>
          <CardContent className="space-y-1.5 text-xs">
            {eco ? (
              <>
                <Coef k="Energy per 1k input tokens" v={`${eco.energy_wh_per_1k_input_tokens} Wh`} />
                <Coef k="Energy per 1k output tokens" v={`${eco.energy_wh_per_1k_output_tokens} Wh`} />
                <Coef k="Data-center PUE" v={eco.pue} />
                <Coef k="On-site water (WUE)" v={`${eco.water_onsite_l_per_kwh} L/kWh`} />
                <Coef k="Off-site water (electricity)" v={eco.include_offsite_water ? `${eco.water_offsite_l_per_kwh} L/kWh` : "excluded"} />
                <Coef k="Grid carbon intensity" v={`${eco.carbon_g_per_kwh} g CO₂e/kWh`} />
                <Coef k="Uncertainty band" v={`×${eco.uncertainty_low} – ×${eco.uncertainty_high}`} />
                <p className="pt-2 text-[11px] leading-relaxed text-muted-foreground">
                  Energy = tokens × coefficient × model size factor × PUE. Published per-query estimates vary by more than an order of magnitude
                  depending on model, hardware, batching and data center, hence the wide band. Treat these as relative indicators.
                </p>
              </>
            ) : <Skeleton className="h-40" />}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}

function axisTick(v: number) {
  if (v === 0) return "0";
  const a = Math.abs(v);
  if (a < 0.01) return v.toExponential(0);
  if (a < 1) return String(Number(v.toPrecision(2)));
  return fmtCompact(v);
}

function Coef({ k, v }: { k: string; v: React.ReactNode }) {
  return <div className="flex justify-between gap-3"><span className="text-muted-foreground">{k}</span><span className="font-mono tabular">{v}</span></div>;
}

function SeriesCard({ title, desc, metric, color, data, unit, fmt, loading, bar }: {
  title: string; desc: string; metric: Metric; color: string; data: SeriesPoint[]; unit?: "hour" | "day" | "month";
  fmt: (n: number) => string; loading: boolean; bar?: boolean;
}) {
  const id = `g-${metric}`;
  return (
    <Card>
      <CardHeader><CardTitle>{title}</CardTitle><CardDescription>{desc}</CardDescription></CardHeader>
      <CardContent className="h-56">
        {loading || !unit ? <Skeleton className="h-full" /> : (
          <ResponsiveContainer>
            {bar ? (
              <BarChart data={data} margin={{ left: 0, right: 4, top: 8 }}>
                <CartesianGrid vertical={false} stroke="var(--border)" />
                <XAxis dataKey="bucket" {...axisProps} tickFormatter={(b) => fmtBucket(b, unit)} minTickGap={16} />
                <YAxis {...axisProps} width={48} tickFormatter={axisTick} />
                <RTooltip {...chartTooltipStyle} labelFormatter={(b) => fmtBucket(String(b), unit)} formatter={(v: number) => [fmt(v), title]} />
                <Bar dataKey={metric} fill={color} radius={[3, 3, 0, 0]} maxBarSize={22} />
              </BarChart>
            ) : (
              <AreaChart data={data} margin={{ left: 0, right: 4, top: 8 }}>
                <defs>
                  <linearGradient id={id} x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stopColor={color} stopOpacity={0.3} />
                    <stop offset="100%" stopColor={color} stopOpacity={0} />
                  </linearGradient>
                </defs>
                <CartesianGrid vertical={false} stroke="var(--border)" />
                <XAxis dataKey="bucket" {...axisProps} tickFormatter={(b) => fmtBucket(b, unit)} minTickGap={16} />
                <YAxis {...axisProps} width={48} tickFormatter={axisTick} />
                <RTooltip {...chartTooltipStyle} labelFormatter={(b) => fmtBucket(String(b), unit)} formatter={(v: number) => [fmt(v), title]} />
                <Area type="monotone" dataKey={metric} stroke={color} strokeWidth={2} fill={`url(#${id})`} />
              </AreaChart>
            )}
          </ResponsiveContainer>
        )}
      </CardContent>
    </Card>
  );
}
