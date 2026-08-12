"""Benchmark index features and index/breadth divergence detection."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd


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
        raise ValueError(f"frame missing required columns: {sorted(required)}")
    if frame.duplicated(["benchmark_index", "date"]).any():
        raise ValueError("duplicate index feature keys: benchmark_index,date")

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
    index_value = _finite_or_none(index_return_20d)
    breadth_value = _finite_or_none(
        breadth_change_20d if breadth_change_20d is not None else breadth_change_5d
    )
    if index_value is None or breadth_value is None:
        direction = "none"
    elif index_value > 0 and breadth_value < 0:
        direction = "index_up_breadth_down"
    elif index_value < 0 and breadth_value > 0:
        direction = "index_down_breadth_up"
    else:
        direction = "none"

    distances = [
        abs(value - 0.5)
        for value in (index_return_percentile, breadth_change_percentile)
        if value is not None and np.isfinite(value)
    ]
    strength = float(np.clip(sum(distances), 0.0, 1.0)) if distances else 0.0
    return Divergence(
        direction=direction,
        active=direction != "none",
        strength=strength,
        start_date=start_date,
        duration=max(1, int(duration)),
    )


def _finite_or_none(value: float | None) -> float | None:
    if value is None or not np.isfinite(value):
        return None
    return float(value)


__all__ = ["Divergence", "add_index_features", "detect_divergence"]
