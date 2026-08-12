"""Benchmark index features and index/breadth divergence detection."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd

from market_breadth.errors import DataContractError


@dataclass(frozen=True)
class Divergence:
    direction: str
    active: bool
    strength: float
    start_date: Any = None
    duration: int = 1


def add_index_features(frame: pd.DataFrame) -> pd.DataFrame:
    """Add grouped returns, lagged prior-high flags, drawdown, and trend sign."""
    required = {"benchmark_index", "date", "close"}
    if not required.issubset(frame.columns):
        raise DataContractError(f"frame missing required columns: {sorted(required)}")
    if frame[["benchmark_index", "date"]].isna().any().any():
        raise DataContractError("index feature keys must be non-null")
    if frame.duplicated(["benchmark_index", "date"]).any():
        raise DataContractError("duplicate index feature keys: benchmark_index,date")
    if frame["date"].map(_is_numeric_date).any():
        raise DataContractError("index feature date must contain valid dates")
    parsed_dates = pd.to_datetime(frame["date"], errors="coerce")
    if parsed_dates.isna().any():
        raise DataContractError("index feature date must contain valid dates")
    try:
        close = pd.to_numeric(frame["close"], errors="raise")
    except (TypeError, ValueError) as exc:
        raise DataContractError("close must be numeric") from exc
    if close.isna().any() or not np.isfinite(close.to_numpy(dtype=float)).all():
        raise DataContractError("close must be finite and non-null")

    out = frame.sort_values(["benchmark_index", "date"]).copy()
    grouped = out.groupby("benchmark_index", sort=False)["close"]
    for window in (1, 5, 20, 60):
        out[f"return_{window}d"] = grouped.pct_change(window, fill_method=None)
    for window in (20, 60, 120):
        prior_high = grouped.transform(lambda value: value.shift(1).rolling(window).max())
        out[f"new_high_{window}d"] = out["close"].gt(prior_high)
    running_high = grouped.cummax()
    out["drawdown"] = out["close"] / running_high - 1.0
    out["trend_sign"] = np.sign(out["return_20d"])
    return out


def detect_divergence(
    *,
    index_return_20d: float | None = None,
    breadth_change_5d: float | None = None,
    breadth_change_20d: float | None = None,
    index_new_high_60d: bool = False,
    breadth_peak_gap: float = 0.0,
    index_return_percentile: float | None = None,
    breadth_change_percentile: float | None = None,
    start_date: Any = None,
    duration: int = 1,
) -> Divergence:
    """Classify opposite-signed benchmark and breadth movement.

    The 20-row breadth change is preferred when present; otherwise the 5-row
    change is used. Percentiles are expected to have been computed from prior
    observations by the caller.
    """
    if not isinstance(index_new_high_60d, (bool, np.bool_)):
        raise DataContractError("index_new_high_60d must be boolean")
    peak_gap = _finite_or_none(breadth_peak_gap)
    index_value = _finite_or_none(index_return_20d)
    breadth_5d_value = _finite_or_none(breadth_change_5d)
    breadth_value = _finite_or_none(
        breadth_change_20d if breadth_change_20d is not None else breadth_change_5d
    )
    if index_new_high_60d and peak_gap is not None and peak_gap < 0 and index_value is not None and index_value >= 0:
        direction = "index_up_breadth_down"
    elif (
        index_value is not None
        and abs(index_value) <= 0.02
        and breadth_5d_value is not None
        and breadth_5d_value >= 0.10
    ):
        direction = "index_limited_breadth_up"
    elif index_value is None or breadth_value is None:
        direction = "none"
    elif index_value > 0 and breadth_value < 0:
        direction = "index_up_breadth_down"
    elif index_value < 0 and breadth_value > 0:
        direction = "index_down_breadth_up"
    else:
        direction = "none"

    index_percentile = _finite_or_none(index_return_percentile)
    breadth_percentile = _finite_or_none(breadth_change_percentile)
    strength = (
        float(np.clip(abs(index_percentile - 0.5) + abs(breadth_percentile - 0.5), 0.0, 1.0))
        if index_percentile is not None and breadth_percentile is not None
        else 0.0
    )
    return Divergence(
        direction=direction,
        active=direction != "none",
        strength=strength,
        start_date=start_date,
        duration=max(1, int(duration)),
    )


def _finite_or_none(value: float | None) -> float | None:
    if value is None:
        return None
    try:
        result = float(value)
    except (TypeError, ValueError) as exc:
        raise DataContractError("divergence inputs must be numeric") from exc
    if not np.isfinite(result):
        raise DataContractError("divergence inputs must be finite")
    return result


def _is_numeric_date(value: object) -> bool:
    return isinstance(value, (int, float, np.integer, np.floating)) and not isinstance(value, bool)


__all__ = ["Divergence", "add_index_features", "detect_divergence"]
