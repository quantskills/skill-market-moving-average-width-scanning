import pandas as pd
import pytest

from market_breadth.data_adapter.normalize import normalize_daily
from market_breadth.data_adapter.panda import credentials_from_env
from market_breadth.data_adapter.retry import date_chunks


def test_credentials_are_environment_only(monkeypatch) -> None:
    monkeypatch.delenv("PANDA_DATA_USERNAME", raising=False)
    monkeypatch.delenv("PANDA_DATA_PASSWORD", raising=False)
    with pytest.raises(RuntimeError, match="PANDA_DATA_USERNAME"):
        credentials_from_env()


def test_daily_aliases_normalize_to_stable_schema() -> None:
    raw = pd.DataFrame(
        {
            "trade_date": ["20260811"],
            "stock_symbol": ["000001.SZ"],
            "close": [10.5],
            "trade_status": [1],
            "name": ["平安银行"],
        }
    )
    got = normalize_daily(raw)
    assert list(got.columns) == ["date", "symbol", "close", "trade_status", "name"]
    assert got.loc[0, "date"] == "2026-08-11"


def test_request_chunks_stay_below_sdk_limit() -> None:
    chunks = date_chunks("20200101", "20260811", max_calendar_days=1460)
    assert chunks[0][0] == "20200101"
    assert chunks[-1][1] == "20260811"
    assert all(
        (pd.Timestamp(end) - pd.Timestamp(start)).days <= 1460
        for start, end in chunks
    )
