import { useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { AlertTriangle, Check, Copy, Info, KeyRound, type LucideIcon } from "lucide-react";
import { useQuery } from "@tanstack/react-query";
import { cn } from "@/lib/utils";
import { api } from "@/lib/api";
import { fmtDate, fmtPct } from "@/lib/format";
import type { DiffSegment } from "@/lib/types";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";

export function PageHeader({ title, description, actions }: { title: string; description?: ReactNode; actions?: ReactNode }) {
  return (
    <div className="mb-6 flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
      <div>
        <h1 className="text-xl font-semibold tracking-tight sm:text-2xl">{title}</h1>
        {description && <p className="mt-1 max-w-2xl text-sm text-muted-foreground">{description}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

export function EstimateBadge({ tip }: { tip?: string }) {
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <span><Badge variant="warning" className="cursor-help">Estimate</Badge></span>
      </TooltipTrigger>
      <TooltipContent>
        {tip ?? "Derived from token counts with configurable coefficients (Settings → Environmental model). Not a measured value."}
      </TooltipContent>
    </Tooltip>
  );
}

export function ExactBadge({ exact, method }: { exact: boolean; method?: string }) {
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <span>
          <Badge variant={exact ? "success" : "secondary"} className="cursor-help">{exact ? "Exact" : "Estimated"}</Badge>
        </span>
      </TooltipTrigger>
      <TooltipContent>{method ?? (exact ? "Counted by the provider" : "Local tokenizer estimate")}</TooltipContent>
    </Tooltip>
  );
}

export function StatCard({
  label, value, sub, icon: Icon, accent = "text-primary", badge, className,
}: {
  label: string; value: ReactNode; sub?: ReactNode; icon?: LucideIcon; accent?: string; badge?: ReactNode; className?: string;
}) {
  return (
    <Card className={cn("p-4", className)}>
      <div className="flex items-start justify-between gap-2">
        <div className="flex items-center gap-2 text-xs font-medium text-muted-foreground">
          {Icon && <Icon className={cn("size-3.5", accent)} />}
          {label}
        </div>
        {badge}
      </div>
      <div className="mt-3 text-2xl font-semibold tracking-tight tabular">{value}</div>
      {sub && <div className="mt-1 text-xs text-muted-foreground tabular">{sub}</div>}
    </Card>
  );
}

export function CopyButton({ text, label = "Copy" }: { text: string; label?: string }) {
  const [done, setDone] = useState(false);
  return (
    <Button
      variant="ghost"
      size="sm"
      className="h-7 px-2 text-muted-foreground"
      onClick={async () => {
        await navigator.clipboard.writeText(text);
        setDone(true);
        setTimeout(() => setDone(false), 1500);
      }}
    >
      {done ? <Check className="text-success" /> : <Copy />}
      {done ? "Copied" : label}
    </Button>
  );
}

export function Notice({ tone = "info", title, children, action }: {
  tone?: "info" | "warning" | "error"; title?: string; children: ReactNode; action?: ReactNode;
}) {
  const styles = {
    info: "border-primary/25 bg-primary/5 text-primary",
    warning: "border-warning/25 bg-warning/5 text-warning",
    error: "border-destructive/30 bg-destructive/5 text-destructive",
  }[tone];
  const Icon = tone === "info" ? Info : AlertTriangle;
  return (
    <div className={cn("flex gap-3 rounded-lg border px-3.5 py-3 text-sm", styles)}>
      <Icon className="mt-0.5 size-4 shrink-0" />
      <div className="min-w-0 flex-1 text-foreground/85">
        {title && <div className="mb-0.5 font-medium text-foreground">{title}</div>}
        <div className="text-[13px] text-muted-foreground [&_code]:font-mono [&_code]:text-foreground/80">{children}</div>
      </div>
      {action}
    </div>
  );
}

export function ConfigNotice({ provider }: { provider?: string }) {
  return (
    <Notice
      tone="warning"
      title={`${provider ? provider[0].toUpperCase() + provider.slice(1) : "Provider"} is not configured`}
      action={<Button asChild size="sm" variant="secondary"><Link to="/settings"><KeyRound />Add API key</Link></Button>}
    >
      No response was generated. Add an API key in Settings (stored encrypted) or set it on the server, then run again.
    </Notice>
  );
}

export function EmptyState({ icon: Icon, title, children, action }: { icon: LucideIcon; title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center rounded-xl border border-dashed px-6 py-14 text-center">
      <div className="mb-3 flex size-10 items-center justify-center rounded-full bg-muted">
        <Icon className="size-5 text-muted-foreground" />
      </div>
      <div className="text-sm font-medium">{title}</div>
      {children && <div className="mt-1 max-w-md text-[13px] text-muted-foreground">{children}</div>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

export function scoreColor(v: number | null | undefined) {
  if (v == null) return "text-muted-foreground";
  if (v >= 0.85) return "text-success";
  if (v >= 0.7) return "text-warning";
  return "text-destructive";
}
export function scoreBg(v: number | null | undefined) {
  if (v == null) return "bg-muted-foreground/40";
  if (v >= 0.85) return "bg-success";
  if (v >= 0.7) return "bg-warning";
  return "bg-destructive";
}

export function ScoreRing({ value, size = 112, label }: { value: number | null; size?: number; label?: string }) {
  const r = (size - 10) / 2;
  const c = 2 * Math.PI * r;
  const pct = value == null ? 0 : value;
  const color = value == null ? "var(--muted-foreground)" : value >= 0.85 ? "var(--success)" : value >= 0.7 ? "var(--warning)" : "var(--destructive)";
  return (
    <div className="relative" style={{ width: size, height: size }}>
      <svg width={size} height={size} className="-rotate-90">
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke="var(--muted)" strokeWidth={8} />
        <circle
          cx={size / 2} cy={size / 2} r={r} fill="none" stroke={color} strokeWidth={8} strokeLinecap="round"
          strokeDasharray={c} strokeDashoffset={c * (1 - pct)} style={{ transition: "stroke-dashoffset .8s ease" }}
        />
      </svg>
      <div className="absolute inset-0 flex flex-col items-center justify-center">
        <span className="text-2xl font-semibold tabular">{value == null ? "—" : Math.round(value * 100)}</span>
        {label && <span className="text-[10px] tracking-wide text-muted-foreground uppercase">{label}</span>}
      </div>
    </div>
  );
}

export function DiffView({ segments, mode = "both" }: { segments: DiffSegment[]; mode?: "both" | "before" | "after" }) {
  return (
    <div className="font-mono text-[12.5px] leading-relaxed whitespace-pre-wrap break-words">
      {segments.map((s, i) => {
        if (s.op === "equal") return <span key={i}>{s.text}</span>;
        if (s.op === "removed") {
          // Keep line structure on the "after" side when a removed run spans a line break.
          if (mode === "after") return s.text.includes("\n") ? <span key={i}>{"\n".repeat(Math.min(2, s.text.split("\n").length - 1))}</span> : null;
          return <span key={i} className="diff-removed">{s.text}</span>;
        }
        if (s.op === "added") return mode === "before" ? null : <span key={i} className="diff-added">{s.text}</span>;
        return <span key={i} className="text-muted-foreground"> …(diff truncated)</span>;
      })}
    </div>
  );
}

/** Pick a saved optimization (latest first). */
export function ResultPicker({ value, onChange }: { value: number | null; onChange: (id: number) => void }) {
  const { data } = useQuery({ queryKey: ["history", "picker"], queryFn: () => api.history({ page_size: 50 }) });
  return (
    <Select value={value ? String(value) : undefined} onValueChange={(v) => onChange(Number(v))}>
      <SelectTrigger className="w-full sm:w-80">
        <SelectValue placeholder="Select a saved optimization" />
      </SelectTrigger>
      <SelectContent>
        {data?.items.map((it) => (
          <SelectItem key={it.id} value={String(it.id)}>
            <span className="text-muted-foreground">#{it.id}</span> · {fmtDate(it.created_at)} · {fmtPct(it.compression_percentage, 0)} ·{" "}
            {it.preview.slice(0, 32)}…
          </SelectItem>
        ))}
        {data && data.items.length === 0 && <div className="px-2 py-3 text-xs text-muted-foreground">No saved optimizations yet</div>}
      </SelectContent>
    </Select>
  );
}

export const chartTooltipStyle = {
  contentStyle: {
    background: "var(--popover)", border: "1px solid var(--border)", borderRadius: 8, fontSize: 12,
    boxShadow: "0 12px 32px -12px rgb(0 0 0 / .6)",
  },
  labelStyle: { color: "var(--muted-foreground)", marginBottom: 4 },
  itemStyle: { color: "var(--foreground)", padding: 0 },
  cursor: { fill: "rgb(148 163 184 / 0.06)" },
};

export const axisProps = {
  stroke: "var(--muted-foreground)", fontSize: 11, tickLine: false, axisLine: false,
} as const;
