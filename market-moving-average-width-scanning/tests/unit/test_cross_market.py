import pandas as pd
import pytest

from market_breadth.indicators.cross_market import compare_markets


INDEXES = ("hs300", "zz500", "chinext", "star50", "zz1000")


def cross_market_fixture() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "date": pd.Timestamp("2026-08-13"),
            "universe": INDEXES,
            "return_20d": [0.080, 0.039, 0.060, 0.055, 0.020],
            "ma20_breadth": [0.700, 0.783, 0.690, 0.680, 0.600],
            "ma20_percentile": [0.80, 0.70, 0.90, 0.85, 0.40],
            "repair_speed_5d": [0.040, 0.080, 0.100, 0.090, 0.010],
            "ma20_change_5d": [0.030, 0.020, 0.040, 0.030, -0.010],
            "ma60_change_5d": [0.020, 0.010, 0.030, 0.020, -0.020],
        }
    )


def test_return_and_breadth_rankings_are_independent() -> None:
    comparison, spreads = compare_markets(cross_market_fixture())
    assert comparison.iloc[0]["return_rank_20d"] == 1
    assert comparison.iloc[0]["breadth_rank_ma20"] == 2
    assert bool(comparison.iloc[0]["participation_mismatch"])
    pair = spreads.query("left_index == 'hs300' and right_index == 'zz500'").iloc[0]
    assert pair["return_20d_spread"] == pytest.approx(0.041)
    assert pair["ma20_breadth_spread"] == pytest.approx(-0.083)


def test_structure_label_keeps_supporting_evidence() -> None:
    comparison, _ = compare_markets(cross_market_fixture())
    row = comparison.iloc[0]
    assert row["structure_label"] == "large_cap_index_narrow_leadership"
    assert row["structure_rule"] == "large_cap_index_narrow_leadership"
    assert row["structure_evidence"]["return_leader"] == ["hs300"]
    assert row["structure_evidence"]["breadth_leader"] == ["zz500"]


@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        ([0.01] * 5, "broad_synchronous_expansion"),
        ([-0.01] * 5, "synchronous_contraction"),
    ],
)
def test_structure_labels_cover_synchronous_extremes(
    changes: list[float], expected: str
) -> None:
    frame = cross_market_fixture()
    frame["ma20_change_5d"] = changes
    frame["ma60_change_5d"] = changes
    if expected == "synchronous_contraction":
        frame["return_20d"] = [0.01, 0.02, 0.03, 0.04, 0.05]
    comparison, _ = compare_markets(frame)
    assert comparison.iloc[0]["structure_label"] == expected


def test_growth_internal_divergence_is_after_growth_leadership() -> None:
    frame = cross_market_fixture()
    frame["return_20d"] = [0.01] * 5
    frame["return_20d"] = [-0.01, 0.01, 0.02, 0.03, 0.00]
    frame["ma20_breadth"] = [0.40, 0.50, 0.90, 0.40, 0.30]
    frame["repair_speed_5d"] = [0.01, 0.02, 0.03, 0.04, 0.00]
    comparison, _ = compare_markets(frame)
    assert comparison.iloc[0]["structure_label"] == "growth_internal_divergence"
