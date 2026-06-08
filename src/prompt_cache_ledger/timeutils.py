"""Timestamp parsing helpers."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional


def parse_timestamp(value: str) -> Optional[datetime]:
    if not value:
        return None
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def seconds_between(newer: str, older: str) -> Optional[float]:
    newer_dt = parse_timestamp(newer)
    older_dt = parse_timestamp(older)
    if newer_dt is None or older_dt is None:
        return None
    return (newer_dt - older_dt).total_seconds()
