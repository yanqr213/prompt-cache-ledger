import unittest

from prompt_cache_ledger.analysis import analyze_records
from prompt_cache_ledger.config import BudgetConfig, LedgerConfig
from prompt_cache_ledger.models import LedgerRecord, PriceConfig


def rec(
    request_id,
    timestamp,
    prompt,
    cached=0,
    latency=100.0,
    model="m",
    input_tokens=10,
    output_tokens=5,
):
    return LedgerRecord(
        request_id=request_id,
        timestamp=timestamp,
        model=model,
        prompt=prompt,
        response="ok",
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        cached_input_tokens=cached,
        latency_ms=latency,
    )


class AnalysisTests(unittest.TestCase):
    def config(self, **kwargs):
        base = {
            "prefix_tokens": 3,
            "ttl_seconds": None,
            "pollution_token_threshold": 50,
            "pollution_unique_prefix_threshold": 99,
            "default_prices": PriceConfig(10.0, 20.0, 1.0),
            "model_prices": {},
            "budgets": BudgetConfig(),
        }
        base.update(kwargs)
        return LedgerConfig(**base)

    def test_empty_analysis(self):
        result = analyze_records([], self.config())
        self.assertEqual(result.cache_hit_rate, 0)
        self.assertEqual(result.latency.count, 0)

    def test_sort_records_by_timestamp(self):
        result = analyze_records(
            [
                rec("b", "2026-06-08T01:01:00Z", "b"),
                rec("a", "2026-06-08T01:00:00Z", "a"),
            ],
            self.config(),
        )
        self.assertEqual([r.request_id for r in result.records], ["a", "b"])

    def test_exact_duplicate_infers_hit(self):
        result = analyze_records(
            [
                rec("a", "2026-06-08T01:00:00Z", "same prompt"),
                rec("b", "2026-06-08T01:01:00Z", "same prompt"),
            ],
            self.config(),
        )
        self.assertEqual(result.events[1].status, "hit")

    def test_provider_cached_tokens_hit(self):
        result = analyze_records([rec("a", "2026-06-08T01:00:00Z", "p", cached=10)], self.config())
        self.assertEqual(result.events[0].status, "hit")

    def test_provider_cached_tokens_partial_hit(self):
        result = analyze_records([rec("a", "2026-06-08T01:00:00Z", "p", cached=4)], self.config())
        self.assertEqual(result.events[0].status, "partial_hit")

    def test_prefix_reuse_partial_hit(self):
        result = analyze_records(
            [
                rec("a", "2026-06-08T01:00:00Z", "one two three x"),
                rec("b", "2026-06-08T01:01:00Z", "one two three y"),
            ],
            self.config(),
        )
        self.assertEqual(result.events[1].status, "partial_hit")
        self.assertEqual(result.events[1].estimated_reusable_tokens, 3)

    def test_miss_without_reuse(self):
        result = analyze_records(
            [
                rec("a", "2026-06-08T01:00:00Z", "one two three"),
                rec("b", "2026-06-08T01:01:00Z", "four five six"),
            ],
            self.config(),
        )
        self.assertEqual(result.events[1].status, "miss")

    def test_stale_miss_with_ttl(self):
        result = analyze_records(
            [
                rec("a", "2026-06-08T01:00:00Z", "one two three x"),
                rec("b", "2026-06-08T02:00:00Z", "one two three y"),
            ],
            self.config(ttl_seconds=10),
        )
        self.assertEqual(result.events[1].status, "stale_miss")
        self.assertTrue(result.events[1].stale)

    def test_ttl_age_recorded(self):
        result = analyze_records(
            [
                rec("a", "2026-06-08T01:00:00Z", "one two three x"),
                rec("b", "2026-06-08T01:00:05Z", "one two three y"),
            ],
            self.config(ttl_seconds=10),
        )
        self.assertEqual(result.events[1].ttl_age_seconds, 5)

    def test_duplicate_groups(self):
        result = analyze_records(
            [
                rec("a", "2026-06-08T01:00:00Z", "same"),
                rec("b", "2026-06-08T01:01:00Z", "same"),
                rec("c", "2026-06-08T01:02:00Z", "other"),
            ],
            self.config(),
        )
        self.assertEqual(len(result.duplicates), 1)
        self.assertEqual(result.duplicates[0].request_ids, ["a", "b"])

    def test_cost_summary_uses_cached_price(self):
        result = analyze_records([rec("a", "2026-06-08T01:00:00Z", "p", cached=5)], self.config())
        self.assertGreater(result.cost.uncached_usd, result.cost.actual_usd)

    def test_cost_summary_no_negative_savings(self):
        cfg = self.config(default_prices=PriceConfig(1.0, 1.0, 2.0))
        result = analyze_records([rec("a", "2026-06-08T01:00:00Z", "p", cached=10)], cfg)
        self.assertEqual(result.cost.saved_usd, 0)

    def test_latency_summary(self):
        result = analyze_records(
            [
                rec("a", "2026-06-08T01:00:00Z", "a", latency=100),
                rec("b", "2026-06-08T01:01:00Z", "a", latency=50),
                rec("c", "2026-06-08T01:02:00Z", "c", latency=200),
            ],
            self.config(),
        )
        self.assertEqual(result.latency.min_ms, 50)
        self.assertEqual(result.latency.max_ms, 200)

    def test_latency_p50(self):
        result = analyze_records(
            [
                rec("a", "2026-06-08T01:00:00Z", "a", latency=100),
                rec("b", "2026-06-08T01:01:00Z", "b", latency=200),
            ],
            self.config(),
        )
        self.assertEqual(result.latency.p50_ms, 150)

    def test_cache_status_counts(self):
        result = analyze_records(
            [
                rec("a", "2026-06-08T01:00:00Z", "a"),
                rec("b", "2026-06-08T01:01:00Z", "a"),
            ],
            self.config(),
        )
        self.assertEqual(result.cache_status_counts["miss"], 1)
        self.assertEqual(result.cache_status_counts["hit"], 1)

    def test_model_counts(self):
        result = analyze_records(
            [
                rec("a", "2026-06-08T01:00:00Z", "a", model="x"),
                rec("b", "2026-06-08T01:01:00Z", "b", model="y"),
            ],
            self.config(),
        )
        self.assertEqual(result.model_counts["x"], 1)
        self.assertEqual(result.model_counts["y"], 1)

    def test_dynamic_prefix_pollution(self):
        result = analyze_records(
            [rec("a", "2026-06-08T01:00:00Z", "timestamp: now request_id: 1")],
            self.config(),
        )
        self.assertIn("dynamic_prefix", result.events[0].pollution_flags)

    def test_large_unique_prompt_pollution(self):
        result = analyze_records(
            [rec("a", "2026-06-08T01:00:00Z", "long prompt", input_tokens=99)],
            self.config(pollution_token_threshold=50),
        )
        self.assertIn("large_unique_prompt", result.events[0].pollution_flags)

    def test_warnings_for_duplicates(self):
        result = analyze_records(
            [
                rec("a", "2026-06-08T01:00:00Z", "same"),
                rec("b", "2026-06-08T01:01:00Z", "same"),
            ],
            self.config(),
        )
        self.assertTrue(any("重复请求" in warning for warning in result.warnings))

    def test_warnings_for_stale(self):
        result = analyze_records(
            [
                rec("a", "2026-06-08T01:00:00Z", "one two three x"),
                rec("b", "2026-06-08T02:00:00Z", "one two three y"),
            ],
            self.config(ttl_seconds=10),
        )
        self.assertTrue(any("TTL" in warning for warning in result.warnings))

    def test_budget_max_actual_usd(self):
        result = analyze_records(
            [rec("a", "2026-06-08T01:00:00Z", "p")],
            self.config(budgets=BudgetConfig(max_actual_usd=0.0)),
        )
        self.assertTrue(result.budgets_failed)

    def test_budget_min_cache_hit_rate(self):
        result = analyze_records(
            [rec("a", "2026-06-08T01:00:00Z", "p")],
            self.config(budgets=BudgetConfig(min_cache_hit_rate=1.0)),
        )
        self.assertTrue(any("cache_hit_rate" in failure for failure in result.budgets_failed))

    def test_budget_duplicate_rate(self):
        result = analyze_records(
            [
                rec("a", "2026-06-08T01:00:00Z", "same"),
                rec("b", "2026-06-08T01:01:00Z", "same"),
            ],
            self.config(budgets=BudgetConfig(max_duplicate_rate=0.1)),
        )
        self.assertTrue(any("duplicate_rate" in failure for failure in result.budgets_failed))

    def test_budget_stale_rate(self):
        result = analyze_records(
            [
                rec("a", "2026-06-08T01:00:00Z", "one two three x"),
                rec("b", "2026-06-08T02:00:00Z", "one two three y"),
            ],
            self.config(ttl_seconds=10, budgets=BudgetConfig(max_stale_rate=0.1)),
        )
        self.assertTrue(any("stale_rate" in failure for failure in result.budgets_failed))

    def test_budget_latency(self):
        result = analyze_records(
            [rec("a", "2026-06-08T01:00:00Z", "p", latency=500)],
            self.config(budgets=BudgetConfig(max_p95_latency_ms=100)),
        )
        self.assertTrue(any("p95_latency" in failure for failure in result.budgets_failed))


if __name__ == "__main__":
    unittest.main()
