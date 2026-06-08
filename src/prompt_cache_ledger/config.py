"""Configuration loading and validation."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Mapping, Optional

from .errors import ConfigError
from .models import PriceConfig


@dataclass(frozen=True)
class BudgetConfig:
    max_actual_usd: Optional[float] = None
    min_cache_hit_rate: Optional[float] = None
    max_duplicate_rate: Optional[float] = None
    max_stale_rate: Optional[float] = None
    max_p95_latency_ms: Optional[float] = None


@dataclass(frozen=True)
class LedgerConfig:
    prefix_tokens: int = 64
    ttl_seconds: Optional[int] = None
    pollution_token_threshold: int = 4096
    pollution_unique_prefix_threshold: int = 20
    default_prices: PriceConfig = field(
        default_factory=lambda: PriceConfig(
            input_per_mtok=3.0,
            output_per_mtok=15.0,
            cached_input_per_mtok=0.3,
        )
    )
    model_prices: Dict[str, PriceConfig] = field(default_factory=dict)
    budgets: BudgetConfig = field(default_factory=BudgetConfig)

    def price_for_model(self, model: str) -> PriceConfig:
        return self.model_prices.get(model, self.default_prices)


def load_config(path: Optional[str] = None) -> LedgerConfig:
    if path is None:
        return LedgerConfig()
    config_path = Path(path)
    try:
        data = json.loads(config_path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise ConfigError(f"无法读取配置文件: {config_path}") from exc
    except json.JSONDecodeError as exc:
        raise ConfigError(f"配置文件不是合法 JSON: {config_path}") from exc
    return config_from_mapping(data)


def config_from_mapping(data: Mapping[str, Any]) -> LedgerConfig:
    if not isinstance(data, Mapping):
        raise ConfigError("配置根节点必须是 JSON object")

    prefix_tokens = _int_value(data, "prefix_tokens", 64, minimum=1)
    ttl_seconds = _optional_int_value(data, "ttl_seconds", minimum=1)
    pollution_token_threshold = _int_value(data, "pollution_token_threshold", 4096, minimum=1)
    pollution_unique_prefix_threshold = _int_value(
        data, "pollution_unique_prefix_threshold", 20, minimum=1
    )

    prices = data.get("prices", {})
    if prices is None:
        prices = {}
    if not isinstance(prices, Mapping):
        raise ConfigError("prices 必须是 object")
    default_prices = _price_config(prices.get("default", {}), "prices.default")
    model_prices = {
        model: _price_config(value, f"prices.{model}")
        for model, value in prices.items()
        if model != "default"
    }

    budgets = _budget_config(data.get("budgets", {}))
    return LedgerConfig(
        prefix_tokens=prefix_tokens,
        ttl_seconds=ttl_seconds,
        pollution_token_threshold=pollution_token_threshold,
        pollution_unique_prefix_threshold=pollution_unique_prefix_threshold,
        default_prices=default_prices,
        model_prices=model_prices,
        budgets=budgets,
    )


def _price_config(value: Any, path: str) -> PriceConfig:
    if value in ({}, None):
        return PriceConfig(3.0, 15.0, 0.3)
    if not isinstance(value, Mapping):
        raise ConfigError(f"{path} 必须是 object")
    return PriceConfig(
        input_per_mtok=_float_value(value, "input_per_mtok", path, minimum=0.0),
        output_per_mtok=_float_value(value, "output_per_mtok", path, minimum=0.0),
        cached_input_per_mtok=_float_value(value, "cached_input_per_mtok", path, minimum=0.0),
    )


def _budget_config(value: Any) -> BudgetConfig:
    if value in ({}, None):
        return BudgetConfig()
    if not isinstance(value, Mapping):
        raise ConfigError("budgets 必须是 object")
    return BudgetConfig(
        max_actual_usd=_optional_float(value, "max_actual_usd", "budgets", minimum=0.0),
        min_cache_hit_rate=_optional_float(value, "min_cache_hit_rate", "budgets", minimum=0.0, maximum=1.0),
        max_duplicate_rate=_optional_float(value, "max_duplicate_rate", "budgets", minimum=0.0, maximum=1.0),
        max_stale_rate=_optional_float(value, "max_stale_rate", "budgets", minimum=0.0, maximum=1.0),
        max_p95_latency_ms=_optional_float(value, "max_p95_latency_ms", "budgets", minimum=0.0),
    )


def _int_value(data: Mapping[str, Any], key: str, default: int, minimum: int) -> int:
    value = data.get(key, default)
    if not isinstance(value, int) or value < minimum:
        raise ConfigError(f"{key} 必须是 >= {minimum} 的整数")
    return value


def _optional_int_value(data: Mapping[str, Any], key: str, minimum: int) -> Optional[int]:
    value = data.get(key)
    if value is None:
        return None
    if not isinstance(value, int) or value < minimum:
        raise ConfigError(f"{key} 必须是 >= {minimum} 的整数")
    return value


def _float_value(data: Mapping[str, Any], key: str, path: str, minimum: float) -> float:
    value = data.get(key)
    if not isinstance(value, (int, float)) or value < minimum:
        raise ConfigError(f"{path}.{key} 必须是 >= {minimum} 的数字")
    return float(value)


def _optional_float(
    data: Mapping[str, Any],
    key: str,
    path: str,
    minimum: float,
    maximum: Optional[float] = None,
) -> Optional[float]:
    value = data.get(key)
    if value is None:
        return None
    if not isinstance(value, (int, float)) or value < minimum:
        raise ConfigError(f"{path}.{key} 必须是 >= {minimum} 的数字")
    number = float(value)
    if maximum is not None and number > maximum:
        raise ConfigError(f"{path}.{key} 必须是 <= {maximum} 的数字")
    return number
