"""Retry and request partitioning helpers for PandaData calls."""

from __future__ import annotations

from datetime import timedelta
import logging
import time
from collections.abc import Callable
from typing import TypeVar

import pandas as pd

from panda_data.exceptions import ServiceError

T = TypeVar("T")
logger = logging.getLogger(__name__)


def date_chunks(
    start_date: str, end_date: str, *, max_calendar_days: int = 1460
) -> list[tuple[str, str]]:
    """Return inclusive date ranges whose endpoint difference is bounded."""
    if max_calendar_days < 0:
        raise ValueError("max_calendar_days must be non-negative")
    start = pd.Timestamp(start_date)
    end = pd.Timestamp(end_date)
    if start > end:
        raise ValueError("start_date must not be after end_date")
    chunks: list[tuple[str, str]] = []
    current = start
    while current <= end:
        chunk_end = min(current + timedelta(days=max_calendar_days), end)
        chunks.append((current.strftime("%Y%m%d"), chunk_end.strftime("%Y%m%d")))
        current = chunk_end + timedelta(days=1)
    return chunks


def sdk_date(value: str) -> str:
    """Normalize a parseable date to the PandaData SDK format."""
    return pd.Timestamp(value).strftime("%Y%m%d")


def symbol_batches(symbols: list[str], *, batch_size: int = 200) -> list[list[str]]:
    if batch_size <= 0:
        raise ValueError("batch_size must be positive")
    ordered = sorted(set(symbols))
    return [ordered[i : i + batch_size] for i in range(0, len(ordered), batch_size)]


def _call_with_retry(
    fn: Callable[..., T], *, attempts: int = 6, base_wait: float = 1.0, **kwargs: object
) -> T:
    if attempts <= 0:
        raise ValueError("attempts must be positive")
    if base_wait < 0:
        raise ValueError("base_wait must not be negative")
    for attempt in range(attempts):
        try:
            return fn(**kwargs)
        except ServiceError as exc:
            message = str(exc)
            if "200004" in message and attempt + 1 < attempts:
                from .panda import credentials_from_env, panda_data

                username, password = credentials_from_env()
                panda_data.init_token(username=username, password=password)
                logger.warning("PandaData token expired; re-authenticating")
                continue
            if "500010" not in message or attempt + 1 == attempts:
                raise
            logger.warning("PandaData rate limit; retrying attempt %d", attempt + 2)
        except (TimeoutError, ConnectionError, OSError):
            if attempt + 1 == attempts:
                raise
            logger.warning("PandaData network error; retrying attempt %d", attempt + 2)
        time.sleep(min(base_wait * 2**attempt, 30.0))
    raise AssertionError("retry loop must return or raise")


__all__ = ["_call_with_retry", "date_chunks", "sdk_date", "symbol_batches"]
