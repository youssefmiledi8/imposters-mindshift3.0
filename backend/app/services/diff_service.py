"""Word-level diff between two prompts, used to highlight removed content.

LLMLingua-2 is extractive, so the compressed prompt is (almost) an ordered subsequence
of the cleaned prompt's words and a word-level LCS diff is exact in practice.
"""
from __future__ import annotations

import difflib
import re

_TOKEN = re.compile(r"\s+|[^\s]+")


def word_diff(before: str, after: str, max_segments: int = 5000) -> list[dict]:
    """Return segments [{"op": "equal"|"removed"|"added", "text": str}] covering both texts."""
    a = _TOKEN.findall(before)
    b = _TOKEN.findall(after)
    a_key = [t if not t.isspace() else " " for t in a]
    b_key = [t if not t.isspace() else " " for t in b]
    sm = difflib.SequenceMatcher(a=a_key, b=b_key, autojunk=False)
    segments: list[dict] = []

    def push(op: str, text: str) -> None:
        if not text:
            return
        if segments and segments[-1]["op"] == op:
            segments[-1]["text"] += text
        else:
            segments.append({"op": op, "text": text})

    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            push("equal", "".join(a[i1:i2]))
        elif tag == "delete":
            push("removed", "".join(a[i1:i2]))
        elif tag == "insert":
            push("added", "".join(b[j1:j2]))
        else:
            push("removed", "".join(a[i1:i2]))
            push("added", "".join(b[j1:j2]))
        if len(segments) > max_segments:
            segments.append({"op": "truncated", "text": ""})
            break
    return segments
