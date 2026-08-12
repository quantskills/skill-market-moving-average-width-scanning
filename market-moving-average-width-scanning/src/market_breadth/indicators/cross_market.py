"""Compare breadth participation and returns across the five market indices."""

from __future__ import annotations

from itertools import combinations
from typing import Callable

import pandas as pd


STRUCTURE_RULE_ORDER = (
    "broad_synchronous_expansion",
    "large_cap_index_narrow_leadership",
    "mid_cap_leadership",
    "growth_led_repair",
    "growth_internal_divergence",
    "synchronous_contraction",
    "structural_conflict",
)

_REQUIRED_COLUMNS = {
    "date",
    "universe",
    "return_20d",
    "ma20_breadth",
    "ma20_percentile",
    "repair_speed_5d",
    "ma20_change_5d",
    "ma60_change_5d",
}


def _rank(group: pd.DataFrame, column: str) -> pd.Series:
    return group[column].rank(method="min", ascending=False).astype("Int64")


def _pairwise(group: pd.DataFrame) -> list[dict[str, object]]:
    indexed = group.set_index("universe")
    rows: list[dict[str, object]] = []
    for left, right in combinations(sorted(indexed.index), 2):
        rows.append(
            {
                "date": group["date"].iloc[0],
                "left_index": left,
                "right_index": right,
                "return_20d_spread": indexed.loc[left, "return_20d"]
                - indexed.loc[right, "return_20d"],
                "ma20_breadth_spread": indexed.loc[left, "ma20_breadth"]
                - indexed.loc[right, "ma20_breadth"],
            }
        )
    return rows


def _evidence(group: pd.DataFrame) -> dict[str, object]:
    indexed = group.set_index("universe")
    return {
        "return_leader": group.loc[group["return_rank_20d"] == 1, "universe"].tolist(),
        "breadth_leader": group.loc[group["breadth_rank_ma20"] == 1, "universe"].tolist(),
        "repair_leader": group.loc[group["repair_speed_rank_5d"] == 1, "universe"].tolist(),
        "ma20_change": indexed["ma20_change_5d"].to_dict(),
        "ma60_change": indexed["ma60_change_5d"].to_dict(),
        "ranks": indexed[[
            "return_rank_20d",
            "breadth_rank_ma20",
            "ma20_percentile_rank",
            "repair_speed_rank_5d",
            "ma20_change_rank_5d",
        ]]
        .to_dict(orient="index"),
    }


def _structure_predicates() -> tuple[tuple[str, Callable[[pd.DataFrame], bool]], ...]:
    def by_name(group: pd.DataFrame, name: str) -> pd.Series:
        return group.set_index("universe").loc[name]

    predicates: dict[str, Callable[[pd.DataFrame], bool]] = {
        "broad_synchronous_expansion": lambda group: bool(
            (group["ma20_change_5d"] > 0).all()
            and (group["ma60_change_5d"] > 0).all()
        ),
        "large_cap_index_narrow_leadership": lambda group: bool(
            by_name(group, "hs300")["return_rank_20d"] == 1
            and by_name(group, "hs300")["breadth_rank_ma20"] > 1
        ),
        "mid_cap_leadership": lambda group: bool(
            by_name(group, "zz500")["breadth_rank_ma20"] == 1
            and by_name(group, "zz500")["repair_speed_rank_5d"] == 1
        ),
        "growth_led_repair": lambda group: bool(
            by_name(group, "chinext")["ma20_change_rank_5d"]
            < by_name(group, "hs300")["ma20_change_rank_5d"]
            and by_name(group, "star50")["ma20_change_rank_5d"]
            < by_name(group, "hs300")["ma20_change_rank_5d"]
        ),
        "growth_internal_divergence": lambda group: bool(
            abs(
                by_name(group, "chinext")["breadth_rank_ma20"]
                - by_name(group, "star50")["breadth_rank_ma20"]
            )
            >= 2
        ),
        "synchronous_contraction": lambda group: bool(
            (group["ma20_change_5d"] < 0).all()
        ),
        "structural_conflict": lambda group: True,
    }
    return tuple((name, predicates[name]) for name in STRUCTURE_RULE_ORDER)


def _label_structure(group: pd.DataFrame) -> tuple[str, dict[str, object]]:
    evidence = _evidence(group)
    for name, predicate in _structure_predicates():
        if predicate(group):
            return name, evidence
    raise AssertionError("structural conflict predicate must always match")


def compare_markets(frame: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return per-date market rankings and all pairwise raw spreads."""
    missing = _REQUIRED_COLUMNS - set(frame.columns)
    if missing:
        raise ValueError(f"frame missing required columns: {sorted(missing)}")
    if frame.duplicated(["date", "universe"]).any():
        raise ValueError("duplicate market comparison keys: date,universe")

    comparison_parts: list[pd.DataFrame] = []
    spread_rows: list[dict[str, object]] = []
    for _, group in frame.groupby("date", sort=True):
        current = group.copy()
        current["return_rank_20d"] = _rank(current, "return_20d")
        current["breadth_rank_ma20"] = _rank(current, "ma20_breadth")
        current["ma20_percentile_rank"] = _rank(current, "ma20_percentile")
        current["percentile_rank_ma20"] = current["ma20_percentile_rank"]
        current["repair_speed_rank_5d"] = _rank(current, "repair_speed_5d")
        current["repair_rank_5d"] = current["repair_speed_rank_5d"]
        current["ma20_change_rank_5d"] = _rank(current, "ma20_change_5d")
        current["participation_mismatch"] = (
            current["return_rank_20d"] - current["breadth_rank_ma20"]
        ).abs() >= 1
        label, evidence = _label_structure(current)
        current["structure_label"] = label
        current["structure_rule"] = label
        current["structure_evidence"] = [evidence] * len(current)
        comparison_parts.append(current)
        spread_rows.extend(_pairwise(current))

    comparison = pd.concat(comparison_parts, ignore_index=True)
    spreads = pd.DataFrame(spread_rows)
    return comparison, spreads


__all__ = ["STRUCTURE_RULE_ORDER", "compare_markets"]
