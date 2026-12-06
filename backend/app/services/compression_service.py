"""LLMLingua-2 prompt compression (pipeline step 3).

How it works
------------
1. Code blocks, inline code and URLs are protected (never sent to the model).
2. The remaining text is split into line-level segments, which are compressed in one
   batched LLMLingua-2 call (`compress_prompt` with a list context, token-level filter).
3. *Constraint guard*: LLMLingua-2 is extractive (it keeps an ordered subset of words), so
   each compressed segment is aligned back onto the original words. Words that carry hard
   meaning - negations, numbers, modal constraints, technical identifiers, named entities
   and user-specified terms - are re-inserted if the model dropped them. The final text is
   rebuilt from the *original* surface forms, so no tokenizer artefacts leak through.
4. Metadata (target vs achieved rate, rescued words, removed spans, timings) is returned.

LLMLingua's own `force_tokens` is only used for punctuation: it performs raw substring
replacement, so forcing a word like "not" would also corrupt "nothing".

The model is never replaced by truncation. When it cannot be loaded, the service either
raises `ModelUnavailableError` or returns the cleaned prompt unchanged with
`method="rule_based_fallback"` and an explicit warning (configurable).
"""
from __future__ import annotations

import difflib
import logging
import re
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Protocol

from app.core.config import get_settings
from app.core.errors import ModelUnavailableError
from app.services.cleaning_service import _PLACEHOLDER_RE, protect_spans

logger = logging.getLogger(__name__)

PUNCT_FORCE_TOKENS = ["\n", ".", "?", "!", ","]

NEGATIONS = {
    "not", "no", "never", "none", "nor", "neither", "without", "nothing", "nobody", "nowhere",
    "cannot", "can't", "don't", "doesn't", "didn't", "won't", "wouldn't", "shouldn't", "mustn't",
    "isn't", "aren't", "wasn't", "weren't", "haven't", "hasn't", "hadn't", "couldn't", "avoid",
    "except", "unless", "exclude", "excluding", "omit", "forbid", "forbidden", "prohibited", "ne", "pas",
}
CONSTRAINTS = {
    "must", "only", "always", "exactly", "required", "require", "requires", "mandatory", "least", "most",
    "maximum", "minimum", "max", "min", "limit", "under", "below", "above", "within", "before", "after",
    "strictly", "all", "every", "each", "json", "yaml", "csv", "markdown", "format", "words", "sentences",
    "bullet", "bullets", "characters", "tokens",
}
_WORD_UNITS = re.compile(r"\w+(?:'\w+)?|[^\w\s]", re.UNICODE)
_TECHNICAL = re.compile(r"(?:\w*[a-z][A-Z]\w*|\w+_\w+|\w+\.\w+|[A-Z]{2,}\w*|\w*\d\w*|[<>=≤≥%$€£#@/\\]+)")


class CompressorBackend(Protocol):
    def compress_prompt(self, context: list[str], **kwargs: Any) -> dict[str, Any]: ...


@dataclass
class CompressionOptions:
    rate: float = 0.5                     # target fraction of tokens to KEEP (LLMLingua convention)
    min_tokens_kept: int = 0              # absolute floor on retained content
    preserve_constraints: bool = True     # constraint guard on/off
    preserve_entities: bool = True        # keep mid-sentence capitalised words
    preserve_terms: list[str] = field(default_factory=list)
    allow_fallback: bool | None = None    # None -> use server setting


@dataclass
class CompressionResult:
    compressed: str
    method: str                     # "llmlingua2" | "skipped_short_prompt" | "rule_based_fallback"
    model: str | None
    target_rate: float
    effective_rate: float
    achieved_rate: float | None     # by words, model-internal; final tokens are measured by token_service
    words_before: int
    words_after: int
    guard_rescued: list[str]
    segments_total: int
    segments_compressed: int
    protected_spans: int
    duration_ms: float
    warnings: list[str] = field(default_factory=list)

    def metadata(self) -> dict[str, Any]:
        return {
            "method": self.method,
            "model": self.model,
            "target_rate": self.target_rate,
            "effective_rate": self.effective_rate,
            "achieved_word_rate": self.achieved_rate,
            "words_before": self.words_before,
            "words_after": self.words_after,
            "guard_rescued_words": self.guard_rescued[:100],
            "guard_rescued_count": len(self.guard_rescued),
            "segments_total": self.segments_total,
            "segments_compressed": self.segments_compressed,
            "protected_spans": self.protected_spans,
            "duration_ms": round(self.duration_ms, 2),
            "warnings": self.warnings,
        }


# ---------------------------------------------------------------------------------
# Model management (lazy, thread-safe singleton with explicit status)
# ---------------------------------------------------------------------------------
class ModelManager:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._backend: CompressorBackend | None = None
        self.status = "not_loaded"     # not_loaded | loading | ready | failed
        self.error: str | None = None
        self.model_name = get_settings().llmlingua_model
        self.load_seconds: float | None = None

    def set_backend(self, backend: CompressorBackend | None, model_name: str = "custom") -> None:
        """Inject a backend (used by tests and for alternative deployments)."""
        with self._lock:
            self._backend = backend
            self.status = "ready" if backend else "not_loaded"
            self.error = None
            self.model_name = model_name

    def get(self) -> CompressorBackend:
        if self._backend is not None:
            return self._backend
        with self._lock:
            if self._backend is not None:
                return self._backend
            if self.status == "failed":
                raise ModelUnavailableError(f"LLMLingua-2 model failed to load: {self.error}",
                                            details={"model": self.model_name})
            self.status = "loading"
            started = time.perf_counter()
            s = get_settings()
            try:
                from llmlingua import PromptCompressor  # heavy import, deferred on purpose

                self._backend = PromptCompressor(
                    model_name=s.llmlingua_model, use_llmlingua2=True, device_map=s.llmlingua_device,
                )
                self.model_name = s.llmlingua_model
                self.status = "ready"
                self.load_seconds = round(time.perf_counter() - started, 2)
                logger.info("LLMLingua-2 model %s loaded in %.1fs", s.llmlingua_model, self.load_seconds)
                return self._backend
            except ImportError as exc:
                self.status, self.error = "failed", f"llmlingua/torch not installed ({exc.name})"
            except Exception as exc:  # network, missing weights, OOM...
                self.status, self.error = "failed", f"{type(exc).__name__}: {str(exc)[:300]}"
            logger.error("LLMLingua-2 unavailable: %s", self.error)
            raise ModelUnavailableError(f"LLMLingua-2 model failed to load: {self.error}",
                                        details={"model": s.llmlingua_model})

    def retry(self) -> None:
        with self._lock:
            if self.status == "failed":
                self.status, self.error = "not_loaded", None

    def info(self) -> dict[str, Any]:
        return {"status": self.status, "model": self.model_name, "error": self.error,
                "load_seconds": self.load_seconds}


model_manager = ModelManager()


def preload_in_background() -> None:
    def _load():
        try:
            model_manager.get()
        except ModelUnavailableError:
            pass

    threading.Thread(target=_load, name="llmlingua-preload", daemon=True).start()


# ---------------------------------------------------------------------------------
# Segmentation & guard
# ---------------------------------------------------------------------------------
@dataclass
class _Segment:
    text: str
    compressible: bool


def _segment(text_with_placeholders: str) -> list[_Segment]:
    """Split into line-level pieces; placeholders become their own non-compressible segments."""
    segments: list[_Segment] = []
    lines = text_with_placeholders.split("\n")
    for li, line in enumerate(lines):
        pos = 0
        for m in _PLACEHOLDER_RE.finditer(line):
            if m.start() > pos:
                segments.append(_Segment(line[pos:m.start()], True))
            segments.append(_Segment(m.group(0), False))
            pos = m.end()
        if pos < len(line):
            segments.append(_Segment(line[pos:], True))
        if li < len(lines) - 1:
            segments.append(_Segment("\n", False))
    # Whitespace-only or tiny pieces are not worth a model pass.
    for seg in segments:
        if seg.compressible and len(_WORD_UNITS.findall(seg.text)) < 3:
            seg.compressible = False
    return segments


def _split_long(segment: str, max_words: int) -> list[str]:
    words = segment.split(" ")
    if len(words) <= max_words:
        return [segment]
    sentences = re.split(r"(?<=[.!?;])\s+", segment)
    out, cur = [], ""
    for s in sentences:
        if cur and len((cur + " " + s).split()) > max_words:
            out.append(cur)
            cur = s
        else:
            cur = f"{cur} {s}".strip()
    if cur:
        out.append(cur)
    return out


def _protected_words(original: str, opts: CompressionOptions) -> set[int]:
    """Indexes of whitespace tokens in `original` that the guard must keep."""
    tokens = original.split()
    keep: set[int] = set()
    terms = [t.lower().split() for t in opts.preserve_terms if t.strip()]
    lowered = [re.sub(r"^\W+|\W+$", "", t).lower() for t in tokens]
    for i, (tok, low) in enumerate(zip(tokens, lowered)):
        if any(c.isdigit() for c in tok):
            keep.add(i)
        if not opts.preserve_constraints:
            continue
        if low in NEGATIONS or low.endswith("n't") or low in CONSTRAINTS:
            keep.add(i)
        elif _TECHNICAL.fullmatch(re.sub(r"^[\"'(\[]+|[\"')\].,;:!?]+$", "", tok) or "x"):
            keep.add(i)
        elif opts.preserve_entities and i > 0 and tok[:1].isupper() and not tokens[i - 1].endswith((".", "!", "?", ":")):
            keep.add(i)
    for term in terms:
        n = len(term)
        for i in range(len(lowered) - n + 1):
            if lowered[i:i + n] == term:
                keep.update(range(i, i + n))
    return keep


def _reconstruct(original: str, compressed: str, opts: CompressionOptions) -> tuple[str, list[str]]:
    """Align compressed output onto original words; rebuild from original surface forms."""
    tokens = original.split()
    if not tokens:
        return original, []
    units: list[str] = []
    owner: list[int] = []
    for i, tok in enumerate(tokens):
        for u in _WORD_UNITS.findall(tok):
            units.append(u.lower())
            owner.append(i)
    comp_units = [u.lower() for u in _WORD_UNITS.findall(compressed)]
    kept_tokens: set[int] = set()
    sm = difflib.SequenceMatcher(a=units, b=comp_units, autojunk=False)
    for block in sm.get_matching_blocks():
        for k in range(block.a, block.a + block.size):
            if re.match(r"\w", units[k]) or block.size > 1:
                kept_tokens.add(owner[k])
    protected = _protected_words(original, opts)
    rescued = sorted(protected - kept_tokens)
    final = sorted(kept_tokens | protected)
    return " ".join(tokens[i] for i in final), [tokens[i] for i in rescued]


def _join(parts: list[str]) -> str:
    out = ""
    for p in parts:
        if p == "\n":
            out = out.rstrip(" ") + "\n"
        elif not out or out.endswith(("\n", " ")) or p.startswith((" ", ".", ",", ";", ":", "!", "?", ")")):
            out += p
        else:
            out += " " + p
    return re.sub(r"[ \t]+\n", "\n", re.sub(r"\n{3,}", "\n\n", out)).strip()


# ---------------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------------
def compress(cleaned_prompt: str, opts: CompressionOptions | None = None) -> CompressionResult:
    opts = opts or CompressionOptions()
    s = get_settings()
    started = time.perf_counter()
    rate = min(max(opts.rate, 0.05), 1.0)
    words_before = len(cleaned_prompt.split())
    allow_fallback = s.compression_allow_fallback if opts.allow_fallback is None else opts.allow_fallback

    def _result(text: str, method: str, model: str | None, eff: float, rescued=None, seg_total=0, seg_comp=0,
                spans=0, warnings=None) -> CompressionResult:
        words_after = len(text.split())
        return CompressionResult(
            compressed=text, method=method, model=model, target_rate=opts.rate, effective_rate=round(eff, 4),
            achieved_rate=round(words_after / words_before, 4) if words_before else None,
            words_before=words_before, words_after=words_after, guard_rescued=rescued or [],
            segments_total=seg_total, segments_compressed=seg_comp, protected_spans=spans,
            duration_ms=(time.perf_counter() - started) * 1000, warnings=warnings or [])

    # Rough token estimate for the "too short to compress" and min-floor decisions.
    approx_tokens = max(1, int(len(cleaned_prompt) / 4))
    if approx_tokens < s.compression_min_tokens:
        return _result(cleaned_prompt, "skipped_short_prompt", None, 1.0,
                       warnings=[f"Prompt shorter than {s.compression_min_tokens} tokens; compression skipped."])

    effective = rate
    if opts.min_tokens_kept > 0:
        effective = min(1.0, max(rate, opts.min_tokens_kept / approx_tokens))

    try:
        backend = model_manager.get()
    except ModelUnavailableError as exc:
        if not allow_fallback:
            raise
        return _result(cleaned_prompt, "rule_based_fallback", None, 1.0, warnings=[
            f"LLMLingua-2 unavailable ({model_manager.error or exc.message}). "
            "Only rule-based cleaning was applied; no model compression and no truncation."])

    work, spans = protect_spans(cleaned_prompt)
    segments = _segment(work)
    # Further split very long lines so each model chunk stays within the encoder window.
    expanded: list[_Segment] = []
    for seg in segments:
        if seg.compressible:
            expanded.extend(_Segment(p, True) for p in _split_long(seg.text, s.compression_chunk_max_words))
        else:
            expanded.append(seg)
    segments = expanded
    to_compress = [seg.text for seg in segments if seg.compressible]

    warnings: list[str] = []
    compressed_list: list[str] = []
    if to_compress:
        try:
            out = backend.compress_prompt(
                to_compress, rate=effective, force_tokens=PUNCT_FORCE_TOKENS, force_reserve_digit=True,
                drop_consecutive=True, use_context_level_filter=False, use_token_level_filter=True,
            )
        except Exception as exc:
            logger.exception("LLMLingua-2 inference failed")
            raise ModelUnavailableError(f"LLMLingua-2 inference failed: {type(exc).__name__}") from exc
        compressed_list = list(out.get("compressed_prompt_list") or [])
        if len(compressed_list) != len(to_compress):
            raise ModelUnavailableError("LLMLingua-2 returned an unexpected number of segments")

    rescued_all: list[str] = []
    parts: list[str] = []
    it = iter(compressed_list)
    for seg in segments:
        if not seg.compressible:
            parts.append(seg.text)
            continue
        rebuilt, rescued = _reconstruct(seg.text, next(it), opts)
        rescued_all.extend(rescued)
        if rebuilt:
            parts.append(rebuilt)
    final = _join(parts)
    final = _PLACEHOLDER_RE.sub(lambda m: spans[int(m.group(1))], final)
    if rescued_all:
        warnings.append(f"Constraint guard restored {len(rescued_all)} word(s) dropped by the model.")
    return _result(final, "llmlingua2", model_manager.model_name, effective, rescued_all,
                   len(segments), len(to_compress), len(spans), warnings)
