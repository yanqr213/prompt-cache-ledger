"""Input readers for JSONL and CSV logs."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any, Dict, Iterable, Iterator, Mapping

from .errors import InputError
from .fingerprint import estimate_tokens
from .models import LedgerRecord


PROMPT_FIELDS = ("prompt", "input", "messages", "request")
RESPONSE_FIELDS = ("response", "output", "completion")


def read_records(path: str) -> Iterator[LedgerRecord]:
    input_path = Path(path)
    suffix = input_path.suffix.lower()
    if suffix == ".jsonl":
        yield from read_jsonl(input_path)
    elif suffix == ".csv":
        yield from read_csv(input_path)
    else:
        raise InputError("仅支持 .jsonl 或 .csv 输入")


def read_jsonl(path: Path) -> Iterator[LedgerRecord]:
    try:
        with path.open("r", encoding="utf-8") as handle:
            for line_number, line in enumerate(handle, 1):
                stripped = line.strip()
                if not stripped:
                    continue
                try:
                    data = json.loads(stripped)
                except json.JSONDecodeError as exc:
                    raise InputError(f"{path}:{line_number} 不是合法 JSON") from exc
                yield normalize_record(data, line_number=line_number)
    except OSError as exc:
        raise InputError(f"无法读取输入文件: {path}") from exc


def read_csv(path: Path) -> Iterator[LedgerRecord]:
    try:
        with path.open("r", encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            for line_number, row in enumerate(reader, 2):
                yield normalize_record(row, line_number=line_number)
    except csv.Error as exc:
        raise InputError(f"CSV 解析失败: {path}") from exc
    except OSError as exc:
        raise InputError(f"无法读取输入文件: {path}") from exc


def normalize_record(data: Mapping[str, Any], line_number: int = 0) -> LedgerRecord:
    if not isinstance(data, Mapping):
        raise InputError(f"第 {line_number} 行必须是 object")

    prompt = _text_from_first(data, PROMPT_FIELDS)
    if not prompt:
        raise InputError(f"第 {line_number} 行缺少 prompt/input/messages 字段")
    response = _text_from_first(data, RESPONSE_FIELDS)
    request_id = str(data.get("request_id") or data.get("id") or f"line-{line_number}")
    timestamp = str(data.get("timestamp") or data.get("created_at") or "")
    model = str(data.get("model") or "unknown")
    input_tokens = _int_from(data, ("input_tokens", "prompt_tokens"), estimate_tokens(prompt))
    output_tokens = _int_from(data, ("output_tokens", "completion_tokens"), estimate_tokens(response))
    cached_input_tokens = _int_from(
        data,
        ("cached_input_tokens", "cache_read_input_tokens", "prompt_cache_hit_tokens"),
        0,
    )
    latency_ms = _float_from(data, ("latency_ms", "duration_ms", "response_ms"), 0.0)
    status = str(data.get("status") or "ok")
    known = {
        "request_id",
        "id",
        "timestamp",
        "created_at",
        "model",
        "prompt",
        "input",
        "messages",
        "request",
        "response",
        "output",
        "completion",
        "input_tokens",
        "prompt_tokens",
        "output_tokens",
        "completion_tokens",
        "cached_input_tokens",
        "cache_read_input_tokens",
        "prompt_cache_hit_tokens",
        "latency_ms",
        "duration_ms",
        "response_ms",
        "status",
    }
    metadata = {str(key): value for key, value in data.items() if key not in known}
    return LedgerRecord(
        request_id=request_id,
        timestamp=timestamp,
        model=model,
        prompt=prompt,
        response=response,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        cached_input_tokens=cached_input_tokens,
        latency_ms=latency_ms,
        status=status,
        metadata=metadata,
    )


def _text_from_first(data: Mapping[str, Any], fields: Iterable[str]) -> str:
    for field in fields:
        value = data.get(field)
        if value is None:
            continue
        if isinstance(value, str):
            return value
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    return ""


def _int_from(data: Mapping[str, Any], fields: Iterable[str], default: int) -> int:
    for field in fields:
        value = data.get(field)
        if value in (None, ""):
            continue
        try:
            return max(0, int(float(value)))
        except (TypeError, ValueError):
            return default
    return default


def _float_from(data: Mapping[str, Any], fields: Iterable[str], default: float) -> float:
    for field in fields:
        value = data.get(field)
        if value in (None, ""):
            continue
        try:
            return max(0.0, float(value))
        except (TypeError, ValueError):
            return default
    return default
