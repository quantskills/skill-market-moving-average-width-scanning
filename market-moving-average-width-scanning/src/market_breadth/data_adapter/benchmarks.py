"""Benchmark index name resolution."""

from __future__ import annotations

import pandas as pd

from market_breadth.errors import DataContractError


_PREFERRED_SYMBOLS = {
    "中证全指": "000985.CSI",
    "沪深300": "000300.SH",
    "中证500": "000905.SH",
    "创业板指": "399006.SZ",
    "科创50": "000688.SH",
}


def resolve_benchmark_symbols(
    index_detail: pd.DataFrame,
    benchmark_names: dict[str, str],
) -> dict[str, str]:
    if not isinstance(index_detail, pd.DataFrame):
        raise DataContractError("benchmark index detail must be a DataFrame")
    required_columns = {"symbol", "name", "status"}
    missing_columns = required_columns.difference(index_detail.columns)
    if missing_columns:
        raise DataContractError(
            f"benchmark index detail missing required columns: {sorted(missing_columns)}"
        )

    active = index_detail.loc[index_detail["status"].eq(1)]
    resolved: dict[str, str] = {}
    for universe, name in benchmark_names.items():
        matches = active.loc[active["name"].eq(name), "symbol"].drop_duplicates()
        preferred = _PREFERRED_SYMBOLS.get(name)
        if len(matches) > 1 and preferred in set(matches):
            matches = pd.Series([preferred])
        if len(matches) != 1:
            raise DataContractError(
                f"benchmark {name!r} resolved to {len(matches)} active symbols"
            )
        resolved[universe] = str(matches.iloc[0])
    return resolved


__all__ = ["resolve_benchmark_symbols"]
