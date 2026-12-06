"""Rule-based, meaning-preserving prompt cleaning (pipeline step 2).

Design rules:
* Code (fenced blocks, inline code, indented blocks) and URLs are *protected*: they are
  extracted before cleaning and restored byte-for-byte afterwards.
* Negations, numbers, constraints and technical terms are never removed. Filler removal
  works from a small, explicit allow-list of phrases that carry no instruction content.
* Every transformation is counted and reported so the user can see what changed.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

# --- Protected spans ------------------------------------------------------------
_FENCED = re.compile(r"(```|~~~)[^\n]*\n.*?\n\1[^\S\n]*(?=\n|$)", re.DOTALL)
_INLINE_CODE = re.compile(r"`[^`\n]+`")
_URL = re.compile(r"\b(?:https?://|www\.)[^\s<>\"')\]]+")
_INDENTED_CODE = re.compile(r"(?:^(?: {4}|\t)[^\n]*(?:\n|$))+", re.MULTILINE)
_PLACEHOLDER = "\u0000P{}\u0000"
_PLACEHOLDER_RE = re.compile(r"\u0000P(\d+)\u0000")

# --- Normalisation patterns -------------------------------------------------------
_INLINE_WS = re.compile(r"[ \t  -​　]+")
_TRAILING_WS = re.compile(r"[ \t]+\n")
_MANY_NEWLINES = re.compile(r"\n{3,}")
_REPEATED_PUNCT = re.compile(r"([!?,;])\1+")
_LONG_DOTS = re.compile(r"\.{4,}")
_SPACE_BEFORE_PUNCT = re.compile(r"[ \t]+([,;:!?](?:\s|$))")
_ZERO_WIDTH = re.compile(r"[​-‍﻿]")

# Consecutive duplicate words that are grammatical in English and must be kept.
_LEGIT_REPEATS = {"had", "that", "is", "do", "very", "really", "so", "no", "bye", "ha", "go", "knock", "tsk"}
_DUP_WORD = re.compile(r"\b([A-Za-z]{2,})(\s+\1\b)+", re.IGNORECASE)

# Filler expressions that carry no instruction content. Each pattern is anchored to a
# sentence start or delimited so that it cannot eat negations, numbers or constraints.
_FILLERS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"(?im)^(?:hi|hello|hey|dear)(?: there)?(?: (?:chatgpt|gemini|assistant|ai|claude|llama))?[,!.]?[ \t]*(?=\S)"), ""),
    (re.compile(r"(?i)\bI was wondering if you could\s+"), ""),
    (re.compile(r"(?i)\bI would (?:really )?(?:like|love) (?:for )?you to\s+"), ""),
    (re.compile(r"(?i)\b(?:could|can|would) you (?:please |kindly )?(?=[a-z])"), ""),
    (re.compile(r"(?i)\bplease kindly\b"), "please"),
    (re.compile(r"(?i)\bkindly\s+(?=[a-z])"), ""),
    (re.compile(r"(?i)(?<![\w-])(?:basically|actually|literally),?\s+(?=[a-z])"), ""),
    (re.compile(r"(?i)\bin order to\b"), "to"),
    (re.compile(r"(?i)\bdue to the fact that\b"), "because"),
    (re.compile(r"(?i)\bat this point in time\b"), "now"),
    (re.compile(r"(?i)\bfor all intents and purposes,?\s*"), ""),
    (re.compile(r"(?i)\s*\b(?:thanks|thank you)(?: (?:so|very) much)?(?: in advance)?[.!]*\s*$"), ""),
]


@dataclass
class CleaningResult:
    cleaned: str
    operations: dict[str, int] = field(default_factory=dict)
    protected_spans: int = 0
    chars_before: int = 0
    chars_after: int = 0

    def as_dict(self) -> dict:
        return {
            "operations": {k: v for k, v in self.operations.items() if v},
            "protected_spans": self.protected_spans,
            "chars_before": self.chars_before,
            "chars_after": self.chars_after,
        }


def protect_spans(text: str) -> tuple[str, list[str]]:
    """Replace code blocks, inline code and URLs with opaque placeholders."""
    spans: list[str] = []

    def _sub(m: re.Match[str]) -> str:
        spans.append(m.group(0))
        return _PLACEHOLDER.format(len(spans) - 1)

    for pattern in (_FENCED, _INDENTED_CODE, _INLINE_CODE, _URL):
        text = pattern.sub(_sub, text)
    return text, spans


def restore_spans(text: str, spans: list[str]) -> str:
    return _PLACEHOLDER_RE.sub(lambda m: spans[int(m.group(1))], text)


def _count_sub(pattern: re.Pattern[str], repl, text: str) -> tuple[str, int]:
    return pattern.subn(repl, text)


def _dedupe_blocks(text: str) -> tuple[str, int]:
    """Remove paragraphs / lines that are exact (whitespace-insensitive) repeats of an earlier one."""
    removed = 0
    paragraphs = text.split("\n\n")
    seen: set[str] = set()
    kept: list[str] = []
    for para in paragraphs:
        key = re.sub(r"\s+", " ", para).strip().lower()
        # Short paragraphs (e.g. "Example:" headers) may legitimately repeat.
        if key and len(key) >= 40 and key in seen:
            removed += 1
            continue
        seen.add(key)
        kept.append(para)
    text = "\n\n".join(kept)

    out_lines: list[str] = []
    prev_key = None
    for line in text.split("\n"):
        key = re.sub(r"\s+", " ", line).strip().lower()
        if key and key == prev_key and len(key) >= 10 and "\u0000" not in key:
            removed += 1
            continue
        out_lines.append(line)
        prev_key = key if key else prev_key
    return "\n".join(out_lines), removed


_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(])")


def _dedupe_sentences(text: str) -> tuple[str, int]:
    removed = 0
    out_lines = []
    for line in text.split("\n"):
        sentences = _SENTENCE_SPLIT.split(line)
        kept: list[str] = []
        for s in sentences:
            if kept and len(s) >= 12 and s.strip().lower() == kept[-1].strip().lower():
                removed += 1
                continue
            kept.append(s)
        out_lines.append(" ".join(kept))
    return "\n".join(out_lines), removed


def _dedupe_words(text: str) -> tuple[str, int]:
    count = 0

    def _sub(m: re.Match[str]) -> str:
        nonlocal count
        if m.group(1).lower() in _LEGIT_REPEATS:
            return m.group(0)
        count += 1
        return m.group(1)

    return _DUP_WORD.sub(_sub, text), count


def _capitalize_sentence_starts(text: str) -> str:
    # After removing "Could you " the sentence may start lowercase; fix only the first letter.
    return re.sub(r"(^|[.!?]\s+|\n)([a-z])", lambda m: m.group(1) + m.group(2).upper(), text)


def clean_prompt(text: str, *, remove_fillers: bool = True) -> CleaningResult:
    ops: dict[str, int] = {}
    before = len(text)

    work = text.replace("\r\n", "\n").replace("\r", "\n")
    work, n = _ZERO_WIDTH.subn("", work)
    ops["zero_width_removed"] = n

    work, spans = protect_spans(work)

    ops["whitespace_runs_collapsed"] = len(re.findall(r"[ \t\u00a0]{2,}|\t", work))
    work = _INLINE_WS.sub(" ", work)
    work, n = _TRAILING_WS.subn("\n", work)
    ops["trailing_whitespace_removed"] = n
    work, n = _MANY_NEWLINES.subn("\n\n", work)
    ops["blank_lines_collapsed"] = n

    work, n = _dedupe_blocks(work)
    ops["duplicate_blocks_removed"] = n
    work, n = _dedupe_sentences(work)
    ops["duplicate_sentences_removed"] = n
    work, n = _dedupe_words(work)
    ops["duplicate_words_removed"] = n

    work, n = _REPEATED_PUNCT.subn(r"\1", work)
    ops["repeated_punctuation_normalized"] = n
    work, n = _LONG_DOTS.subn("...", work)
    ops["repeated_punctuation_normalized"] += n
    work, n = _SPACE_BEFORE_PUNCT.subn(r"\1", work)
    ops["space_before_punctuation_removed"] = n

    if remove_fillers:
        total = 0
        for pattern, repl in _FILLERS:
            work, n = pattern.subn(repl, work)
            total += n
        ops["filler_expressions_removed"] = total
        if total:
            work = _capitalize_sentence_starts(work)
            work = _INLINE_WS.sub(" ", work)

    work = "\n".join(line.strip() if "\u0000" not in line else line.rstrip() for line in work.split("\n"))
    work = _MANY_NEWLINES.sub("\n\n", work).strip()
    cleaned = restore_spans(work, spans)

    return CleaningResult(cleaned=cleaned, operations=ops, protected_spans=len(spans),
                          chars_before=before, chars_after=len(cleaned))
