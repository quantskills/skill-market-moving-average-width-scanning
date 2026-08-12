import json
from pathlib import Path

import pandas as pd
import pytest

from market_breadth.models import Settings
from market_breadth.storage.cache import cache_key, read_cache, write_cache
from market_breadth.storage.json_output import build_daily_payload, write_daily_payload
from market_breadth.storage.parquet import read_table, write_partition
from market_breadth.errors import DataContractError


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


def test_partition_rejects_rows_from_another_date(tmp_path) -> None:
    frame = breadth_fixture().copy()
    frame.loc[1, "date"] = pd.Timestamp("2026-08-12")
    with pytest.raises(DataContractError, match="partition date"):
        write_partition(frame, tmp_path, table="breadth", date="2026-08-11")


def test_partition_writes_and_checks_contract_metadata(tmp_path) -> None:
    path = write_partition(breadth_fixture(), tmp_path, table="breadth", date="2026-08-11")
    metadata = pd.read_parquet(path).attrs
    assert metadata == {}
    import pyarrow.parquet as pq

    arrow_metadata = pq.read_schema(path).metadata
    assert arrow_metadata[b"market_breadth.table"] == b"breadth"
    assert arrow_metadata[b"market_breadth.partition_date"] == b"2026-08-11"


def test_cache_write_and_read_are_atomic_and_contract_bound(tmp_path) -> None:
    path = write_cache(tmp_path, "stock_daily", {"date": "20260811"}, "real-v1", {"rows": [1]})
    assert path.name.endswith(".json")
    assert read_cache(tmp_path, "stock_daily", {"date": "20260811"}, "real-v1") == {"rows": [1]}
    assert read_cache(tmp_path, "stock_daily", {"date": "20260811"}, "real-v2") is None
    assert not list(tmp_path.rglob("*.tmp"))


def test_daily_json_matches_schema(golden_market_state, market_state_schema, tmp_path) -> None:
    settings = Settings(
        rule_version=golden_market_state["rule_version"], data_version=golden_market_state["data_version"],
        price_mode=golden_market_state["price_mode"], ma_windows=(5, 20, 60, 120), percentile_window=250,
        change_windows=(5, 20), min_listing_days=60, coverage_block_below=0.8, coverage_warn_below=0.9,
        low_percentile=0.1, high_percentile=0.9, confirm_days=2, arrangement_tolerance=0.02,
        peak_lookback=20, peak_min_drop=0.1, benchmark_names={},
    )
    payload = build_daily_payload(
        golden_market_state["date"], settings, golden_market_state["benchmark_symbols"],
        golden_market_state["universes"], golden_market_state["index_comparison"],
        golden_market_state["pairwise_spreads"], golden_market_state["cross_universe_state"],
        golden_market_state["data_quality"],
    )
    assert payload["date"] == golden_market_state["date"]
    assert payload["universes"] == golden_market_state["universes"]
    output = tmp_path / "market-state-golden.json"
    write_daily_payload(payload, market_state_schema, output)
    assert json.loads(output.read_text(encoding="utf-8"))["price_mode"] == "unadjusted"


def test_daily_json_rejects_invalid_reference_evidence(golden_market_state) -> None:
    settings = {"data_version": "real-v1", "rule_version": "breadth-rules-v1", "price_mode": "unadjusted"}
    quality = {"status": "pass", "evidence": [{
        "metric": "ma20_breadth", "value": 0.2, "source_date": "not-a-date", "supporting": True,
    }]}
    with pytest.raises(Exception, match="date"):
        build_daily_payload(
            golden_market_state["date"], settings, [], {}, [], [], {}, quality,
        )


def test_daily_json_enforces_date_format(golden_market_state) -> None:
    settings = {"data_version": "real-v1", "rule_version": "breadth-rules-v1", "price_mode": "unadjusted"}
    with pytest.raises(Exception, match="date"):
        build_daily_payload("2026-99-99", settings, [], {}, [], [], {}, {})


def test_cache_key_changes_with_data_contract_version() -> None:
    assert cache_key("stock_daily", {"date": "20260811"}, "real-v1") != cache_key(
        "stock_daily", {"date": "20260811"}, "real-v2"
    )
