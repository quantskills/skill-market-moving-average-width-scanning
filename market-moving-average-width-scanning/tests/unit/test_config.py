from pathlib import Path

import pytest

from market_breadth.config import load_settings


CONFIG = Path("market-moving-average-width-scanning/config/defaults.yml")


def test_default_settings_are_versioned() -> None:
    settings = load_settings(CONFIG)
    assert settings.rule_version == "breadth-rules-v1"
    assert settings.price_mode == "unadjusted"
    assert settings.ma_windows == (5, 20, 60, 120)
    assert settings.percentile_window == 250
    assert settings.benchmark_names["all_a"] == "中证全指"


def test_coverage_threshold_order_is_enforced(tmp_path: Path) -> None:
    path = tmp_path / "bad.yml"
    path.write_text(
        "coverage:\n  block_below: 0.96\n  warn_below: 0.95\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="block_below"):
        load_settings(path)
