"""Core analysis engine."""

from __future__ import annotations

from collections import Counter, defaultdict
from statistics import mean
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from .config import LedgerConfig
from .fingerprint import (
    common_prefix_tokens,
    prefix_fingerprint,
    prompt_fingerprint,
)
from .models import (
    AnalysisResult,
    CacheEvent,
    CostSummary,
    DuplicateGroup,
    LatencySummary,
    LedgerRecord,
)
from .timeutils import parse_timestamp, seconds_between


def analyze_records(records: Iterable[LedgerRecord], config: Optional[LedgerConfig] = None) -> AnalysisResult:
    cfg = config or LedgerConfig()
    sorted_records = _sort_records(list(records))
    events = _infer_cache_events(sorted_records, cfg)
    duplicates = _duplicate_groups(sorted_records, cfg)
    cost = _cost_summary(sorted_records, cfg)
    latency = _latency_summary(sorted_records, events)
    model_counts = dict(Counter(record.model for record in sorted_records))
    cache_status_counts = dict(Counter(event.status for event in events))
    warnings = _warnings(sorted_records, events, duplicates, cfg)
    budgets_failed = _budget_failures(sorted_records, events, duplicates, cost, latency, cfg)
    return AnalysisResult(
        records=sorted_records,
        events=events,
        duplicates=duplicates,
        cost=cost,
        latency=latency,
        model_counts=model_counts,
        cache_status_counts=cache_status_counts,
        warnings=warnings,
        budgets_failed=budgets_failed,
    )


def _sort_records(records: List[LedgerRecord]) -> List[LedgerRecord]:
    def key(record: LedgerRecord) -> Tuple[int, str, str]:
        parsed = parse_timestamp(record.timestamp)
        return (0 if parsed else 1, parsed.isoformat() if parsed else record.timestamp, record.request_id)

    return sorted(records, key=key)


def _infer_cache_events(records: Sequence[LedgerRecord], config: LedgerConfig) -> List[CacheEvent]:
    first_by_prompt: Dict[str, LedgerRecord] = {}
    first_by_prefix: Dict[str, LedgerRecord] = {}
    prefix_counts: Counter[str] = Counter()
    events: List[CacheEvent] = []

    for record in records:
        pf = prompt_fingerprint(record.prompt)
        pxf = prefix_fingerprint(record.prompt, config.prefix_tokens)
        previous_prompt = first_by_prompt.get(pf)
        previous_prefix = first_by_prefix.get(pxf)
        stale = False
        ttl_age = None
        if previous_prefix is not None and config.ttl_seconds is not None:
            ttl_age = seconds_between(record.timestamp, previous_prefix.timestamp)
            stale = ttl_age is not None and ttl_age > config.ttl_seconds

        estimated_reusable = 0
        if previous_prefix is not None:
            estimated_reusable = min(
                record.input_tokens,
                common_prefix_tokens(previous_prefix.prompt, record.prompt),
            )

        if record.cached_input_tokens > 0:
            status = "hit" if record.cached_input_tokens >= max(1, record.input_tokens) else "partial_hit"
        elif previous_prompt is not None and not stale:
            status = "hit"
        elif previous_prefix is not None and estimated_reusable > 0 and not stale:
            status = "partial_hit"
        else:
            status = "stale_miss" if stale else "miss"

        pollution_flags = _pollution_flags(record, pxf, prefix_counts, config)
        events.append(
            CacheEvent(
                request_id=record.request_id,
                status=status,
                prompt_fingerprint=pf,
                prefix_fingerprint=pxf,
                reused_request_id=previous_prompt.request_id if previous_prompt else None,
                prefix_reused_request_id=previous_prefix.request_id if previous_prefix else None,
                cached_tokens=record.cached_input_tokens,
                estimated_reusable_tokens=estimated_reusable,
                stale=stale,
                ttl_age_seconds=ttl_age,
                pollution_flags=pollution_flags,
            )
        )

        if pf not in first_by_prompt:
            first_by_prompt[pf] = record
        if pxf not in first_by_prefix:
            first_by_prefix[pxf] = record
        prefix_counts[pxf] += 1

    return events


def _pollution_flags(
    record: LedgerRecord,
    prefix_hash: str,
    prefix_counts: Counter[str],
    config: LedgerConfig,
) -> List[str]:
    flags: List[str] = []
    if record.input_tokens >= config.pollution_token_threshold and prefix_counts[prefix_hash] == 0:
        flags.append("large_unique_prompt")
    if _looks_dynamic(record.prompt):
        flags.append("dynamic_prefix")
    return flags


def _looks_dynamic(prompt: str) -> bool:
    lowered = prompt.lower()
    dynamic_markers = ("uuid", "nonce", "timestamp", "trace_id", "session_id", "request_id")
    return any(marker in lowered for marker in dynamic_markers)


def _duplicate_groups(records: Sequence[LedgerRecord], config: LedgerConfig) -> List[DuplicateGroup]:
    grouped: Dict[str, List[LedgerRecord]] = defaultdict(list)
    for record in records:
        grouped[prompt_fingerprint(record.prompt)].append(record)

    duplicates: List[DuplicateGroup] = []
    for pf, group in grouped.items():
        if len(group) < 2:
            continue
        first = group[0]
        wasted = 0.0
        for duplicate in group[1:]:
            price = config.price_for_model(duplicate.model)
            wasted += _input_cost(duplicate.input_tokens, 0, price.input_per_mtok, price.cached_input_per_mtok)
            wasted += _token_cost(duplicate.output_tokens, price.output_per_mtok)
        duplicates.append(
            DuplicateGroup(
                prompt_fingerprint=pf,
                request_ids=[record.request_id for record in group],
                count=len(group),
                first_timestamp=first.timestamp,
                last_timestamp=group[-1].timestamp,
                estimated_wasted_usd=wasted,
            )
        )
    return sorted(duplicates, key=lambda group: (-group.count, group.first_timestamp))


def _cost_summary(records: Sequence[LedgerRecord], config: LedgerConfig) -> CostSummary:
    actual = 0.0
    uncached = 0.0
    for record in records:
        price = config.price_for_model(record.model)
        cached_tokens = min(record.cached_input_tokens, record.input_tokens)
        actual += _input_cost(
            input_tokens=record.input_tokens,
            cached_tokens=cached_tokens,
            input_per_mtok=price.input_per_mtok,
            cached_input_per_mtok=price.cached_input_per_mtok,
        )
        actual += _token_cost(record.output_tokens, price.output_per_mtok)
        uncached += _token_cost(record.input_tokens, price.input_per_mtok)
        uncached += _token_cost(record.output_tokens, price.output_per_mtok)
    saved = max(0.0, uncached - actual)
    savings_rate = saved / uncached if uncached > 0 else 0.0
    return CostSummary(actual, uncached, saved, savings_rate)


def _input_cost(
    input_tokens: int,
    cached_tokens: int,
    input_per_mtok: float,
    cached_input_per_mtok: float,
) -> float:
    cached = min(cached_tokens, input_tokens)
    fresh = max(0, input_tokens - cached)
    return _token_cost(fresh, input_per_mtok) + _token_cost(cached, cached_input_per_mtok)


def _token_cost(tokens: int, per_mtok: float) -> float:
    return tokens * per_mtok / 1_000_000.0


def _latency_summary(records: Sequence[LedgerRecord], events: Sequence[CacheEvent]) -> LatencySummary:
    values = [record.latency_ms for record in records if record.latency_ms >= 0]
    if not values:
        return LatencySummary(0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0)
    cached_ids = {event.request_id for event in events if event.status in {"hit", "partial_hit"}}
    cached_values = [record.latency_ms for record in records if record.request_id in cached_ids]
    uncached_values = [record.latency_ms for record in records if record.request_id not in cached_ids]
    cached_mean = mean(cached_values) if cached_values else 0.0
    uncached_mean = mean(uncached_values) if uncached_values else 0.0
    estimated_saved = max(0.0, uncached_mean - cached_mean) * len(cached_values)
    return LatencySummary(
        count=len(values),
        min_ms=min(values),
        max_ms=max(values),
        mean_ms=mean(values),
        p50_ms=_percentile(values, 50),
        p95_ms=_percentile(values, 95),
        cached_mean_ms=cached_mean,
        uncached_mean_ms=uncached_mean,
        estimated_saved_ms=estimated_saved,
    )


def _percentile(values: Sequence[float], percentile: int) -> float:
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    rank = (len(ordered) - 1) * percentile / 100.0
    lower = int(rank)
    upper = min(lower + 1, len(ordered) - 1)
    weight = rank - lower
    return ordered[lower] * (1.0 - weight) + ordered[upper] * weight


def _warnings(
    records: Sequence[LedgerRecord],
    events: Sequence[CacheEvent],
    duplicates: Sequence[DuplicateGroup],
    config: LedgerConfig,
) -> List[str]:
    warnings: List[str] = []
    stale_count = sum(1 for event in events if event.stale)
    pollution_count = sum(1 for event in events if event.pollution_flags)
    if stale_count:
        warnings.append(f"发现 {stale_count} 条请求超过 TTL，建议缩短复用窗口或刷新 prefix。")
    if duplicates:
        warnings.append(f"发现 {len(duplicates)} 组重复请求，建议在调用侧去重或增加幂等缓存。")
    if pollution_count:
        warnings.append(f"发现 {pollution_count} 条可能污染缓存的请求，建议将动态字段移出稳定 prefix。")
    unique_prefixes = {event.prefix_fingerprint for event in events}
    if records and len(unique_prefixes) >= config.pollution_unique_prefix_threshold:
        warnings.append("prefix 离散度较高，建议检查系统提示词中是否混入时间戳、trace id 或用户态随机字段。")
    return warnings


def _budget_failures(
    records: Sequence[LedgerRecord],
    events: Sequence[CacheEvent],
    duplicates: Sequence[DuplicateGroup],
    cost: CostSummary,
    latency: LatencySummary,
    config: LedgerConfig,
) -> List[str]:
    budgets = config.budgets
    failed: List[str] = []
    if budgets.max_actual_usd is not None and cost.actual_usd > budgets.max_actual_usd:
        failed.append(f"actual_usd {cost.actual_usd:.6f} > max_actual_usd {budgets.max_actual_usd:.6f}")
    if budgets.min_cache_hit_rate is not None:
        hit_rate = _hit_rate(events)
        if hit_rate < budgets.min_cache_hit_rate:
            failed.append(f"cache_hit_rate {hit_rate:.4f} < min_cache_hit_rate {budgets.min_cache_hit_rate:.4f}")
    if budgets.max_duplicate_rate is not None:
        duplicate_requests = sum(group.count - 1 for group in duplicates)
        duplicate_rate = duplicate_requests / len(records) if records else 0.0
        if duplicate_rate > budgets.max_duplicate_rate:
            failed.append(f"duplicate_rate {duplicate_rate:.4f} > max_duplicate_rate {budgets.max_duplicate_rate:.4f}")
    if budgets.max_stale_rate is not None:
        stale_rate = sum(1 for event in events if event.stale) / len(events) if events else 0.0
        if stale_rate > budgets.max_stale_rate:
            failed.append(f"stale_rate {stale_rate:.4f} > max_stale_rate {budgets.max_stale_rate:.4f}")
    if budgets.max_p95_latency_ms is not None and latency.p95_ms > budgets.max_p95_latency_ms:
        failed.append(f"p95_latency_ms {latency.p95_ms:.2f} > max_p95_latency_ms {budgets.max_p95_latency_ms:.2f}")
    return failed


def _hit_rate(events: Sequence[CacheEvent]) -> float:
    if not events:
        return 0.0
    hits = sum(1 for event in events if event.status in {"hit", "partial_hit"})
    return hits / len(events)
