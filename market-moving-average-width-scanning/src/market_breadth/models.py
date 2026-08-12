from dataclasses import dataclass
from enum import Enum


class Universe(str, Enum):
    ALL_A = "all_a"
    HS300 = "hs300"
    ZZ500 = "zz500"
    CHINEXT = "chinext"
    STAR50 = "star50"


class CoverageBand(str, Enum):
    BLOCKED = "blocked"
    WARNING = "warning"
    PASS = "pass"


@dataclass(frozen=True)
class Settings:
    rule_version: str
    data_version: str
    price_mode: str
    ma_windows: tuple[int, ...]
    percentile_window: int
    change_windows: tuple[int, ...]
    min_listing_days: int
    coverage_block_below: float
    coverage_warn_below: float
    low_percentile: float
    high_percentile: float
    confirm_days: int
    arrangement_tolerance: float
    peak_lookback: int
    peak_min_drop: float
    benchmark_names: dict[str, str]
