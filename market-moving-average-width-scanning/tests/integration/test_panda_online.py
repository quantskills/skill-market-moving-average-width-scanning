from __future__ import annotations

import os
from pathlib import Path

import pandas as pd
import pytest

from market_breadth.config import load_settings
from market_breadth.data_adapter.benchmarks import resolve_benchmark_symbols
from market_breadth.data_adapter.panda import PandaDataGateway
from market_breadth.errors import ValidationError
from market_breadth.validation import validate_manual_sample, validate_online
from market_breadth.data_adapter.normalize import normalize_calendar


ROOT = Path(__file__).resolve().parents[2]


def settings():
    return load_settings(ROOT / "config" / "defaults.yml")


def test_calendar_live_aliases_normalize() -> None:
    frame = normalize_calendar(pd.DataFrame({"nature_date": ["20260811"], "is_trade": [1]}))
    assert frame.to_dict("records") == [{"date": "2026-08-11", "is_trading_day": 1}]


def test_known_benchmark_symbol_is_selected_from_duplicate_names() -> None:
    detail = pd.DataFrame([
        {"symbol": "000300.SH", "name": "沪深300", "status": 1},
        {"symbol": "399300.SZ", "name": "沪深300", "status": 1},
    ])
    assert resolve_benchmark_symbols(detail, {"hs300": "沪深300"}) == {"hs300": "000300.SH"}


@pytest.mark.online
def test_panda_endpoints_and_benchmark_resolution() -> None:
    if os.environ.get("RUN_PANDA_ONLINE") != "1":
        pytest.skip("set RUN_PANDA_ONLINE=1 to run online PandaData checks")
    gateway = PandaDataGateway.from_environment()
    calendar = gateway.trade_calendar("20260801", "20260811")
    resolved = resolve_benchmark_symbols(gateway.index_detail(), settings().benchmark_names)
    assert set(resolved) == {"all_a", "hs300", "zz500", "chinext", "star50"}
    assert not calendar.empty
    assert not gateway.trade_list("20260811").empty
    assert not gateway.stock_daily(["000001.SZ"], "20260801", "20260811").empty
    for universe in ("hs300", "zz500", "chinext", "star50"):
        assert not gateway.index_weights(resolved[universe], "20260701", "20260811").empty
    assert not gateway.index_daily(list(resolved.values()), "20260801", "20260811").empty


def _sample(path: Path, matched_rows: int = 20) -> None:
    rows = []
    for index in range(20):
        counts = [100, 90, 80]
        actual = counts if index < matched_rows else [100, 90, 79]
        rows.append([f"2026-01-{index + 1:02d}", "all_a", 20, *counts, *actual, "", ""])
    pd.DataFrame(rows, columns=[
        "date", "universe", "ma_window", "expected_eligible_count",
        "expected_calculable_count", "expected_above_ma_count", "actual_eligible_count",
        "actual_calculable_count", "actual_above_ma_count", "matched", "reviewer_note",
    ]).to_csv(path, index=False)


def test_validate_manual_sample_writes_agreement_report(tmp_path: Path) -> None:
    sample = tmp_path / "sample.csv"
    _sample(sample)
    assert validate_manual_sample(sample) == 1.0
    report = ROOT.parent / "market-moving-average-width-scanning-production" / "validation" / "ANALYSIS_REPORT.md"
    assert "manual agreement" in report.read_text(encoding="utf-8").lower()


def test_validate_manual_sample_rejects_low_agreement(tmp_path: Path) -> None:
    sample = tmp_path / "sample.csv"
    _sample(sample, matched_rows=18)
    with pytest.raises(ValidationError, match="below 95%"):
        validate_manual_sample(sample)


@pytest.mark.online
def test_validate_online_requires_opt_in() -> None:
    if os.environ.get("RUN_PANDA_ONLINE") != "1":
        pytest.skip("set RUN_PANDA_ONLINE=1 to run online PandaData checks")
    result = validate_online()
    assert result
