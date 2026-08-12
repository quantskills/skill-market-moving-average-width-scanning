"""Causal, lagged confirmation of breadth peaks."""

from __future__ import annotations

import numpy as np
import pandas as pd


def confirm_peaks(
    values: pd.Series, lookback: int, min_drop: float
) -> pd.DataFrame:
    """Track trailing peaks and confirm them only after an observed drop."""
    if isinstance(lookback, bool) or not isinstance(lookback, int) or lookback <= 0:
        raise ValueError("lookback must be a positive integer")
    if min_drop < 0:
        raise ValueError("min_drop must be non-negative")

    rows: list[dict[str, object]] = []
    for i, current in enumerate(values):
        start = max(0, i - lookback + 1)
        local_values = values.iloc[start : i + 1].to_numpy(dtype=float)
        if np.isnan(local_values).all():
            peak_index = i
            peak_value = float("nan")
        else:
            peak_index = start + int(np.nanargmax(local_values))
            peak_value = float(values.iloc[peak_index])
        current_value = float(current)
        drop = peak_value - current_value
        rows.append(
            {
                "confirmation_index": i,
                "peak_index": peak_index,
                "peak_date": values.index[peak_index],
                "confirmation_date": values.index[i],
                "peak_value": peak_value,
                "drop_from_peak": drop,
                "confirmed": bool(peak_index < i and np.isfinite(drop) and drop >= min_drop),
            }
        )
    return pd.DataFrame(rows, index=values.index)


__all__ = ["confirm_peaks"]
