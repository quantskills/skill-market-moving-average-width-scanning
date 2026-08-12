"""Historical breadth percentiles and trading-row change metrics."""

from __future__ import annotations

import numpy as np
import pandas as pd


def trailing_percentile(series: pd.Series, window: int) -> pd.Series:
    """Return each value's percentile among exactly the preceding observations."""
    result = pd.Series(np.nan, index=series.index, dtype=float)
    for i in range(window, len(series)):
        history = series.iloc[i - window : i].dropna()
        current = series.iloc[i]
        if len(history) == window and pd.notna(current):
            result.iloc[i] = float(history.le(current).mean())
    return result


def _grouped_trailing_percentile(
    frame: pd.DataFrame, column: str, window: int
) -> pd.Series:
    result = pd.Series(np.nan, index=frame.index, dtype=float)
    for _, group in frame.groupby(["universe", "ma_window"], sort=False):
        values = trailing_percentile(group[column], window)
        result.loc[group.index] = values.to_numpy()
    return result


def add_change_metrics(frame: pd.DataFrame, windows: tuple[int, ...]) -> pd.DataFrame:
    """Add trading-row breadth changes, slopes, and prior-only percentiles."""
    out = frame.sort_values(["universe", "ma_window", "date"]).copy()
    grouped = out.groupby(["universe", "ma_window"], sort=False)["breadth"]
    for window in windows:
        out[f"breadth_change_{window}d"] = grouped.diff(window)
    out["breadth_slope_5d"] = out["breadth_change_5d"] / 5.0
    out["breadth_percentile"] = _grouped_trailing_percentile(out, "breadth", 250)
    out["breadth_change_5d_percentile"] = _grouped_trailing_percentile(
        out, "breadth_change_5d", 250
    )
    return out


__all__ = ["add_change_metrics", "trailing_percentile"]
