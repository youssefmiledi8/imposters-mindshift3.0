"""Quality evaluation of compressed prompts (pipeline step 7).

Baseline (A): cleaned prompt -> LLM.  Optimized (B): compressed prompt -> same LLM, same settings.

Metrics (all normalised to 0..1, `None` = not computed, with the reason in `missing`):

* semantic_similarity     - cosine similarity of Sentence-Transformers embeddings of A and B.
                             Measures closeness of meaning, NOT factual correctness.
* instruction_preservation - LLM judge: does B satisfy every instruction/constraint of the
                             original prompt? Falls back to a structural check (constraint
                             retention in the compressed prompt) when no judge runs.
* relevance / completeness - LLM judge, scored for both A and B; B's score is reported.
* factual_consistency      - LLM judge: are B's claims consistent with A (the reference)?
                             This is consistency with the baseline, not ground truth.

Evaluation modes (to control extra API cost):
* full        - 2 generations + 1 judge call.
* economy     - 2 generations, embeddings + structural check, no judge call.
* prompt_only - no API calls; prompt-level similarity and constraint retention only.
"""
from __future__ import annotations

import json
import logging
import re
import threading
from dataclasses import asdict, dataclass, field
from typing import Any, Protocol

from app.core.config import get_settings
from app.services.compression_service import CONSTRAINTS, NEGATIONS
from app.services.llm_service import GenerationConfig, LLMProvider

logger = logging.getLogger(__name__)

WEIGHTS = {
    "semantic_similarity": 0.20,
    "instruction_preservation": 0.30,
    "relevance": 0.15,
    "factual_consistency": 0.20,
    "completeness": 0.15,
}
MODES = ("full", "economy", "prompt_only")


# ---------------------------------------------------------------------------------
# Embeddings
# ---------------------------------------------------------------------------------
class Embedder(Protocol):
    def encode(self, sentences: list[str], **kwargs: Any) -> Any: ...


class EmbeddingManager:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._model: Embedder | None = None
        self.status = "not_loaded"
        self.error: str | None = None
        self.model_name = get_settings().embedding_model

    def set_backend(self, model: Embedder | None, name: str = "custom") -> None:
        with self._lock:
            self._model, self.model_name = model, name
            self.status, self.error = ("ready" if model else "not_loaded"), None

    def get(self) -> Embedder | None:
        if self._model is not None:
            return self._model
        with self._lock:
            if self._model is not None or self.status == "failed":
                return self._model
            try:
                from sentence_transformers import SentenceTransformer

                self._model = SentenceTransformer(get_settings().embedding_model, device="cpu")
                self.status = "ready"
            except ImportError as exc:
                self.status, self.error = "failed", f"sentence-transformers not installed ({exc.name})"
            except Exception as exc:
                self.status, self.error = "failed", f"{type(exc).__name__}: {str(exc)[:300]}"
            if self.status == "failed":
                logger.error("Embedding model unavailable: %s", self.error)
            return self._model

    def retry(self) -> None:
        with self._lock:
            if self.status == "failed":
                self.status, self.error = "not_loaded", None

    def info(self) -> dict:
        return {"status": self.status, "model": self.model_name, "error": self.error}


embedding_manager = EmbeddingManager()


def cosine_similarity(a: str, b: str) -> float | None:
    model = embedding_manager.get()
    if model is None or not a.strip() or not b.strip():
        return None
    import numpy as np

    vecs = np.asarray(model.encode([a, b], normalize_embeddings=True))
    sim = float(np.dot(vecs[0], vecs[1]) / ((np.linalg.norm(vecs[0]) * np.linalg.norm(vecs[1])) or 1.0))
    return round(max(0.0, min(1.0, sim)), 4)


# ---------------------------------------------------------------------------------
# Structural (API-free) constraint retention
# ---------------------------------------------------------------------------------
_NUM = re.compile(r"\d+(?:[.,]\d+)*%?")
_QUOTED = re.compile(r"[\"“']([^\"”'\n]{2,60})[\"”']")
_TECH = re.compile(r"\b(?:\w*[a-z][A-Z]\w*|\w+_\w+|\w+\.\w{1,6}|[A-Z]{2,}\d*)\b")


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s.lower()).strip()


def extract_constraints(prompt: str, preserve_terms: list[str] | None = None) -> list[dict]:
    items: list[dict] = []
    for m in _NUM.finditer(prompt):
        items.append({"type": "number", "value": m.group(0)})
    for m in _QUOTED.finditer(prompt):
        items.append({"type": "quoted", "value": m.group(1)})
    for m in _TECH.finditer(prompt):
        items.append({"type": "technical", "value": m.group(0)})
    words = re.findall(r"[\w']+", prompt.lower())
    for i, w in enumerate(words):
        if w in NEGATIONS or w.endswith("n't"):
            items.append({"type": "negation", "value": " ".join(words[i:i + 2])})
        elif w in CONSTRAINTS and w in {"must", "only", "always", "exactly", "never", "maximum", "minimum",
                                        "json", "yaml", "csv", "markdown"}:
            items.append({"type": "constraint", "value": w})
    for t in preserve_terms or []:
        if t.strip():
            items.append({"type": "user_term", "value": t.strip()})
    seen, unique = set(), []
    for it in items:
        key = (it["type"], _norm(it["value"]))
        if key not in seen:
            seen.add(key)
            unique.append(it)
    return unique


def constraint_retention(cleaned: str, compressed: str, preserve_terms: list[str] | None = None) -> dict:
    items = extract_constraints(cleaned, preserve_terms)
    comp = _norm(compressed)
    comp_words = set(re.findall(r"[\w']+", comp))
    missing = []
    for it in items:
        v = _norm(it["value"])
        if it["type"] == "negation":
            ok = v.split()[0] in comp_words  # the negator itself must survive
        else:
            ok = v in comp
        if not ok:
            missing.append(it)
    score = 1.0 if not items else round(1 - len(missing) / len(items), 4)
    return {"score": score, "total": len(items), "missing": missing[:50]}


# ---------------------------------------------------------------------------------
# LLM judge
# ---------------------------------------------------------------------------------
JUDGE_SYSTEM = (
    "You are a strict, impartial evaluator of LLM outputs. You compare a CANDIDATE response against a "
    "REFERENCE response for the same task. Judge only what is asked. Respond with a single JSON object."
)

JUDGE_TEMPLATE = """TASK PROMPT (the user's original instructions):
<<<PROMPT
{prompt}
PROMPT>>>

REFERENCE response (generated from the full prompt):
<<<REFERENCE
{baseline}
REFERENCE>>>

CANDIDATE response (generated from a compressed version of the prompt):
<<<CANDIDATE
{optimized}
CANDIDATE>>>

Score each item from 0 to 10 (integers). Use the TASK PROMPT as the source of truth for instructions.
Return exactly this JSON shape:
{{
  "reference": {{"instruction_following": int, "relevance": int, "completeness": int}},
  "candidate": {{"instruction_following": int, "relevance": int, "completeness": int}},
  "factual_consistency": int,
  "violated_instructions": [string],
  "contradictions": [string],
  "summary": string
}}
Definitions:
- instruction_following: every explicit instruction, constraint, format and negation in the TASK PROMPT is respected.
- relevance: the response addresses the task and nothing irrelevant.
- completeness: all parts of the task are covered with adequate depth.
- factual_consistency: CANDIDATE makes no claims that contradict the REFERENCE (10 = fully consistent). Differences in wording are fine.
- violated_instructions: instructions the CANDIDATE fails that the REFERENCE satisfies.
- contradictions: factual claims in CANDIDATE that conflict with REFERENCE."""


def _parse_json(text: str) -> dict:
    text = text.strip()
    fence = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, re.DOTALL)
    if fence:
        text = fence.group(1)
    else:
        start, end = text.find("{"), text.rfind("}")
        if start >= 0 and end > start:
            text = text[start:end + 1]
    return json.loads(text)


def _score(v: Any) -> float | None:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return round(max(0.0, min(10.0, f)) / 10, 4)


async def llm_judge(provider: LLMProvider, model: str, prompt: str, baseline: str, optimized: str) -> dict:
    cfg = GenerationConfig(temperature=0.0, max_output_tokens=1200, system_prompt=JUDGE_SYSTEM, json_mode=True)
    resp = await provider.generate(JUDGE_TEMPLATE.format(prompt=prompt[:30000], baseline=baseline[:20000],
                                                         optimized=optimized[:20000]), model, cfg)
    data = _parse_json(resp.text)
    cand, ref = data.get("candidate") or {}, data.get("reference") or {}
    return {
        "instruction_preservation": _score(cand.get("instruction_following")),
        "relevance": _score(cand.get("relevance")),
        "completeness": _score(cand.get("completeness")),
        "factual_consistency": _score(data.get("factual_consistency")),
        "reference_scores": {k: _score(ref.get(k)) for k in ("instruction_following", "relevance", "completeness")},
        "violated_instructions": [str(x) for x in (data.get("violated_instructions") or [])][:20],
        "contradictions": [str(x) for x in (data.get("contradictions") or [])][:20],
        "summary": str(data.get("summary", ""))[:1000],
        "judge_model": resp.model,
        "judge_tokens": {"input": resp.input_tokens, "output": resp.output_tokens},
    }


# ---------------------------------------------------------------------------------
# Orchestration
# ---------------------------------------------------------------------------------
@dataclass
class QualityReport:
    mode: str
    semantic_similarity: float | None = None
    instruction_preservation: float | None = None
    relevance: float | None = None
    factual_consistency: float | None = None
    completeness: float | None = None
    overall_score: float | None = None
    verdict: str = "insufficient_data"
    prompt_similarity: float | None = None
    prompt_level_score: float | None = None  # mean(prompt similarity, constraint retention); API-free signal
    constraint_retention: dict = field(default_factory=dict)
    sources: dict = field(default_factory=dict)
    judge: dict | None = None
    missing: dict = field(default_factory=dict)   # metric -> reason it is absent
    errors: list[str] = field(default_factory=list)
    disclaimer: str = ("Semantic similarity measures closeness of meaning between the two responses; it does "
                       "not establish factual correctness. Factual consistency is judged against the baseline "
                       "response, not against ground truth.")

    def as_dict(self) -> dict:
        return asdict(self)


def _overall(report: QualityReport) -> tuple[float | None, str]:
    vals = {k: getattr(report, k) for k in WEIGHTS if getattr(report, k) is not None}
    if len(vals) < 2:
        return None, "insufficient_data"
    total_w = sum(WEIGHTS[k] for k in vals)
    score = round(sum(WEIGHTS[k] * v for k, v in vals.items()) / total_w, 4)
    if score >= 0.85:
        verdict = "preserved"
    elif score >= 0.70:
        verdict = "minor_degradation"
    else:
        verdict = "significant_degradation"
    return score, verdict


async def evaluate(*, mode: str, cleaned_prompt: str, compressed_prompt: str, baseline_response: str | None,
                   optimized_response: str | None, judge: LLMProvider | None = None, judge_model: str | None = None,
                   preserve_terms: list[str] | None = None, generation_errors: dict | None = None) -> QualityReport:
    if mode not in MODES:
        raise ValueError(f"mode must be one of {MODES}")
    report = QualityReport(mode=mode)
    for k, v in (generation_errors or {}).items():
        report.errors.append(f"{k} generation failed: {v}")

    report.constraint_retention = constraint_retention(cleaned_prompt, compressed_prompt, preserve_terms)
    try:
        report.prompt_similarity = cosine_similarity(cleaned_prompt, compressed_prompt)
    except Exception as exc:
        report.errors.append(f"Prompt similarity failed: {type(exc).__name__}")
    emb_reason = (f"Embedding model unavailable: {embedding_manager.error}"
                  if embedding_manager.status == "failed" else None)

    have_responses = bool(baseline_response and baseline_response.strip()
                          and optimized_response and optimized_response.strip())
    if mode == "prompt_only":
        reason = "prompt_only mode: no responses generated"
        for k in ("semantic_similarity", "relevance", "factual_consistency", "completeness"):
            report.missing[k] = reason
    elif not have_responses:
        which = [n for n, r in (("baseline", baseline_response), ("optimized", optimized_response))
                 if not (r and r.strip())]
        reason = f"Missing reference response(s): {', '.join(which)}"
        for k in ("semantic_similarity", "relevance", "factual_consistency", "completeness"):
            report.missing[k] = reason
    else:
        try:
            report.semantic_similarity = cosine_similarity(baseline_response, optimized_response)
            if report.semantic_similarity is None:
                report.missing["semantic_similarity"] = emb_reason or embedding_manager.error or \
                    "Embedding model unavailable"
            else:
                report.sources["semantic_similarity"] = f"sentence-transformers:{embedding_manager.model_name}"
        except Exception as exc:
            report.missing["semantic_similarity"] = f"Embedding failed: {type(exc).__name__}"

        if mode == "full":
            if judge is None or not judge_model:
                for k in ("relevance", "factual_consistency", "completeness"):
                    report.missing[k] = "No judge provider configured"
            else:
                try:
                    j = await llm_judge(judge, judge_model, cleaned_prompt, baseline_response, optimized_response)
                    report.judge = j
                    for k in ("instruction_preservation", "relevance", "completeness", "factual_consistency"):
                        setattr(report, k, j[k])
                        if j[k] is None:
                            report.missing[k] = "Judge returned no valid score"
                        else:
                            report.sources[k] = f"llm_judge:{j['judge_model']}"
                except Exception as exc:
                    msg = getattr(exc, "message", None) or type(exc).__name__
                    report.errors.append(f"LLM judge failed: {msg}")
                    for k in ("relevance", "factual_consistency", "completeness"):
                        report.missing[k] = "LLM judge failed"
        else:
            for k in ("relevance", "factual_consistency", "completeness"):
                report.missing[k] = "economy mode: LLM judge skipped"

    if report.instruction_preservation is None:
        report.instruction_preservation = report.constraint_retention["score"]
        report.sources["instruction_preservation"] = "structural_constraint_retention"
    if report.semantic_similarity is None and "semantic_similarity" not in report.missing:
        report.missing["semantic_similarity"] = emb_reason or "not computed"

    if report.prompt_similarity is not None:
        report.prompt_level_score = round((report.prompt_similarity + report.constraint_retention["score"]) / 2, 4)
    report.overall_score, report.verdict = _overall(report)
    return report
