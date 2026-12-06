export type Provider = "gemini" | "groq";
export type EvalMode = "full" | "economy" | "prompt_only";

export interface User {
  id: number;
  email: string;
  created_at: string;
}

export interface TokenStats {
  original_tokens: number;
  cleaned_tokens: number;
  compressed_tokens: number;
  tokens_saved: number;
  cleaning_saved: number;
  compression_saved: number;
  reduction_percentage: number;
  method: string;
  exact: boolean;
  note: string;
}

export interface CompressionMeta {
  method: "llmlingua2" | "skipped_short_prompt" | "rule_based_fallback" | string;
  model: string | null;
  target_rate: number;
  effective_rate: number;
  achieved_word_rate: number | null;
  words_before: number;
  words_after: number;
  guard_rescued_words: string[];
  guard_rescued_count: number;
  segments_total: number;
  segments_compressed: number;
  protected_spans: number;
  duration_ms: number;
  warnings: string[];
}

export interface EcoEstimate {
  input_tokens_saved: number;
  output_tokens_saved: number | null;
  token_source: "estimate" | "provider_count" | "provider_usage" | string;
  energy_wh: number;
  energy_wh_low: number;
  energy_wh_high: number;
  water_ml: number;
  carbon_g: number;
  input_cost_saved_usd: number | null;
  output_cost_saved_usd: number | null;
  cost_saved_usd: number | null;
  price_input_per_m: number | null;
  price_output_per_m: number | null;
  pricing_as_of: string;
  estimation_method: string;
  is_estimate: boolean;
  assumptions: Record<string, number | boolean>;
  warnings: string[];
}

export interface LLMResponse {
  text: string;
  provider: string;
  model: string;
  input_tokens: number | null;
  output_tokens: number | null;
  reasoning_tokens: number | null;
  latency_ms: number;
  finish_reason: string | null;
  usage_source: string;
}

export interface Inference {
  provider: string;
  model: string;
  temperature: number;
  max_output_tokens: number;
  baseline: LLMResponse | null;
  optimized: LLMResponse | null;
  errors: Record<string, string>;
}

export interface Quality {
  mode: EvalMode;
  semantic_similarity: number | null;
  instruction_preservation: number | null;
  relevance: number | null;
  factual_consistency: number | null;
  completeness: number | null;
  overall_score: number | null;
  verdict: "preserved" | "minor_degradation" | "significant_degradation" | "insufficient_data";
  prompt_similarity: number | null;
  prompt_level_score: number | null;
  constraint_retention: { score: number; total: number; missing: { type: string; value: string }[] };
  sources: Record<string, string>;
  judge: {
    reference_scores: Record<string, number | null>;
    violated_instructions: string[];
    contradictions: string[];
    summary: string;
    judge_model: string;
  } | null;
  missing: Record<string, string>;
  errors: string[];
  disclaimer: string;
}

export interface DiffSegment {
  op: "equal" | "removed" | "added" | "truncated";
  text: string;
}

export interface Optimization {
  id: number | null;
  created_at: string | null;
  original_prompt: string;
  cleaned_prompt: string;
  compressed_prompt: string;
  provider: Provider;
  model: string;
  tokens: TokenStats;
  compression: CompressionMeta;
  cleaning: { operations: Record<string, number>; protected_spans: number; chars_before: number; chars_after: number };
  eco: EcoEstimate;
  diff: DiffSegment[];
  timings: Record<string, number>;
  warnings: string[];
  inference: Inference | null;
  quality: Quality | null;
}

export interface HistoryItem {
  id: number;
  created_at: string;
  provider: Provider;
  model: string;
  preview: string;
  original_tokens: number;
  compressed_tokens: number;
  tokens_saved: number;
  compression_percentage: number;
  compression_method: string;
  token_count_exact: boolean;
  has_inference: boolean;
  has_quality: boolean;
  overall_score: number | null;
  estimated_cost_saved: number | null;
}

export interface HistoryPage {
  items: HistoryItem[];
  total: number;
  page: number;
  page_size: number;
}

export interface SeriesPoint {
  bucket: string;
  prompts: number;
  tokens_saved: number;
  energy_wh: number;
  water_ml: number;
  cost_usd: number;
  carbon_g: number;
  avg_reduction: number;
}

export interface Analytics {
  period: string;
  bucket_unit: "hour" | "day" | "month";
  totals: {
    prompts_optimized: number;
    original_tokens: number;
    compressed_tokens: number;
    tokens_saved: number;
    energy_wh: number;
    energy_wh_low: number;
    energy_wh_high: number;
    water_ml: number;
    carbon_g: number;
    cost_usd: number;
    with_inference: number;
    with_quality: number;
    exact_token_counts: number;
    provider_usage_eco: number;
    avg_reduction_percentage: number;
    weighted_reduction_percentage: number;
  };
  timeseries: SeriesPoint[];
  by_provider: { provider: Provider; prompts: number; tokens_saved: number; cost_usd: number }[];
  by_model: { model: string; prompts: number; tokens_saved: number; avg_reduction: number }[];
  quality_averages: Record<string, number>;
  quality_samples: Record<string, number>;
  recent: {
    id: number;
    created_at: string;
    provider: Provider;
    model: string;
    preview: string;
    tokens_saved: number;
    compression_percentage: number;
    overall_score: number | null;
  }[];
  estimates_note: string;
}

export interface MeasurementRecord {
  company: string;
  model: string;
  api_id: string;
  host: string;
  hardware: string;
  size_class: string;
  length_class: string;
  output_tokens: number;
  energy_wh: number;
  energy_wh_min: number;
  energy_wh_max: number;
  energy_wh_std: number;
  carbon_g: number;
  water_site_ml: number;
  water_source_ml: number;
  pue: number;
  carbon_g_per_kwh: number;
  wue_site_l_per_kwh: number;
  wue_source_l_per_kwh: number;
  tokens_per_s: number;
  ttft_s: number;
  context_window_tokens: number;
  intelligence_index: number | null;
  is_outlier: boolean;
}

export interface MeasurementSample {
  source: string;
  total_records: number;
  records: MeasurementRecord[];
}

export interface ModelInfo {
  id: string;
  input: number | null;
  output: number | null;
  energy_factor: number;
  context: number | null;
}

export interface ProviderStatus {
  provider: Provider;
  label: string;
  configured: boolean;
  key_source: "user" | "server" | null;
  key_hint: string | null;
  default_model: string;
  models: ModelInfo[];
}

export interface EcoCoefficients {
  energy_wh_per_1k_input_tokens: number;
  energy_wh_per_1k_output_tokens: number;
  pue: number;
  water_onsite_l_per_kwh: number;
  water_offsite_l_per_kwh: number;
  include_offsite_water: boolean;
  carbon_g_per_kwh: number;
  uncertainty_low: number;
  uncertainty_high: number;
}

export interface Preferences {
  default_provider: Provider;
  default_models: Record<Provider, string>;
  default_rate: number;
  default_temperature: number;
  default_max_output_tokens: number;
  default_eval_mode: EvalMode;
  preserve_constraints: boolean;
  preserve_entities: boolean;
  remove_fillers: boolean;
  use_provider_token_count: boolean;
  judge_provider: Provider | null;
  judge_model: string | null;
  eco: EcoCoefficients;
  pricing_overrides: Record<string, { input?: number; output?: number }>;
}

export interface SettingsResponse {
  preferences: Preferences;
  providers: ProviderStatus[];
  eco_defaults: EcoCoefficients;
  pricing_as_of: string;
}

export interface Health {
  status: string;
  database: { ok: boolean; error: string | null };
  compression_model: { status: string; model: string; error: string | null; load_seconds: number | null };
  embedding_model: { status: string; model: string; error: string | null };
  providers_server_configured: Record<Provider, boolean>;
  compression_fallback_enabled: boolean;
}
