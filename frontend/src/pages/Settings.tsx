import { useEffect, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { CheckCircle2, KeyRound, Loader2, RotateCcw, Save, ShieldCheck, Trash2, XCircle } from "lucide-react";
import { api } from "@/lib/api";
import type { EcoCoefficients, EvalMode, Preferences, Provider, ProviderStatus } from "@/lib/types";
import { useHealth, useSettings } from "@/hooks/queries";
import { Notice, PageHeader } from "@/components/common";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { Slider } from "@/components/ui/slider";
import { Switch } from "@/components/ui/switch";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";

const ECO_FIELDS: { key: keyof EcoCoefficients; label: string; unit: string; step: number }[] = [
  { key: "energy_wh_per_1k_input_tokens", label: "Energy per 1k input tokens", unit: "Wh", step: 0.01 },
  { key: "energy_wh_per_1k_output_tokens", label: "Energy per 1k output tokens", unit: "Wh", step: 0.01 },
  { key: "pue", label: "Power usage effectiveness (PUE)", unit: "×", step: 0.01 },
  { key: "water_onsite_l_per_kwh", label: "On-site water usage (WUE)", unit: "L/kWh", step: 0.1 },
  { key: "water_offsite_l_per_kwh", label: "Off-site water (electricity generation)", unit: "L/kWh", step: 0.1 },
  { key: "carbon_g_per_kwh", label: "Grid carbon intensity", unit: "g/kWh", step: 10 },
  { key: "uncertainty_low", label: "Uncertainty band — low", unit: "×", step: 0.05 },
  { key: "uncertainty_high", label: "Uncertainty band — high", unit: "×", step: 0.5 },
];

export default function Settings() {
  const { data, isLoading } = useSettings();
  const health = useHealth();
  const qc = useQueryClient();
  const [prefs, setPrefs] = useState<Preferences | null>(null);
  useEffect(() => { if (data) setPrefs(structuredClone(data.preferences)); }, [data]);

  const save = useMutation({
    mutationFn: (p: Partial<Preferences>) => api.patchSettings(p),
    onSuccess: () => { toast.success("Settings saved"); qc.invalidateQueries({ queryKey: ["settings"] }); },
    onError: (e: Error) => toast.error(e.message),
  });

  if (isLoading || !data || !prefs) return <Skeleton className="h-[600px]" />;
  const set = <K extends keyof Preferences>(k: K, v: Preferences[K]) => setPrefs({ ...prefs, [k]: v });
  const setEco = (k: keyof EcoCoefficients, v: number | boolean) => setPrefs({ ...prefs, eco: { ...prefs.eco, [k]: v } });
  const dirty = JSON.stringify(prefs) !== JSON.stringify(data.preferences);

  return (
    <div className="fade-in pb-16">
      <PageHeader
        title="Settings"
        description="Provider credentials, defaults, tokenization and the environmental estimation model."
        actions={
          <Button disabled={!dirty || save.isPending} onClick={() => save.mutate(prefs)}>
            {save.isPending ? <Loader2 className="animate-spin" /> : <Save />} Save changes
          </Button>
        }
      />

      <div className="space-y-6">
        {/* Providers */}
        <section>
          <h2 className="mb-3 text-sm font-semibold">Providers & API keys</h2>
          <div className="grid gap-4 md:grid-cols-2">
            {data.providers.map((p) => <ProviderCard key={p.provider} p={p} />)}
          </div>
          <p className="mt-2 text-[11px] text-muted-foreground">
            Keys are encrypted at rest (Fernet / AES-128) and never returned by the API or written to logs. A key stored here overrides a server-level key.
          </p>
        </section>

        {/* Defaults */}
        <Card>
          <CardHeader><CardTitle>Defaults</CardTitle><CardDescription>Pre-filled in the Playground</CardDescription></CardHeader>
          <CardContent className="grid gap-5 md:grid-cols-2 xl:grid-cols-3">
            <Field label="Default provider">
              <Select value={prefs.default_provider} onValueChange={(v) => set("default_provider", v as Provider)}>
                <SelectTrigger><SelectValue /></SelectTrigger>
                <SelectContent><SelectItem value="gemini">Gemini</SelectItem><SelectItem value="groq">Groq</SelectItem></SelectContent>
              </Select>
            </Field>
            {data.providers.map((p) => (
              <Field key={p.provider} label={`Default ${p.label} model`}>
                <Select value={prefs.default_models[p.provider]} onValueChange={(v) => set("default_models", { ...prefs.default_models, [p.provider]: v })}>
                  <SelectTrigger><SelectValue /></SelectTrigger>
                  <SelectContent>{p.models.map((m) => <SelectItem key={m.id} value={m.id}>{m.id}</SelectItem>)}</SelectContent>
                </Select>
              </Field>
            ))}
            <Field label={`Default target retention · ${Math.round(prefs.default_rate * 100)}%`}>
              <Slider className="py-2.5" min={0.1} max={0.95} step={0.05} value={[prefs.default_rate]} onValueChange={([v]) => set("default_rate", v)} />
            </Field>
            <Field label={`Default temperature · ${prefs.default_temperature.toFixed(2)}`}>
              <Slider className="py-2.5" min={0} max={2} step={0.05} value={[prefs.default_temperature]} onValueChange={([v]) => set("default_temperature", v)} />
            </Field>
            <Field label="Default max output tokens">
              <Input type="number" min={1} max={32768} value={prefs.default_max_output_tokens} onChange={(e) => set("default_max_output_tokens", Number(e.target.value))} />
            </Field>
            <Field label="Default evaluation mode">
              <Select value={prefs.default_eval_mode} onValueChange={(v) => set("default_eval_mode", v as EvalMode)}>
                <SelectTrigger><SelectValue /></SelectTrigger>
                <SelectContent>
                  <SelectItem value="full">Full (LLM judge)</SelectItem>
                  <SelectItem value="economy">Economy</SelectItem>
                  <SelectItem value="prompt_only">Prompt-only</SelectItem>
                </SelectContent>
              </Select>
            </Field>
            <Field label="Judge provider (full mode)">
              <Select value={prefs.judge_provider ?? "same"} onValueChange={(v) => set("judge_provider", v === "same" ? null : (v as Provider))}>
                <SelectTrigger><SelectValue /></SelectTrigger>
                <SelectContent>
                  <SelectItem value="same">Same as the run</SelectItem>
                  <SelectItem value="gemini">Gemini</SelectItem>
                  <SelectItem value="groq">Groq</SelectItem>
                </SelectContent>
              </Select>
            </Field>
            <Field label="Judge model (optional)">
              <Input placeholder="same as the run" value={prefs.judge_model ?? ""} onChange={(e) => set("judge_model", e.target.value || null)} />
            </Field>
          </CardContent>
        </Card>

        {/* Compression & tokenization */}
        <div className="grid gap-6 lg:grid-cols-2">
          <Card>
            <CardHeader><CardTitle>Compression preferences</CardTitle><CardDescription>LLMLingua-2 and rule-based cleaning</CardDescription></CardHeader>
            <CardContent className="space-y-4">
              <Toggle label="Constraint guard" desc="Re-insert negations, numbers, constraints and identifiers dropped by the model" checked={prefs.preserve_constraints} onChange={(v) => set("preserve_constraints", v)} />
              <Toggle label="Preserve named entities" desc="Keep capitalised names that appear mid-sentence" checked={prefs.preserve_entities} onChange={(v) => set("preserve_entities", v)} />
              <Toggle label="Remove filler phrases" desc="Greetings, politeness and verbal filler (never negations or constraints)" checked={prefs.remove_fillers} onChange={(v) => set("remove_fillers", v)} />
              <div className="rounded-md border bg-muted/30 px-3 py-2 text-[11px] text-muted-foreground">
                Model: <span className="font-mono text-foreground/80">{health.data?.compression_model.model ?? "…"}</span> · status {health.data?.compression_model.status ?? "…"}
                {health.data?.compression_model.error && <div className="mt-1 text-destructive">{health.data.compression_model.error}</div>}
              </div>
            </CardContent>
          </Card>
          <Card>
            <CardHeader><CardTitle>Tokenization</CardTitle><CardDescription>How tokens are counted before inference</CardDescription></CardHeader>
            <CardContent className="space-y-4">
              <Toggle label="Use provider token counting" desc="Exact counts via Gemini countTokens when a Gemini key is configured (one extra API call per text)" checked={prefs.use_provider_token_count} onChange={(v) => set("use_provider_token_count", v)} />
              <div className="space-y-1.5 text-[11px] text-muted-foreground">
                <p><Badge variant="success" className="mr-1">Exact</Badge>Gemini countTokens; provider usage returned after any inference.</p>
                <p><Badge variant="secondary" className="mr-1">Estimate</Badge>tiktoken (o200k_base) for Groq models and when no key is set — typically within ±10–20% of the model's own tokenizer.</p>
              </div>
            </CardContent>
          </Card>
        </div>

        {/* Eco */}
        <Card>
          <CardHeader className="flex-row items-start justify-between">
            <div>
              <CardTitle>Environmental estimation coefficients</CardTitle>
              <CardDescription>Used for new optimizations. See docs/ECO_METHODOLOGY.md for sources and assumptions.</CardDescription>
            </div>
            <Button variant="ghost" size="sm" onClick={() => set("eco", { ...data.eco_defaults })}><RotateCcw /> Defaults</Button>
          </CardHeader>
          <CardContent className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
            {ECO_FIELDS.map((f) => (
              <Field key={f.key} label={`${f.label} (${f.unit})`}>
                <Input type="number" min={0} step={f.step} value={prefs.eco[f.key] as number}
                  onChange={(e) => setEco(f.key, Math.max(0, Number(e.target.value)))} />
              </Field>
            ))}
            <div className="md:col-span-2 xl:col-span-4">
              <Toggle label="Include off-site water" desc="Add water consumed generating the electricity (scope 2) to on-site cooling water" checked={prefs.eco.include_offsite_water} onChange={(v) => setEco("include_offsite_water", v)} />
            </div>
          </CardContent>
        </Card>

        {/* Pricing */}
        <Card>
          <CardHeader>
            <CardTitle>Model pricing</CardTitle>
            <CardDescription>USD per 1M tokens. Reference prices as of {data.pricing_as_of}. Override if your contract or the list price differs.</CardDescription>
          </CardHeader>
          <CardContent className="px-2">
            <Table>
              <TableHeader><TableRow><TableHead>Model</TableHead><TableHead>Input (ref.)</TableHead><TableHead>Output (ref.)</TableHead><TableHead>Input override</TableHead><TableHead>Output override</TableHead></TableRow></TableHeader>
              <TableBody>
                {data.providers.flatMap((p) => p.models.map((m) => {
                  const key = `${p.provider}/${m.id}`;
                  const ov = prefs.pricing_overrides[key] ?? {};
                  const upd = (field: "input" | "output", v: string) => {
                    const next = { ...prefs.pricing_overrides, [key]: { ...ov, [field]: v === "" ? undefined : Number(v) } };
                    if (next[key].input === undefined && next[key].output === undefined) delete next[key];
                    set("pricing_overrides", next);
                  };
                  return (
                    <TableRow key={key}>
                      <TableCell><span className="text-xs text-muted-foreground capitalize">{p.provider} · </span><span className="font-mono text-xs">{m.id}</span></TableCell>
                      <TableCell className="tabular text-xs">${m.input}</TableCell>
                      <TableCell className="tabular text-xs">${m.output}</TableCell>
                      <TableCell><Input className="h-7 w-24 text-xs" type="number" min={0} step={0.01} placeholder="—" value={ov.input ?? ""} onChange={(e) => upd("input", e.target.value)} /></TableCell>
                      <TableCell><Input className="h-7 w-24 text-xs" type="number" min={0} step={0.01} placeholder="—" value={ov.output ?? ""} onChange={(e) => upd("output", e.target.value)} /></TableCell>
                    </TableRow>
                  );
                }))}
              </TableBody>
            </Table>
          </CardContent>
        </Card>
      </div>

      {dirty && (
        <div className="fixed right-6 bottom-6 z-30 flex items-center gap-3 rounded-xl border bg-popover px-4 py-3 shadow-2xl fade-in">
          <span className="text-xs text-muted-foreground">Unsaved changes</span>
          <Button size="sm" variant="ghost" onClick={() => setPrefs(structuredClone(data.preferences))}>Discard</Button>
          <Button size="sm" onClick={() => save.mutate(prefs)} disabled={save.isPending}><Save /> Save</Button>
        </div>
      )}
    </div>
  );
}

function ProviderCard({ p }: { p: ProviderStatus }) {
  const qc = useQueryClient();
  const [key, setKey] = useState("");
  const [test, setTest] = useState<{ ok: boolean | null; msg: string } | null>(null);
  const refresh = () => { qc.invalidateQueries({ queryKey: ["settings"] }); qc.invalidateQueries({ queryKey: ["models"] }); };
  const saveKey = useMutation({
    mutationFn: () => api.putKey(p.provider, key),
    onSuccess: () => { setKey(""); setTest(null); toast.success(`${p.label} key saved`); refresh(); },
    onError: (e: Error) => toast.error(e.message),
  });
  const removeKey = useMutation({
    mutationFn: () => api.deleteKey(p.provider),
    onSuccess: () => { setTest(null); toast.success(`${p.label} key removed`); refresh(); },
    onError: (e: Error) => toast.error(e.message),
  });
  const testKey = useMutation({
    mutationFn: () => api.providerModels(p.provider),
    onSuccess: (r) => setTest(
      r.key_valid ? { ok: true, msg: `Key valid · ${r.models.length} models available` }
        : r.key_valid === false ? { ok: false, msg: "Key rejected by provider" }
        : { ok: null, msg: r.error ?? "Could not verify (network?)" }),
    onError: (e: Error) => setTest({ ok: false, msg: e.message }),
  });

  return (
    <Card>
      <CardHeader className="flex-row items-start justify-between">
        <div>
          <CardTitle className="flex items-center gap-2"><KeyRound className="size-4 text-primary" />{p.label}</CardTitle>
          <CardDescription>
            {p.key_source === "user" ? <>Your key <span className="font-mono">{p.key_hint}</span></> :
              p.key_source === "server" ? "Using the server-level key" : "Not configured"}
          </CardDescription>
        </div>
        <Badge variant={p.configured ? "success" : "warning"}>{p.configured ? "Configured" : "Missing key"}</Badge>
      </CardHeader>
      <CardContent className="space-y-3">
        <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); if (key.length >= 10) saveKey.mutate(); }}>
          <Input type="password" autoComplete="off" placeholder={p.provider === "gemini" ? "AIza…" : "gsk_…"} value={key} onChange={(e) => setKey(e.target.value)} />
          <Button type="submit" disabled={key.length < 10 || saveKey.isPending}>{saveKey.isPending ? <Loader2 className="animate-spin" /> : <Save />}Save</Button>
        </form>
        <div className="flex flex-wrap items-center gap-2">
          <Button size="sm" variant="outline" disabled={!p.configured || testKey.isPending} onClick={() => testKey.mutate()}>
            {testKey.isPending ? <Loader2 className="animate-spin" /> : <ShieldCheck />} Test connection
          </Button>
          {p.key_source === "user" && (
            <Button size="sm" variant="ghost" className="text-destructive" onClick={() => removeKey.mutate()}><Trash2 /> Remove key</Button>
          )}
          {test && (
            <span className={`flex items-center gap-1 text-xs ${test.ok ? "text-success" : test.ok === false ? "text-destructive" : "text-warning"}`}>
              {test.ok ? <CheckCircle2 className="size-3.5" /> : <XCircle className="size-3.5" />}{test.msg}
            </span>
          )}
        </div>
        {!p.configured && <Notice tone="info">Without a key you can still clean, compress and count tokens; generation and LLM-judge evaluation are disabled.</Notice>}
      </CardContent>
    </Card>
  );
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return <div className="space-y-1.5"><Label>{label}</Label>{children}</div>;
}

function Toggle({ label, desc, checked, onChange }: { label: string; desc: string; checked: boolean; onChange: (v: boolean) => void }) {
  return (
    <div className="flex items-start justify-between gap-4">
      <div><div className="text-sm">{label}</div><div className="text-[11px] text-muted-foreground">{desc}</div></div>
      <Switch checked={checked} onCheckedChange={onChange} className="mt-0.5" />
    </div>
  );
}
