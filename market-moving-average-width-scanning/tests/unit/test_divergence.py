import numpy as np
import pandas as pd
import pytest

from market_breadth.errors import DataContractError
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


def test_new_high_with_breadth_below_peak_is_negative_divergence() -> None:
    row = detect_divergence(
        index_return_20d=0.005,
        breadth_change_20d=-0.001,
        index_new_high_60d=True,
        breadth_peak_gap=-0.08,
    )
    assert row.direction == "index_up_breadth_down"
    assert row.active is True


def test_limited_index_change_with_rapid_breadth_expansion_is_detected() -> None:
    row = detect_divergence(
        index_return_20d=0.01,
        breadth_change_5d=0.20,
        breadth_change_20d=0.01,
        index_new_high_60d=False,
        breadth_peak_gap=0.02,
    )
    assert row.direction == "index_limited_breadth_up"
    assert row.active is True


def test_strength_requires_both_percentiles() -> None:
    one = detect_divergence(
        index_return_20d=0.06,
        breadth_change_20d=-0.10,
        index_return_percentile=0.99,
    )
    both = detect_divergence(
        index_return_20d=0.06,
        breadth_change_20d=-0.10,
        index_return_percentile=0.99,
        breadth_change_percentile=0.01,
    )
    assert one.strength == 0.0
    assert both.strength == pytest.approx(0.98)


@pytest.mark.parametrize(
    "bad_frame",
    [
        pd.DataFrame({"benchmark_index": ["a"], "date": [None], "close": [1.0]}),
        pd.DataFrame({"benchmark_index": ["a", "a"], "date": ["2026-01-01"] * 2, "close": [1.0, 1.0]}),
        pd.DataFrame({"benchmark_index": ["a"], "date": ["not-a-date"], "close": [1.0]}),
        pd.DataFrame({"benchmark_index": ["a"], "date": ["2026-01-01"], "close": [np.inf]}),
    ],
)
def test_index_features_reject_bad_contracts(bad_frame: pd.DataFrame) -> None:
    with pytest.raises(DataContractError):
        add_index_features(bad_frame)


def test_index_features_are_deterministic_for_shuffled_rows() -> None:
    frame = pd.DataFrame(
        {
            "benchmark_index": ["a"] * 4,
            "date": pd.date_range("2026-01-01", periods=4),
            "close": [10.0, 11.0, 10.0, 12.0],
        }
    )
    expected = add_index_features(frame).reset_index(drop=True)
    got = add_index_features(frame.sample(frac=1.0, random_state=7)).reset_index(drop=True)
    pd.testing.assert_frame_equal(got, expected)
