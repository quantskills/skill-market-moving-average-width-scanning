import pandas as pd

from market_breadth.indicators.peaks import confirm_peaks


def test_peak_is_confirmed_only_after_observed_drop() -> None:
    values = pd.Series([0.60, 0.70, 0.82, 0.81, 0.76])
    got = confirm_peaks(values, lookback=5, min_drop=0.05)
    assert not bool(got.loc[2, "confirmed"])
    assert got.loc[4, "peak_index"] == 2
    assert bool(got.loc[4, "confirmed"])
