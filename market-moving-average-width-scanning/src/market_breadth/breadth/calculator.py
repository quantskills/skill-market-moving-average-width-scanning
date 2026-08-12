"""Security moving averages and point-in-time breadth aggregation."""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np
import pandas as pd

from market_breadth.errors import DataContractError


def _validate_windows(windows: Sequence[int]) -> tuple[int, ...]:
    normalized = tuple(windows)
    if not normalized or any(
        not isinstance(window, int) or isinstance(window, bool) or window <= 0
        for window in normalized
    ):
        raise ValueError("windows must contain positive integers")
    if len(set(normalized)) != len(normalized):
        raise ValueError("windows must be unique")
    return normalized


def _reject_null_keys(frame: pd.DataFrame, keys: Sequence[str], label: str) -> None:
    if frame[list(keys)].isna().any().any():
        raise DataContractError(f"null {label} keys: {','.join(keys)}")


def _validate_boolean_column(values: pd.Series, label: str) -> None:
    if values.isna().any() or not values.map(
        lambda value: isinstance(value, (bool, np.bool_))
    ).all():
        raise DataContractError(f"{label} must be non-null booleans")


def compute_security_mas(prices: pd.DataFrame, windows: Sequence[int]) -> pd.DataFrame:
    """Compute trailing simple moving averages for each security."""
    required = {"date", "symbol", "close"}
    if not isinstance(prices, pd.DataFrame) or not required.issubset(prices.columns):
        raise DataContractError(f"prices missing required columns: {sorted(required)}")
    windows = _validate_windows(windows)
    out = prices[["date", "symbol", "close"]].copy()
    _reject_null_keys(out, ("date", "symbol"), "price")
    if out.duplicated(["date", "symbol"]).any():
        raise DataContractError("duplicate price keys: date,symbol")
    if out["close"].map(lambda value: isinstance(value, (bool, np.bool_))).any():
        raise DataContractError("close must be numeric")
    try:
        out["close"] = pd.to_numeric(out["close"], errors="raise")
    except (TypeError, ValueError) as exc:
        raise DataContractError("close must be numeric") from exc
    if out["close"].isna().any() or out["close"].le(0).any():
        raise DataContractError("close must be positive")

    out = out.sort_values(["symbol", "date"], kind="mergesort").reset_index(drop=True)
    for window in windows:
        ma_col = f"ma{window}"
        out[ma_col] = out.groupby("symbol", sort=False)["close"].transform(
            lambda values: values.rolling(window, min_periods=window).mean()
        )
        above_col = f"above_ma{window}"
        out[above_col] = out["close"].gt(out[ma_col]).astype("boolean")
        out.loc[out[ma_col].isna(), above_col] = pd.NA
    return out


def aggregate_breadth(
    membership: pd.DataFrame,
    security_mas: pd.DataFrame,
    windows: Sequence[int],
) -> pd.DataFrame:
    """Aggregate included point-in-time members into breadth facts."""
    required_membership = {"date", "universe", "symbol", "included"}
    if not isinstance(membership, pd.DataFrame) or not required_membership.issubset(
        membership.columns
    ):
        raise DataContractError(
            f"membership missing required columns: {sorted(required_membership)}"
        )
    if not isinstance(security_mas, pd.DataFrame) or not {"date", "symbol"}.issubset(
        security_mas.columns
    ):
        raise DataContractError("security_mas missing required columns: ['date', 'symbol']")
    windows = _validate_windows(windows)
    _reject_null_keys(membership, ("date", "universe", "symbol"), "membership")
    _validate_boolean_column(membership["included"], "included")
    _reject_null_keys(security_mas, ("date", "symbol"), "security MA")
    included = membership.loc[membership["included"].eq(True)].copy()
    if included.duplicated(["date", "universe", "symbol"]).any():
        raise DataContractError("duplicate included membership keys: date,universe,symbol")
    if security_mas.duplicated(["date", "symbol"]).any():
        raise DataContractError("duplicate security MA keys: date,symbol")
    joined = included.merge(
        security_mas,
        on=["date", "symbol"],
        how="left",
        validate="many_to_one",
    )

    rows = []
    for (date, universe), group in joined.groupby(["date", "universe"], sort=True):
        eligible_count = len(group)
        for window in windows:
            ma_col = f"ma{window}"
            above_col = f"above_ma{window}"
            if ma_col not in group or above_col not in group:
                raise DataContractError(f"security_mas missing columns for window {window}")
            calculable = group[ma_col].notna()
            calculable_count = int(calculable.sum())
            above_ma_count = int(group.loc[calculable, above_col].eq(True).sum())
            rows.append(
                {
                    "date": date,
                    "universe": universe,
                    "ma_window": window,
                    "eligible_count": eligible_count,
                    "calculable_count": calculable_count,
                    "above_ma_count": above_ma_count,
                    "breadth": (
                        above_ma_count / calculable_count if calculable_count else pd.NA
                    ),
                    "coverage": calculable_count / eligible_count,
                    "quality_flag": (
                        None if calculable_count else "no_calculable_members"
                    ),
                }
            )

    columns = [
        "date", "universe", "ma_window", "eligible_count", "calculable_count",
        "above_ma_count", "breadth", "coverage", "quality_flag",
    ]
    result = pd.DataFrame(rows, columns=columns)
    if not result.empty:
        if not (result["above_ma_count"] <= result["calculable_count"]).all():
            raise DataContractError("breadth invariant violated: above_ma_count")
        if not (result["calculable_count"] <= result["eligible_count"]).all():
            raise DataContractError("breadth invariant violated: calculable_count")
        if not result["breadth"].dropna().between(0, 1).all():
            raise DataContractError("breadth invariant violated: breadth")
        if not result["coverage"].between(0, 1).all():
            raise DataContractError("breadth invariant violated: coverage")
    return result


__all__ = ["aggregate_breadth", "compute_security_mas"]
