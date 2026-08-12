"""Concrete PandaData gateway with bounded, retryable requests."""

from __future__ import annotations

import os

import pandas as pd
import panda_data

from market_breadth.errors import AuthenticationError

from .normalize import (
    normalize_calendar,
    normalize_daily,
    normalize_index_daily,
    normalize_passthrough,
)
from .retry import _call_with_retry, date_chunks, sdk_date, symbol_batches


benchmark_symbols = {
    "all_a": "000985.CSI",
    "hs300": "000300.SH",
    "zz500": "000905.SH",
    "chinext": "399006.SZ",
    "star50": "000688.SH",
}


def credentials_from_env() -> tuple[str, str]:
    username = os.environ.get("PANDA_DATA_USERNAME")
    password = os.environ.get("PANDA_DATA_PASSWORD")
    if not username or not password:
        raise AuthenticationError(
            "Set PANDA_DATA_USERNAME and PANDA_DATA_PASSWORD in the process environment"
        )
    return username, password


def _concat_unique(frames: list[pd.DataFrame], keys: list[str]) -> pd.DataFrame:
    if not frames:
        return pd.DataFrame()
    out = pd.concat(frames, ignore_index=True)
    if out.duplicated(keys).any():
        out = out.drop_duplicates(keys, keep="first")
    return out


def _refresh_panda_auth() -> None:
    username, password = credentials_from_env()
    panda_data.init_token(username=username, password=password)


class PandaDataGateway:
    def __init__(self, refresh_auth=None) -> None:
        self._refresh_auth = refresh_auth or _refresh_panda_auth

    def _call(self, fn, **kwargs):
        return _call_with_retry(fn, refresh_auth=self._refresh_auth, **kwargs)

    @classmethod
    def from_environment(cls) -> "PandaDataGateway":
        username, password = credentials_from_env()
        panda_data.init_token(username=username, password=password)
        return cls()

    def trade_calendar(self, start_date: str, end_date: str) -> pd.DataFrame:
        raw = self._call(
            panda_data.get_trade_cal,
            start_date=sdk_date(start_date),
            end_date=sdk_date(end_date),
            exchange="SH",
            is_trading_day=1,
        )
        return normalize_calendar(raw)

    def trade_list(self, date: str) -> pd.DataFrame:
        return normalize_passthrough(
            self._call(panda_data.get_trade_list, date=sdk_date(date), exchange="SH")
        )

    def stock_daily(self, symbols: list[str], start_date: str, end_date: str) -> pd.DataFrame:
        frames: list[pd.DataFrame] = []
        for batch in symbol_batches(symbols):
            for chunk_start, chunk_end in date_chunks(start_date, end_date):
                raw = self._call(
                    panda_data.get_stock_daily,
                    symbol=batch,
                    start_date=chunk_start,
                    end_date=chunk_end,
                    st=True,
                )
                frames.append(normalize_daily(raw))
        return _concat_unique(frames, ["date", "symbol"]).sort_values(["symbol", "date"]).reset_index(drop=True) if frames else pd.DataFrame(columns=["date", "symbol", "close", "trade_status", "name"])

    def stock_detail(self, symbols: list[str]) -> pd.DataFrame:
        frames: list[pd.DataFrame] = []
        for batch in symbol_batches(symbols):
            frames.append(
                normalize_passthrough(
                    self._call(
                        panda_data.get_stock_detail, symbol=batch, status=None
                    )
                )
            )
        return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()

    def index_detail(self) -> pd.DataFrame:
        return normalize_passthrough(
            self._call(panda_data.get_index_detail, symbol=None, status=1)
        )

    def index_weights(self, index_symbol: str, start_date: str, end_date: str) -> pd.DataFrame:
        raw = self._call(
            panda_data.get_index_weights,
            index_symbol=index_symbol,
            start_date=sdk_date(start_date),
            end_date=sdk_date(end_date),
        )
        return normalize_passthrough(raw)

    def index_daily(self, symbols: list[str], start_date: str, end_date: str) -> pd.DataFrame:
        frames: list[pd.DataFrame] = []
        for batch in symbol_batches(symbols):
            for chunk_start, chunk_end in date_chunks(start_date, end_date):
                raw = self._call(
                    panda_data.get_index_daily,
                    symbol=batch,
                    start_date=chunk_start,
                    end_date=chunk_end,
                )
                frames.append(normalize_index_daily(raw))
        return _concat_unique(frames, ["date", "symbol"]).sort_values(["symbol", "date"]).reset_index(drop=True) if frames else pd.DataFrame(columns=["date", "symbol", "close"])


__all__ = ["PandaDataGateway", "benchmark_symbols", "credentials_from_env"]
