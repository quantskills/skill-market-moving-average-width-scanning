"""Point-in-time stock and index universe membership builders."""

from __future__ import annotations

import re
import warnings
from collections.abc import Mapping
from numbers import Number

import pandas as pd

from market_breadth.errors import DataContractError


MEMBERSHIP_COLUMNS = [
    "date",
    "universe",
    "symbol",
    "included",
    "exclusion_reason",
    "source",
    "snapshot_date",
]
INDEX_UNIVERSES = frozenset({"hs300", "zz500", "chinext", "star50"})


def _as_iso(values: pd.Series, label: str, *, allow_null: bool = False) -> pd.Series:
    non_null = values.loc[values.notna()]
    if non_null.map(lambda value: isinstance(value, Number) and not isinstance(value, bool)).any():
        raise DataContractError(f"{label} must contain valid dates")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", FutureWarning)
            parsed = pd.to_datetime(values, errors="coerce", format="mixed")
    except (TypeError, ValueError) as exc:
        raise DataContractError(f"{label} must contain valid dates") from exc
    invalid = parsed.isna() if not allow_null else parsed.isna() & values.notna()
    if invalid.any():
        raise DataContractError(f"{label} must contain valid dates")
    if isinstance(parsed.dtype, pd.DatetimeTZDtype) or parsed.dtype == object:
        aware = parsed.loc[parsed.notna()].map(
            lambda value: getattr(value, "tzinfo", None) is not None
        )
        if aware.any():
            raise DataContractError(f"{label} must contain valid dates")
    try:
        return parsed.dt.strftime("%Y-%m-%d")
    except (AttributeError, TypeError, ValueError) as exc:
        raise DataContractError(f"{label} must contain valid dates") from exc


def _validated_date_column(frame: pd.DataFrame, label: str) -> pd.Series:
    return _as_iso(frame["date"], f"{label} date")


def _active_as_of(details: pd.DataFrame, date: str) -> pd.Series:
    listed = details["list_date"].le(date)
    not_delisted = details["delist_date"].isna() | details["delist_date"].gt(date)
    return listed & not_delisted


def _risk_warning(name: object) -> bool:
    normalized = re.sub(r"[\s　]+", "", str(name or "")).upper()
    return (
        normalized.startswith("ST")
        or normalized.startswith("*ST")
        or "风险警示" in normalized
        or "退市整理" in normalized
    )


def _exclusion_reason(row: pd.Series, min_listing_days: int) -> str:
    if not row["in_trade_list"]:
        return "not_trade_listed"
    if not row["active_as_of"]:
        return "not_active_as_of"
    if row["risk_warning"]:
        return "risk_warning"
    if row["trade_status"] != 1:
        return "suspended"
    if row["listing_trading_days"] < min_listing_days:
        return "listing_age"
    return ""


def build_all_a_membership(
    date: str,
    trade_list: pd.DataFrame,
    daily: pd.DataFrame,
    details: pd.DataFrame,
    trading_days: pd.DataFrame,
    min_listing_days: int,
) -> pd.DataFrame:
    """Build auditable all-A eligibility for one analysis date."""
    required = {
        "trade_list": {"date", "symbol"},
        "daily": {"date", "symbol", "trade_status", "name"},
        "details": {"symbol", "list_date", "delist_date", "name"},
        "trading_days": {"date"},
    }
    frames = {"trade_list": trade_list, "daily": daily, "details": details, "trading_days": trading_days}
    for label, frame in frames.items():
        if not isinstance(frame, pd.DataFrame) or not required[label].issubset(frame.columns):
            raise DataContractError(f"{label} missing required columns: {sorted(required[label])}")

    analysis_date = _as_iso(pd.Series([date]), "analysis date").iloc[0]
    trade_list_dates = _validated_date_column(trade_list, "trade_list")
    daily_dates = _validated_date_column(daily, "daily")
    detail = details.copy()
    detail["list_date"] = _as_iso(detail["list_date"], "details list_date", allow_null=True)
    detail["delist_date"] = _as_iso(detail["delist_date"], "details delist_date", allow_null=True)
    detail["active_as_of"] = _active_as_of(detail, analysis_date)

    listed_days = _as_iso(trading_days["date"], "trading_days date")
    day_count = detail["list_date"].map(
        lambda listed: int(((listed_days >= listed) & (listed_days <= analysis_date)).sum())
        if pd.notna(listed) else 0
    )

    listed = trade_list.copy()
    listed = listed.loc[trade_list_dates.eq(analysis_date)]
    trade_symbols = set(listed["symbol"].astype(str))

    status = daily.copy()
    status = status.loc[daily_dates.eq(analysis_date)]
    status = status.drop_duplicates("symbol", keep="last").set_index("symbol")

    rows = []
    for _, stock in detail.sort_values("symbol").iterrows():
        symbol = str(stock["symbol"])
        daily_row = status.loc[symbol] if symbol in status.index else pd.Series(dtype=object)
        row = stock.copy()
        row["symbol"] = symbol
        row["in_trade_list"] = symbol in trade_symbols
        row["trade_status"] = daily_row.get("trade_status", 0)
        row["name"] = daily_row.get("name", stock["name"])
        row["risk_warning"] = _risk_warning(row["name"])
        row["listing_trading_days"] = day_count.loc[stock.name]
        row["exclusion_reason"] = _exclusion_reason(row, min_listing_days)
        rows.append(row)

    out = pd.DataFrame(rows)
    out["date"] = analysis_date
    out["universe"] = "all_a"
    out["included"] = out["exclusion_reason"].eq("")
    out["source"] = "panda_data"
    out["snapshot_date"] = analysis_date
    return out[MEMBERSHIP_COLUMNS].reset_index(drop=True)


def _snapshot_date(weights: pd.DataFrame, requested_date: str) -> str:
    candidates = weights.loc[weights["date"].le(requested_date), "date"]
    if candidates.empty:
        raise DataContractError(f"missing_historical_snapshot:{requested_date}")
    return str(candidates.max())


def expand_index_membership(weights: pd.DataFrame, requested_dates: list[str]) -> pd.DataFrame:
    """Expand historical index weight snapshots without future backfilling."""
    if not isinstance(weights, pd.DataFrame) or not {"date", "symbol"}.issubset(weights.columns):
        raise DataContractError("index weights missing required columns: ['date', 'symbol']")
    normalized = weights.copy()
    normalized["date"] = _as_iso(normalized["date"], "weights date")
    normalized_requested_dates = _as_iso(pd.Series(requested_dates), "requested date")
    rows = []
    for analysis_date in normalized_requested_dates:
        snapshot = _snapshot_date(normalized, analysis_date)
        members = normalized.loc[normalized["date"].eq(snapshot)].copy()
        members["date"] = analysis_date
        members["snapshot_date"] = snapshot
        rows.append(members)
    if not rows:
        return normalized.assign(snapshot_date=pd.Series(dtype=str)).iloc[0:0]
    expanded = pd.concat(rows, ignore_index=True)
    if expanded.duplicated(["date", "symbol"]).any():
        raise DataContractError("duplicate index membership primary keys: date,symbol")
    return (
        expanded
        .sort_values(["date", "symbol", "snapshot_date"], kind="mergesort")
        .reset_index(drop=True)
    )


def expand_index_memberships(
    weights_by_universe: Mapping[str, pd.DataFrame], requested_dates: list[str]
) -> pd.DataFrame:
    """Expand multiple point-in-time index universes with explicit identities.

    Each mapping value is an index-weight snapshot table.  For every requested
    date, only the latest snapshot on or before that date is used; a later
    snapshot is never used as a proxy for an earlier analysis date.
    """
    if not isinstance(weights_by_universe, Mapping):
        raise DataContractError("index weights must be a mapping of universe to DataFrame")
    if set(weights_by_universe) != INDEX_UNIVERSES:
        expected = "hs300/zz500/chinext/star50"
        raise DataContractError(f"index weights must contain exactly {expected}")

    rows = []
    for universe, weights in weights_by_universe.items():
        expanded = expand_index_membership(weights, requested_dates).copy()
        expanded["universe"] = universe
        expanded["included"] = True
        expanded["exclusion_reason"] = ""
        expanded["source"] = expanded.get("source", "panda_data")
        expanded["audit_quality"] = "historical_snapshot"
        rows.append(expanded)

    if not rows:
        return pd.DataFrame(
            columns=[
                "date", "universe", "symbol", "snapshot_date", "audit_quality",
            ]
        )

    out = pd.concat(rows, ignore_index=True)
    if out.duplicated(["date", "universe", "symbol"]).any():
        raise DataContractError(
            "duplicate index membership primary keys: date,universe,symbol"
        )
    return out.sort_values(["date", "universe", "symbol"]).reset_index(drop=True)


__all__ = [
    "build_all_a_membership",
    "expand_index_membership",
    "expand_index_memberships",
    "_active_as_of",
    "_exclusion_reason",
    "_snapshot_date",
]
