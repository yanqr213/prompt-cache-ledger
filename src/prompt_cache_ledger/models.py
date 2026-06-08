"""Data models used by prompt-cache-ledger."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass(frozen=True)
class LedgerRecord:
    """Normalized request/response record from JSONL or CSV input."""

    request_id: str
    timestamp: str
    model: str
    prompt: str
    response: str = ""
    input_tokens: int = 0
    output_tokens: int = 0
    cached_input_tokens: int = 0
    latency_ms: float = 0.0
    status: str = "ok"
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class PriceConfig:
    """Per-model pricing in USD per one million tokens."""

    input_per_mtok: float
    output_per_mtok: float
    cached_input_per_mtok: float


@dataclass(frozen=True)
class CacheEvent:
    """Cache inference for a record."""

    request_id: str
    status: str
    prompt_fingerprint: str
    prefix_fingerprint: str
    reused_request_id: Optional[str]
    prefix_reused_request_id: Optional[str]
    cached_tokens: int
    estimated_reusable_tokens: int
    stale: bool
    ttl_age_seconds: Optional[float]
    pollution_flags: List[str]


@dataclass(frozen=True)
class DuplicateGroup:
    """Requests sharing the same prompt fingerprint."""

    prompt_fingerprint: str
    request_ids: List[str]
    count: int
    first_timestamp: str
    last_timestamp: str
    estimated_wasted_usd: float


@dataclass(frozen=True)
class CostSummary:
    """Estimated cost summary."""

    actual_usd: float
    uncached_usd: float
    saved_usd: float
    savings_rate: float


@dataclass(frozen=True)
class LatencySummary:
    """Latency statistics in milliseconds."""

    count: int
    min_ms: float
    max_ms: float
    mean_ms: float
    p50_ms: float
    p95_ms: float
    cached_mean_ms: float
    uncached_mean_ms: float
    estimated_saved_ms: float


@dataclass(frozen=True)
class AnalysisResult:
    """Complete analysis result."""

    records: List[LedgerRecord]
    events: List[CacheEvent]
    duplicates: List[DuplicateGroup]
    cost: CostSummary
    latency: LatencySummary
    model_counts: Dict[str, int]
    cache_status_counts: Dict[str, int]
    warnings: List[str]
    budgets_failed: List[str]

    @property
    def cache_hit_rate(self) -> float:
        if not self.events:
            return 0.0
        hit_count = sum(1 for event in self.events if event.status in {"hit", "partial_hit"})
        return hit_count / len(self.events)
