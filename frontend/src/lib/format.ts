const nf = new Intl.NumberFormat("en-US");

export const fmtInt = (n: number | null | undefined) => (n == null ? "—" : nf.format(Math.round(n)));

export function fmtCompact(n: number | null | undefined) {
  if (n == null) return "—";
  return new Intl.NumberFormat("en-US", { notation: "compact", maximumFractionDigits: 1 }).format(n);
}

export const fmtPct = (n: number | null | undefined, digits = 1) => (n == null ? "—" : `${n.toFixed(digits)}%`);

/** 0..1 score as percentage */
export const fmtScore = (n: number | null | undefined) => (n == null ? "—" : `${Math.round(n * 100)}`);

export function fmtUsd(n: number | null | undefined) {
  if (n == null) return "—";
  const abs = Math.abs(n);
  if (abs === 0) return "$0.00";
  if (abs < 0.01) return `${n < 0 ? "-" : ""}$${abs.toPrecision(2)}`;
  return new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 4 }).format(n);
}

/** Energy in Wh, auto-scaled to mWh / Wh / kWh. */
export function fmtEnergy(wh: number | null | undefined) {
  if (wh == null) return "—";
  const a = Math.abs(wh);
  if (a === 0) return "0 Wh";
  if (a < 1) return `${(wh * 1000).toPrecision(3)} mWh`;
  if (a < 1000) return `${wh.toPrecision(3)} Wh`;
  return `${(wh / 1000).toPrecision(3)} kWh`;
}

/** Water in mL, auto-scaled to mL / L. */
export function fmtWater(ml: number | null | undefined) {
  if (ml == null) return "—";
  const a = Math.abs(ml);
  if (a === 0) return "0 mL";
  if (a < 1000) return `${ml.toPrecision(3)} mL`;
  return `${(ml / 1000).toPrecision(3)} L`;
}

export function fmtCarbon(g: number | null | undefined) {
  if (g == null) return "—";
  if (Math.abs(g) < 1000) return `${g.toPrecision(3)} g CO₂e`;
  return `${(g / 1000).toPrecision(3)} kg CO₂e`;
}

export const fmtMs = (ms: number | null | undefined) =>
  ms == null ? "—" : ms < 1000 ? `${Math.round(ms)} ms` : `${(ms / 1000).toFixed(2)} s`;

export function fmtDate(iso: string | null | undefined, withTime = true) {
  if (!iso) return "—";
  const d = new Date(iso);
  return d.toLocaleString("en-US", {
    month: "short", day: "numeric", year: "numeric", ...(withTime ? { hour: "2-digit", minute: "2-digit" } : {}),
  });
}

export function fmtBucket(bucket: string, unit: "hour" | "day" | "month") {
  if (unit === "hour") return bucket.slice(11, 16);
  if (unit === "day") {
    const d = new Date(`${bucket}T00:00:00`);
    return d.toLocaleDateString("en-US", { month: "short", day: "numeric" });
  }
  const d = new Date(`${bucket}-01T00:00:00`);
  return d.toLocaleDateString("en-US", { month: "short", year: "2-digit" });
}

export const verdictLabel: Record<string, string> = {
  preserved: "Quality preserved",
  minor_degradation: "Minor degradation",
  significant_degradation: "Significant degradation",
  insufficient_data: "Insufficient data",
};

export const methodLabel: Record<string, string> = {
  llmlingua2: "LLMLingua-2",
  skipped_short_prompt: "Skipped (short prompt)",
  rule_based_fallback: "Rule-based fallback",
};

export function tokenMethodLabel(method: string) {
  if (method === "gemini_count_tokens") return "Gemini countTokens (exact)";
  if (method.startsWith("tiktoken:")) return `tiktoken ${method.slice(9)} (estimate)`;
  if (method.startsWith("heuristic")) return "chars/4 heuristic (estimate)";
  return method;
}
