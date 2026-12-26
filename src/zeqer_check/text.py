"""Small text helpers for comparing titles, with no dependencies."""

from __future__ import annotations

import html
import re
import unicodedata

_WORD = re.compile(r"[a-z0-9]+")
_STOP = frozenset(
    ["a", "an", "the", "of", "in", "on", "at", "to", "for", "and", "or", "but", "with", "by", "from", "as", "is", "are", "was", "were", "be", "been", "being", "that", "this", "these", "those", "it", "its", "their", "they", "them", "we", "our", "you", "your", "which", "who", "what", "when", "where", "how", "than", "then", "so", "such", "not", "no", "into", "over", "under", "via"]
)


def fold(text: str) -> str:
    """Lowercase, accents removed, HTML entities decoded."""
    text = unicodedata.normalize("NFKD", html.unescape(text))
    return "".join(c for c in text if not unicodedata.combining(c)).lower()


def words(text: str) -> list[str]:
    return [w for w in _WORD.findall(fold(text)) if w not in _STOP]


def title_similarity(a: str, b: str) -> float:
    """How alike two titles are, from 0 to 1: shared words over the longer title's words."""
    wa, wb = set(words(a)), set(words(b))
    if not wa or not wb:
        return 0.0
    return len(wa & wb) / max(len(wa), len(wb))

