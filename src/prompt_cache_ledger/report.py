"""Report renderers."""

from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from dataclasses import asdict, is_dataclass
from typing import Any

from .models import AnalysisResult


def render_report(result: AnalysisResult, fmt: str) -> str:
    if fmt == "json":
        return render_json(result)
    if fmt == "markdown":
        return render_markdown(result)
    if fmt == "junit":
        return render_junit(result)
    raise ValueError(f"unsupported format: {fmt}")


def render_json(result: AnalysisResult) -> str:
    payload = _to_plain(result)
    payload["cache_hit_rate"] = result.cache_hit_rate
    return json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def render_markdown(result: AnalysisResult) -> str:
    lines = [
        "# Prompt Cache Ledger 报告",
        "",
        "## 摘要",
        "",
        f"- 请求数: {len(result.records)}",
        f"- Cache hit rate: {result.cache_hit_rate:.2%}",
        f"- 实际成本: ${result.cost.actual_usd:.6f}",
        f"- 无缓存成本估算: ${result.cost.uncached_usd:.6f}",
        f"- 节省: ${result.cost.saved_usd:.6f} ({result.cost.savings_rate:.2%})",
        f"- 延迟 p50 / p95: {result.latency.p50_ms:.2f} ms / {result.latency.p95_ms:.2f} ms",
        "",
        "## 缓存状态",
        "",
        "| 状态 | 数量 |",
        "| --- | ---: |",
    ]
    for status, count in sorted(result.cache_status_counts.items()):
        lines.append(f"| {status} | {count} |")

    lines.extend(["", "## 模型分布", "", "| 模型 | 数量 |", "| --- | ---: |"])
    for model, count in sorted(result.model_counts.items()):
        lines.append(f"| {model} | {count} |")

    lines.extend(["", "## 重复请求", ""])
    if result.duplicates:
        lines.extend(["| Prompt fingerprint | 请求数 | 请求 ID | 浪费估算 |", "| --- | ---: | --- | ---: |"])
        for group in result.duplicates:
            request_ids = ", ".join(group.request_ids)
            lines.append(
                f"| `{group.prompt_fingerprint}` | {group.count} | {request_ids} | "
                f"${group.estimated_wasted_usd:.6f} |"
            )
    else:
        lines.append("未发现重复请求。")

    lines.extend(["", "## 失效与污染建议", ""])
    if result.warnings:
        for warning in result.warnings:
            lines.append(f"- {warning}")
    else:
        lines.append("未发现明显失效或污染风险。")

    lines.extend(["", "## CI 预算门禁", ""])
    if result.budgets_failed:
        for failure in result.budgets_failed:
            lines.append(f"- FAIL: {failure}")
    else:
        lines.append("PASS: 所有预算阈值均通过。")
    return "\n".join(lines) + "\n"


def render_junit(result: AnalysisResult) -> str:
    failures = result.budgets_failed
    suite = ET.Element(
        "testsuite",
        {
            "name": "prompt-cache-ledger",
            "tests": str(max(1, len(failures))),
            "failures": str(len(failures)),
        },
    )
    if failures:
        for failure in failures:
            case = ET.SubElement(suite, "testcase", {"name": failure.split(" ", 1)[0]})
            failure_node = ET.SubElement(case, "failure", {"message": failure})
            failure_node.text = failure
    else:
        ET.SubElement(suite, "testcase", {"name": "budget-gates"})
    return ET.tostring(suite, encoding="unicode") + "\n"


def _to_plain(value: Any) -> Any:
    if is_dataclass(value):
        return {key: _to_plain(item) for key, item in asdict(value).items()}
    if isinstance(value, list):
        return [_to_plain(item) for item in value]
    if isinstance(value, dict):
        return {str(key): _to_plain(item) for key, item in value.items()}
    return value
