from __future__ import annotations

import json

import pandas as pd
import pytest

from market_breadth.errors import PublicationError
from market_breadth.pipeline.common import PipelineResult
from market_breadth.storage.publisher import publish_result


def _result(marker: str = "new", *, duplicate: bool = False) -> PipelineResult:
    date = pd.Timestamp("2026-08-11")
    membership = pd.DataFrame({"date": [date], "universe": ["all_a"], "symbol": [marker]})
    breadth = pd.DataFrame({"date": [date], "universe": ["all_a"], "ma_window": [20], "breadth": [0.5]})
    derived = pd.DataFrame({"date": [date], "universe": ["all_a"], "ma_window": [20], "value": [0.5]})
    states = pd.DataFrame({"date": [date], "universe": ["all_a"], "rule_version": ["rules-v1"], "state": ["unknown"]})
    comparison = pd.DataFrame({"date": [date], "benchmark_index": ["hs300"], "status": ["aligned"]})
    spreads = pd.DataFrame({"date": [date], "left_index": ["hs300"], "right_index": ["zz500"], "value": [0.0]})
    if duplicate:
        states = pd.concat([states, states], ignore_index=True)
    payload = {
        "date": "2026-08-11", "data_version": "data-v1", "rule_version": "rules-v1",
        "price_mode": "unadjusted", "generated_at": "2026-08-11T08:00:00+00:00",
        "benchmark_symbols": ["000300.SH", "000905.SH"], "universes": {
            "all_a": {"date": "2026-08-11", "state": "unknown"}
        },
        "index_comparison": [], "pairwise_spreads": [], "cross_universe_state": {},
        "data_quality": {"date": "2026-08-11", "status": "pass"},
    }
    return PipelineResult(membership, breadth, derived, states, comparison, spreads, {"2026-08-11": payload}, pd.DataFrame())


def test_failed_validation_preserves_previous_latest(tmp_path) -> None:
    publish_result(_result("old"), tmp_path)
    previous = tmp_path / "latest/market_state.json"
    saved = json.loads(previous.read_text())
    saved["marker"] = "old"
    previous.write_text(json.dumps(saved))

    with pytest.raises(PublicationError):
        publish_result(_result("new", duplicate=True), tmp_path)

    assert json.loads((tmp_path / "latest/market_state.json").read_text())["marker"] == "old"
