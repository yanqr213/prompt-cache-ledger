"""Prompt fingerprint helpers."""

from __future__ import annotations

import hashlib
import re
from typing import Iterable, List


_SPACE_RE = re.compile(r"\s+")


def normalize_prompt(text: str) -> str:
    """Normalize prompt text for stable fingerprints."""

    return _SPACE_RE.sub(" ", text.strip())


def estimate_tokens(text: str) -> int:
    """Estimate token count without external dependencies.

    The estimate intentionally errs toward simplicity. If logs provide
    provider token counts, those are used by the analyzer instead.
    """

    normalized = normalize_prompt(text)
    if not normalized:
        return 0
    ascii_words = re.findall(r"[A-Za-z0-9_]+|[^\sA-Za-z0-9_]", normalized)
    return max(1, len(ascii_words))


def stable_hash(parts: Iterable[str], length: int = 16) -> str:
    hasher = hashlib.sha256()
    for part in parts:
        hasher.update(part.encode("utf-8"))
        hasher.update(b"\x00")
    return hasher.hexdigest()[:length]


def prompt_fingerprint(prompt: str, length: int = 16) -> str:
    return stable_hash([normalize_prompt(prompt)], length=length)


def prefix_text(prompt: str, prefix_tokens: int) -> str:
    """Return a token-ish prefix using whitespace and punctuation splitting."""

    normalized = normalize_prompt(prompt)
    if prefix_tokens <= 0 or not normalized:
        return ""
    pieces = re.findall(r"[A-Za-z0-9_]+|[^\sA-Za-z0-9_]", normalized)
    return " ".join(pieces[:prefix_tokens])


def prefix_fingerprint(prompt: str, prefix_tokens: int, length: int = 16) -> str:
    return stable_hash([prefix_text(prompt, prefix_tokens)], length=length)


def common_prefix_tokens(left: str, right: str) -> int:
    left_parts = _tokenish_parts(left)
    right_parts = _tokenish_parts(right)
    total = 0
    for left_part, right_part in zip(left_parts, right_parts):
        if left_part != right_part:
            break
        total += 1
    return total


def _tokenish_parts(text: str) -> List[str]:
    normalized = normalize_prompt(text)
    return re.findall(r"[A-Za-z0-9_]+|[^\sA-Za-z0-9_]", normalized)
