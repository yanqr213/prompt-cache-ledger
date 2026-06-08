import json
import tempfile
import unittest
from pathlib import Path

from prompt_cache_ledger.config import LedgerConfig, config_from_mapping, load_config
from prompt_cache_ledger.errors import ConfigError


class ConfigTests(unittest.TestCase):
    def test_default_config(self):
        config = load_config()
        self.assertIsInstance(config, LedgerConfig)
        self.assertEqual(config.prefix_tokens, 64)

    def test_model_price_override(self):
        config = config_from_mapping(
            {
                "prices": {
                    "default": {
                        "input_per_mtok": 1,
                        "output_per_mtok": 2,
                        "cached_input_per_mtok": 0.1,
                    },
                    "m": {
                        "input_per_mtok": 3,
                        "output_per_mtok": 4,
                        "cached_input_per_mtok": 0.2,
                    },
                }
            }
        )
        self.assertEqual(config.price_for_model("m").input_per_mtok, 3)
        self.assertEqual(config.price_for_model("x").output_per_mtok, 2)

    def test_load_config_from_file(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "config.json"
            path.write_text(json.dumps({"prefix_tokens": 7}), encoding="utf-8")
            self.assertEqual(load_config(str(path)).prefix_tokens, 7)

    def test_invalid_json_raises(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "config.json"
            path.write_text("{", encoding="utf-8")
            with self.assertRaises(ConfigError):
                load_config(str(path))

    def test_missing_file_raises(self):
        with self.assertRaises(ConfigError):
            load_config("missing.json")

    def test_root_must_be_object(self):
        with self.assertRaises(ConfigError):
            config_from_mapping([])  # type: ignore[arg-type]

    def test_prefix_tokens_must_be_positive(self):
        with self.assertRaises(ConfigError):
            config_from_mapping({"prefix_tokens": 0})

    def test_ttl_must_be_positive(self):
        with self.assertRaises(ConfigError):
            config_from_mapping({"ttl_seconds": 0})

    def test_prices_must_be_object(self):
        with self.assertRaises(ConfigError):
            config_from_mapping({"prices": []})

    def test_price_requires_numbers(self):
        with self.assertRaises(ConfigError):
            config_from_mapping({"prices": {"default": {"input_per_mtok": "x"}}})

    def test_budget_rate_bounds(self):
        with self.assertRaises(ConfigError):
            config_from_mapping({"budgets": {"min_cache_hit_rate": 1.2}})

    def test_budget_values(self):
        config = config_from_mapping(
            {
                "budgets": {
                    "max_actual_usd": 1,
                    "min_cache_hit_rate": 0.5,
                    "max_duplicate_rate": 0.1,
                    "max_stale_rate": 0.2,
                    "max_p95_latency_ms": 500,
                }
            }
        )
        self.assertEqual(config.budgets.max_p95_latency_ms, 500)

    def test_pollution_threshold_validation(self):
        with self.assertRaises(ConfigError):
            config_from_mapping({"pollution_token_threshold": 0})

    def test_unique_prefix_threshold_validation(self):
        with self.assertRaises(ConfigError):
            config_from_mapping({"pollution_unique_prefix_threshold": 0})


if __name__ == "__main__":
    unittest.main()
