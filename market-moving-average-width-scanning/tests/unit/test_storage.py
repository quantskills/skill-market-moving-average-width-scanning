import json
from pathlib import Path

import pandas as pd
import pytest

from market_breadth.storage.cache import cache_key
from market_breadth.storage.parquet import read_table, write_partition


def breadth_fixture() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "date": pd.to_datetime(["2026-08-11", "2026-08-11"]),
            "universe": ["all_a", "all_a"],
            "ma_window": [5, 20],
            "breadth": [0.5, 0.6],
        }
    )


@pytest.fixture
def golden_market_state() -> dict[str, object]:
    path = Path(__file__).parents[1] / "golden" / "market_state.json"
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture
def market_state_schema() -> dict[str, object]:
    path = Path(__file__).parents[2] / "references" / "market_state.schema.json"
    return json.loads(path.read_text(encoding="utf-8"))


def test_partition_round_trip_preserves_primary_key(tmp_path) -> None:
    write_partition(breadth_fixture(), tmp_path, table="breadth", date="2026-08-11")
    got = read_table(tmp_path, "breadth")
    assert not got.duplicated(["date", "universe", "ma_window"]).any()


def test_daily_json_matches_schema(golden_market_state, market_state_schema) -> None:
    import jsonschema

    jsonschema.validate(golden_market_state, market_state_schema)


def test_cache_key_changes_with_data_contract_version() -> None:
    assert cache_key("stock_daily", {"date": "20260811"}, "real-v1") != cache_key(
        "stock_daily", {"date": "20260811"}, "real-v2"
    )
