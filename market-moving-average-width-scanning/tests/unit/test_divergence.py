import pandas as pd
import pytest

from market_breadth.indicators.divergence import (
    add_index_features,
    detect_divergence,
)


def test_rising_index_and_falling_breadth_is_negative_divergence() -> None:
    row = detect_divergence(
        index_return_20d=0.062,
        breadth_change_20d=-0.17,
        index_new_high_60d=False,
        breadth_peak_gap=0.0,
    )
    assert row.direction == "index_up_breadth_down"
    assert row.active is True


def test_falling_index_and_rising_breadth_is_positive_divergence() -> None:
    row = detect_divergence(
        index_return_20d=-0.04,
        breadth_change_5d=0.08,
        index_new_high_60d=False,
        breadth_peak_gap=0.0,
    )
    assert row.direction == "index_down_breadth_up"


def test_index_features_are_grouped_and_prior_highs_are_lagged() -> None:
    frame = pd.DataFrame(
        {
            "benchmark_index": ["a"] * 4 + ["b"] * 4,
            "date": list(pd.date_range("2026-01-01", periods=4)) * 2,
            "close": [10.0, 11.0, 10.0, 12.0, 20.0, 19.0, 21.0, 20.0],
        }
    )
    got = add_index_features(frame)
    assert got.iloc[3]["return_1d"] == pytest.approx(0.2)
    assert bool(got.iloc[3]["new_high_20d"]) is False
    assert pd.isna(got.iloc[0]["return_1d"])
    assert got.iloc[2]["drawdown"] == pytest.approx(-1 / 11)
