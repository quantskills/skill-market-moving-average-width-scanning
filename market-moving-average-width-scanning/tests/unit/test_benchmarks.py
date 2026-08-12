from pathlib import Path

import pandas as pd
import pytest

from market_breadth.config import load_settings
from market_breadth.data_adapter.benchmarks import resolve_benchmark_symbols


ROOT = Path("market-moving-average-width-scanning")


@pytest.fixture
def index_detail() -> pd.DataFrame:
    return pd.read_csv(ROOT / "tests/fixtures/index_detail.csv")


@pytest.fixture
def settings():
    return load_settings(ROOT / "config/defaults.yml")


def test_resolves_every_configured_benchmark(index_detail, settings) -> None:
    got = resolve_benchmark_symbols(index_detail, settings.benchmark_names)
    assert got == {
        "all_a": "IDX.ALL",
        "hs300": "IDX.300",
        "zz500": "IDX.500",
        "chinext": "IDX.CYB",
        "star50": "IDX.KC50",
    }
