"""Batch orchestration around the shared pure calculation pipeline."""

from __future__ import annotations

from datetime import date as date_type
from pathlib import Path

import pandas as pd

from market_breadth.data_adapter.benchmarks import resolve_benchmark_symbols
from market_breadth.data_adapter.gateway import MarketDataGateway
from market_breadth.models import Settings
from market_breadth.pipeline.common import (
    NormalizedInputs,
    PipelineResult,
    calculate_range,
)


_RESULT_CACHE: dict[tuple[int, int], list[PipelineResult]] = {}


def trading_dates_between(calendar: pd.DataFrame, start_date: str, end_date: str) -> list[str]:
    dates = pd.to_datetime(calendar["date"], errors="raise").dt.strftime("%Y-%m-%d")
    return sorted(dates.loc[dates.between(start_date, end_date)].unique().tolist())


def trading_date_offset(calendar: pd.DataFrame, requested_date: str, rows: int) -> str:
    dates = sorted(pd.to_datetime(calendar["date"], errors="raise").dt.strftime("%Y-%m-%d").unique())
    position = dates.index(requested_date)
    return dates[max(0, position + rows)]


def fetch_and_normalize(
    gateway: MarketDataGateway, start_date: str, end_date: str, settings: Settings,
) -> NormalizedInputs:
    calendar = gateway.trade_calendar(start_date, end_date)
    dates = trading_dates_between(calendar, start_date, end_date)
    trade_lists = {date: gateway.trade_list(date) for date in dates}
    symbols = sorted({str(symbol) for frame in trade_lists.values() for symbol in frame["symbol"]})
    stock_detail = gateway.stock_detail(symbols)
    index_detail = gateway.index_detail()
    benchmark_symbols = resolve_benchmark_symbols(index_detail, settings.benchmark_names)
    index_weights = {
        universe: gateway.index_weights(symbol, start_date, end_date)
        for universe, symbol in benchmark_symbols.items()
        if universe != "all_a"
    }
    index_daily = gateway.index_daily(list(benchmark_symbols.values()), start_date, end_date)
    stock_daily = gateway.stock_daily(symbols, start_date, end_date)
    return NormalizedInputs(
        calendar=calendar,
        trade_lists=trade_lists,
        stock_daily=stock_daily,
        stock_detail=stock_detail,
        index_detail=index_detail,
        index_weights=index_weights,
        index_daily=index_daily,
    )


def slice_result_dates(result: PipelineResult, dates: set[str]) -> PipelineResult:
    def sliced(frame: pd.DataFrame) -> pd.DataFrame:
        if "date" not in frame:
            return frame.copy()
        values = pd.to_datetime(frame["date"], errors="coerce").dt.strftime("%Y-%m-%d")
        return frame.loc[values.isin(dates)].reset_index(drop=True)

    return PipelineResult(
        sliced(result.universe_membership), sliced(result.breadth),
        sliced(result.derived_indicators), sliced(result.market_states),
        sliced(result.index_comparison), sliced(result.pairwise_spreads),
        {date: result.daily_payloads[date] for date in sorted(dates) if date in result.daily_payloads},
        sliced(result.quality),
    )


def run_backfill(
    gateway: MarketDataGateway,
    settings: Settings,
    start_date: str | None = None,
    end_date: str | None = None,
    output_root: Path | None = None,
) -> PipelineResult:
    del output_root
    if start_date is None or end_date is None:
        end_date = end_date or date_type.today().isoformat()
        start_date = start_date or (pd.Timestamp(end_date) - pd.DateOffset(years=3)).strftime("%Y-%m-%d")
    warmup_rows = max(settings.ma_windows) + settings.percentile_window + max(settings.change_windows)
    calendar = gateway.trade_calendar(
        (pd.Timestamp(start_date) - pd.DateOffset(years=4)).strftime("%Y-%m-%d"), end_date
    )
    requested_dates = trading_dates_between(calendar, start_date, end_date)
    if not requested_dates:
        raise ValueError("requested range contains no trading dates")
    fetch_start = trading_date_offset(calendar, requested_dates[0], -warmup_rows)
    inputs = fetch_and_normalize(gateway, fetch_start, requested_dates[-1], settings)
    full_result = calculate_range(inputs, settings)
    _RESULT_CACHE.setdefault((id(gateway), id(settings)), []).append(full_result)
    return slice_result_dates(full_result, set(requested_dates))


def cached_result_for_date(gateway: MarketDataGateway, settings: Settings, date: str) -> PipelineResult | None:
    for result in reversed(_RESULT_CACHE.get((id(gateway), id(settings)), [])):
        if date in set(pd.to_datetime(result.breadth["date"]).dt.strftime("%Y-%m-%d")):
            return result
    return None


__all__ = ["cached_result_for_date", "fetch_and_normalize", "run_backfill", "slice_result_dates", "trading_date_offset", "trading_dates_between"]
