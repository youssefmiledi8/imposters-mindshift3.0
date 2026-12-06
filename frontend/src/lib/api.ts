import type {
  Analytics, EvalMode, Health, HistoryPage, Inference, Optimization, Preferences, Provider, Quality,
  MeasurementSample, SettingsResponse, User,
} from "./types";

const BASE = (import.meta.env.VITE_API_URL as string | undefined)?.replace(/\/$/, "") ?? "";
const TOKEN_KEY = "po_token";

export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string, public details?: unknown) {
    super(message);
  }
}

export const tokenStore = {
  get: () => localStorage.getItem(TOKEN_KEY),
  set: (t: string) => localStorage.setItem(TOKEN_KEY, t),
  clear: () => localStorage.removeItem(TOKEN_KEY),
};

let onUnauthorized: (() => void) | null = null;
export const setUnauthorizedHandler = (fn: () => void) => {
  onUnauthorized = fn;
};

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  if (init.body && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");
  const token = tokenStore.get();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  let res: Response;
  try {
    res = await fetch(`${BASE}/api${path}`, { ...init, headers });
  } catch {
    throw new ApiError(0, "network_error", "Cannot reach the API server. Is the backend running?");
  }
  if (res.status === 204) return undefined as T;
  const data = await res.json().catch(() => null);
  if (!res.ok) {
    const err = data?.error ?? {};
    if (res.status === 401 && token) onUnauthorized?.();
    let message: string = err.message ?? `Request failed (${res.status})`;
    if (err.code === "validation_error" && Array.isArray(err.details) && err.details[0]) {
      const d = err.details[0];
      message = `${(d.loc ?? []).slice(1).join(".") || "input"}: ${d.msg}`;
    }
    throw new ApiError(res.status, err.code ?? "http_error", message, err.details);
  }
  return data as T;
}

const post = <T>(path: string, body: unknown) => request<T>(path, { method: "POST", body: JSON.stringify(body) });

export interface OptimizeParams {
  prompt: string;
  provider: Provider;
  model: string;
  rate: number;
  min_tokens_kept?: number;
  preserve_terms?: string[];
  preserve_constraints?: boolean;
  preserve_entities?: boolean;
  remove_fillers?: boolean;
  save?: boolean;
}

export interface RunParams extends OptimizeParams {
  temperature: number;
  max_output_tokens: number;
  system_prompt?: string | null;
  run_baseline: boolean;
  eval_mode: EvalMode | null;
}

export const api = {
  health: () => request<Health>("/health"),
  register: (email: string, password: string) =>
    post<{ access_token: string; user: User }>("/auth/register", { email, password }),
  login: (email: string, password: string) =>
    post<{ access_token: string; user: User }>("/auth/login", { email, password }),
  me: () => request<User>("/auth/me"),

  optimize: (p: OptimizeParams) => post<Optimization>("/optimize", p),
  optimizeAndRun: (p: RunParams) => post<Optimization>("/optimize-and-run", p),
  inference: (p: { provider: Provider; model: string; optimization_id?: number; prompt?: string;
    variant?: "compressed" | "cleaned" | "original"; temperature: number; max_output_tokens: number }) =>
    post<Inference>("/inference", p),
  evaluate: (p: { optimization_id: number; mode: EvalMode; temperature?: number; max_output_tokens?: number;
    regenerate?: boolean }) => post<Quality>("/evaluate", p),
  countTokens: (texts: string[], provider?: Provider, model?: string) =>
    post<{ counts: number[]; method: string; exact: boolean; note: string }>("/tokens/count", { texts, provider, model }),

  history: (params: Record<string, string | number | undefined>) => {
    const q = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => v !== undefined && v !== "" && q.set(k, String(v)));
    return request<HistoryPage>(`/history?${q}`);
  },
  historyItem: (id: number) => request<Optimization>(`/history/${id}`),
  deleteHistory: (id: number) => request<void>(`/history/${id}`, { method: "DELETE" }),
  analytics: (period: string, provider?: string) =>
    request<Analytics>(`/analytics?period=${period}${provider ? `&provider=${provider}` : ""}`),
  measurementSample: (count = 6) =>
    request<MeasurementSample>(`/measurements/sample?count=${count}`),

  settings: () => request<SettingsResponse>("/settings"),
  patchSettings: (patch: Partial<Preferences>) =>
    request<{ preferences: Preferences }>("/settings", { method: "PATCH", body: JSON.stringify(patch) }),
  putKey: (provider: Provider, api_key: string) =>
    request<{ key_hint: string }>(`/settings/api-keys/${provider}`, { method: "PUT", body: JSON.stringify({ api_key }) }),
  deleteKey: (provider: Provider) => request<void>(`/settings/api-keys/${provider}`, { method: "DELETE" }),
  providerModels: (provider: Provider) =>
    request<{ provider: Provider; source: string; models: string[]; key_valid: boolean | null; error?: string }>(
      `/providers/${provider}/models`),
};
