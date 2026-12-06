import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip as RTooltip, XAxis, YAxis } from "recharts";
import { Activity, ArrowRight, Coins, Droplets, Gauge, Hash, Sparkles, Zap } from "lucide-react";
import { fmtBucket, fmtCompact, fmtDate, fmtEnergy, fmtInt, fmtPct, fmtScore, fmtUsd, fmtWater } from "@/lib/format";
import { useAnalytics } from "@/hooks/queries";
import { axisProps, chartTooltipStyle, EmptyState, EstimateBadge, Notice, PageHeader, scoreColor, StatCard } from "@/components/common";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { cn } from "@/lib/utils";

export default function Dashboard() {
  const [period, setPeriod] = useState<"week" | "month">("week");
  const { data, isLoading, error } = useAnalytics(period);
  const all = useAnalytics("all");
  const navigate = useNavigate();
  const t = all.data?.totals;

  return (
    <div className="fade-in">
      <PageHeader
        title="Dashboard"
        description="Lifetime totals and recent activity, computed from your saved optimizations."
        actions={<Button asChild><Link to="/playground"><Sparkles /> New optimization</Link></Button>}
      />
      {error && <Notice tone="error">{(error as Error).message}</Notice>}

      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
        {!t ? Array.from({ length: 6 }, (_, i) => <Skeleton key={i} className="h-[104px]" />) : (
          <>
            <StatCard label="Prompts optimized" icon={Hash} value={fmtInt(t.prompts_optimized)} sub={`${t.with_inference} run on an LLM`} />
            <StatCard label="Tokens saved" icon={Activity} value={fmtCompact(t.tokens_saved)} sub={`of ${fmtCompact(t.original_tokens)} input tokens`} />
            <StatCard label="Avg. compression" icon={Gauge} accent="text-violet" value={fmtPct(t.avg_reduction_percentage)} sub={`weighted ${fmtPct(t.weighted_reduction_percentage)}`} />
            <StatCard label="Energy saved" icon={Zap} accent="text-chart-3" value={fmtEnergy(t.energy_wh)} badge={<EstimateBadge />}
              sub={`range ${fmtEnergy(t.energy_wh_low)} – ${fmtEnergy(t.energy_wh_high)}`} />
            <StatCard label="Water saved" icon={Droplets} accent="text-chart-4" value={fmtWater(t.water_ml)} badge={<EstimateBadge />} />
            <StatCard label="API cost saved" icon={Coins} accent="text-chart-5" value={fmtUsd(t.cost_usd)} badge={<EstimateBadge tip="Tokens saved × provider list prices (input and output priced separately)." />} />
          </>
        )}
      </div>

      {all.data && all.data.totals.prompts_optimized === 0 ? (
        <div className="mt-6">
          <EmptyState icon={Sparkles} title="No data yet" action={<Button asChild><Link to="/playground">Optimize your first prompt</Link></Button>}>
            Statistics appear here once you optimize prompts. Nothing is pre-filled or simulated.
          </EmptyState>
        </div>
      ) : (
        <>
          <div className="mt-6 flex items-center justify-between">
            <h2 className="text-base font-semibold">Analytics</h2>
            <Tabs value={period} onValueChange={(v) => setPeriod(v as "week" | "month")}>
              <TabsList>
                <TabsTrigger value="week">Weekly</TabsTrigger>
                <TabsTrigger value="month">Monthly</TabsTrigger>
              </TabsList>
            </Tabs>
          </div>

          <div className="mt-3 grid gap-5 lg:grid-cols-3">
            <Card className="lg:col-span-2">
              <CardHeader>
                <CardTitle>Tokens saved</CardTitle>
                <CardDescription>Per day, last {period === "week" ? "7" : "30"} days</CardDescription>
              </CardHeader>
              <CardContent className="h-64">
                {isLoading || !data ? <Skeleton className="h-full" /> : (
                  <ResponsiveContainer>
                    <BarChart data={data.timeseries} margin={{ left: -8, right: 8, top: 8 }}>
                      <CartesianGrid vertical={false} stroke="var(--border)" />
                      <XAxis dataKey="bucket" {...axisProps} tickFormatter={(b) => fmtBucket(b, data.bucket_unit)} minTickGap={24} />
                      <YAxis {...axisProps} tickFormatter={fmtCompact} width={44} />
                      <RTooltip {...chartTooltipStyle} labelFormatter={(b) => fmtBucket(String(b), data.bucket_unit)}
                        formatter={(v: number) => [fmtInt(v), "Tokens saved"]} />
                      <Bar dataKey="tokens_saved" fill="var(--chart-1)" radius={[4, 4, 0, 0]} maxBarSize={32} />
                    </BarChart>
                  </ResponsiveContainer>
                )}
              </CardContent>
            </Card>
            <Card>
              <CardHeader>
                <CardTitle>Optimizations</CardTitle>
                <CardDescription>Prompts per day and average reduction</CardDescription>
              </CardHeader>
              <CardContent className="h-64">
                {!data ? <Skeleton className="h-full" /> : (
                  <ResponsiveContainer>
                    <BarChart data={data.timeseries} margin={{ left: -20, right: 4, top: 8 }}>
                      <CartesianGrid vertical={false} stroke="var(--border)" />
                      <XAxis dataKey="bucket" {...axisProps} tickFormatter={(b) => fmtBucket(b, data.bucket_unit)} minTickGap={16} />
                      <YAxis {...axisProps} allowDecimals={false} />
                      <RTooltip {...chartTooltipStyle} labelFormatter={(b) => fmtBucket(String(b), data.bucket_unit)}
                        formatter={(v: number, name) => (name === "prompts" ? [v, "Prompts"] : [fmtPct(v), "Avg. reduction"])} />
                      <Bar dataKey="prompts" fill="var(--chart-2)" radius={[4, 4, 0, 0]} maxBarSize={28} />
                    </BarChart>
                  </ResponsiveContainer>
                )}
              </CardContent>
            </Card>
          </div>

          <div className="mt-5 grid gap-5 lg:grid-cols-3">
            <Card className="lg:col-span-2">
              <CardHeader className="flex-row items-center justify-between">
                <div>
                  <CardTitle>Recent activity</CardTitle>
                  <CardDescription>Latest optimizations</CardDescription>
                </div>
                <Button asChild variant="ghost" size="sm"><Link to="/history">View all <ArrowRight /></Link></Button>
              </CardHeader>
              <CardContent className="px-2">
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>Prompt</TableHead>
                      <TableHead>Model</TableHead>
                      <TableHead className="text-right">Saved</TableHead>
                      <TableHead className="text-right">Reduction</TableHead>
                      <TableHead className="text-right">Quality</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {all.data?.recent.map((r) => (
                      <TableRow key={r.id} className="cursor-pointer" onClick={() => navigate(`/comparison?id=${r.id}`)}>
                        <TableCell className="max-w-[280px]">
                          <div className="truncate">{r.preview}</div>
                          <div className="text-[11px] text-muted-foreground">{fmtDate(r.created_at)}</div>
                        </TableCell>
                        <TableCell><Badge variant="secondary" className="font-mono">{r.model}</Badge></TableCell>
                        <TableCell className="text-right tabular">{fmtInt(r.tokens_saved)}</TableCell>
                        <TableCell className="text-right tabular">{fmtPct(r.compression_percentage)}</TableCell>
                        <TableCell className={cn("text-right tabular", scoreColor(r.overall_score))}>{fmtScore(r.overall_score)}</TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </CardContent>
            </Card>
            <Card>
              <CardHeader><CardTitle>By provider</CardTitle><CardDescription>Lifetime</CardDescription></CardHeader>
              <CardContent className="space-y-4">
                {all.data?.by_provider.map((p) => {
                  const share = t && t.tokens_saved ? (p.tokens_saved / t.tokens_saved) * 100 : 0;
                  return (
                    <div key={p.provider}>
                      <div className="mb-1.5 flex items-center justify-between text-xs">
                        <span className="font-medium capitalize">{p.provider}</span>
                        <span className="text-muted-foreground tabular">{p.prompts} prompts · {fmtCompact(p.tokens_saved)} tokens</span>
                      </div>
                      <div className="h-1.5 overflow-hidden rounded-full bg-muted">
                        <div className={cn("h-full rounded-full", p.provider === "gemini" ? "bg-chart-1" : "bg-chart-2")} style={{ width: `${share}%` }} />
                      </div>
                    </div>
                  );
                })}
                {all.data?.by_model.length ? (
                  <div className="pt-2">
                    <div className="mb-2 text-[11px] font-medium text-muted-foreground uppercase tracking-wide">Top models</div>
                    {all.data.by_model.sort((a, b) => b.tokens_saved - a.tokens_saved).slice(0, 5).map((m) => (
                      <div key={m.model} className="flex justify-between py-1 text-xs">
                        <span className="truncate font-mono text-foreground/80">{m.model}</span>
                        <span className="text-muted-foreground tabular">{fmtPct(m.avg_reduction)} avg</span>
                      </div>
                    ))}
                  </div>
                ) : null}
              </CardContent>
            </Card>
          </div>
        </>
      )}
    </div>
  );
}
