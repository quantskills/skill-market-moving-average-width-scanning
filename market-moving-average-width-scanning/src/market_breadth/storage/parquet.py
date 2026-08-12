"""Atomic persistence helpers for normalized market breadth tables."""

from __future__ import annotations

import os
from pathlib import Path

import pandas as pd

from market_breadth.errors import DataContractError

PRIMARY_KEYS = {
    "universe_membership": ["date", "universe", "symbol"],
    "breadth": ["date", "universe", "ma_window"],
    "derived_indicators": ["date", "universe", "ma_window"],
    "market_states": ["date", "universe", "rule_version"],
    "index_comparison": ["date", "benchmark_index"],
    "pairwise_spreads": ["date", "left_index", "right_index"],
}


def _primary_key(table: str) -> list[str]:
    try:
        return PRIMARY_KEYS[table]
    except KeyError as exc:
        raise DataContractError(f"unknown table: {table}") from exc


def _normalized(frame: pd.DataFrame, table: str) -> pd.DataFrame:
    key = _primary_key(table)
    missing = [column for column in key if column not in frame.columns]
    if missing:
        raise DataContractError(f"{table} missing primary-key columns: {missing}")
    if frame.duplicated(key).any():
        raise DataContractError(f"duplicate primary key in {table}")
    return frame.sort_values(key, kind="mergesort").reset_index(drop=True)


def write_partition(frame: pd.DataFrame, root: Path, table: str, date: str) -> Path:
    normalized = _normalized(frame, table)
    target = root / table / f"date={date}" / "part-0.parquet"
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(".parquet.tmp")
    normalized.to_parquet(temporary, index=False)
    os.replace(temporary, target)
    return target


def read_table(root: Path, table: str) -> pd.DataFrame:
    _primary_key(table)
    paths = sorted((root / table).glob("date=*/part-*.parquet"))
    if not paths:
        return pd.DataFrame(columns=PRIMARY_KEYS[table])
    return _normalized(pd.concat((pd.read_parquet(path) for path in paths), ignore_index=True), table)


def export_csv(root: Path, table: str, path: Path) -> Path:
    frame = read_table(root, table)
    temporary = path.with_suffix(".csv.tmp")
    temporary.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(temporary, index=False)
    os.replace(temporary, path)
    return path
