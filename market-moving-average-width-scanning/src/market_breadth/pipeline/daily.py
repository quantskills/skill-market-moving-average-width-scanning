"""Daily orchestration using the same calculation path as backfill."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pandas as pd

from market_breadth.data_adapter.gateway import MarketDataGateway
from market_breadth.models import Settings
from market_breadth.pipeline.backfill import (
    cached_result_for_date,
    fetch_and_normalize,
    slice_result_dates,
    trading_date_offset,
    trading_dates_between,
)
from market_breadth.pipeline.common import calculate_range


def run_daily(
    gateway: MarketDataGateway,
    settings: Settings,
    date: str,
    output_root: Path | None = None,
    *,
    recompute_start_date: str | None = None,
    revision_reason: str | None = None,
):
    del output_root
    if recompute_start_date is not None and not revision_reason:
        raise ValueError("revision_reason is required with recompute_start_date")
    if recompute_start_date is None:
        cached = cached_result_for_date(gateway, settings, date)
        if cached is not None:
            return slice_result_dates(cached, {date})
    warmup_rows = max(settings.ma_windows) + settings.percentile_window + max(settings.change_windows)
    calendar = gateway.trade_calendar(
        (pd.Timestamp(date) - pd.DateOffset(years=4)).strftime("%Y-%m-%d"), date
    )
    requested = trading_dates_between(calendar, date, date)
    if not requested:
        raise ValueError(f"{date} is not a completed trading day")
    start = recompute_start_date or trading_date_offset(calendar, date, -warmup_rows)
    inputs = fetch_and_normalize(gateway, start, date, settings)
    result = slice_result_dates(calculate_range(inputs, settings), {date})
    if revision_reason:
        result = replace(result, quality=result.quality.assign(revision_reason=revision_reason))
    return result


__all__ = ["run_daily"]
