"""Tokenizer shared by baselines and the explainer: keeps it consistent everywhere."""

from __future__ import annotations

import re

STOPWORDS = {
    "a", "an", "the", "and", "or", "for", "with", "of", "in", "to", "at", "by",
    "on", "is", "are", "be", "as", "that", "this", "from", "you", "your", "our",
    "we", "will", "who", "their", "they", "it", "its", "into", "via", "using",
}
TOKEN_RE = re.compile(r"[a-z0-9+#.\-]{2,}")


def tokenize(text: str) -> list[str]:
    """Lowercase word tokens, punctuation-except-hyphen/plus removed, stopwords dropped."""
    raw = TOKEN_RE.findall(text.lower())
    return [t.strip(".-") for t in raw if t.strip(".-") and t.strip(".-") not in STOPWORDS]


def term_freq(tokens: list[str]) -> dict[str, int]:
    out: dict[str, int] = {}
    for t in tokens:
        out[t] = out.get(t, 0) + 1
    return out
