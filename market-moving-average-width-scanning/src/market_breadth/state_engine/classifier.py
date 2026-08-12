"""Classify market breadth states while retaining their observable evidence."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import pandas as pd

from market_breadth.models import Settings


def candidate_states(row: Mapping[str, float], settings: Settings) -> list[str]:
    """Return all candidate rules matched by a row in rule priority order."""
    low = min(row["ma20_percentile"], row["ma60_percentile"]) <= settings.low_percentile
    high = min(row["ma20_percentile"], row["ma60_percentile"]) >= settings.high_percentile
    repairing = row["ma20_change_5d"] > 0 and row["ma20_change_20d"] >= 0
    diverging = row["index_return_20d"] > 0 and (
        row["ma20_change_20d"] < 0 or row["peak_decay"] or row["cross_market_divergence"]
    )
    matched: list[str] = []
    if low:
        matched.append("bottom_repair" if repairing else "oversold_ice")
    if diverging:
        matched.append("high_divergence")
    if high and row["cross_confirmation"] >= 0.6:
        matched.append("high_boil")
    if (
        row["ma20_change_5d"] > 0
        and row["ma60_change_5d"] > 0
        and row["arrangement"] == "synchronous_expansion"
    ):
        matched.append("trend_expansion")
    return matched


def _confirm_candidates(candidates: pd.Series, days: int) -> pd.Series:
    same_run = candidates.groupby(candidates.ne(candidates.shift()).cumsum()).cumcount() + 1
    return candidates.where(same_run.ge(days), "state_uncertain")


def _quality_state(coverage: float, block: float, warn: float) -> str:
    if coverage < block:
        return "blocked"
    if coverage < warn:
        return "warning"
    return "pass"


def _value(row: Mapping[str, Any], key: str) -> Any:
    value = row.get(key, pd.NA)
    return value


def _present(value: Any) -> bool:
    return not pd.isna(value)


def _evidence(
    row: Mapping[str, Any], state: str, settings: Settings
) -> tuple[list[dict[str, Any]], float]:
    """Build auditable evidence and return its smallest threshold margin."""
    source_date = str(_value(row, "date"))
    records: list[dict[str, Any]] = []

    def add(metric: str, threshold: float, direction: str, supporting: bool = True) -> None:
        value = _value(row, metric)
        if _present(value):
            records.append(
                {
                    "metric": metric,
                    "value": value,
                    "threshold": threshold,
                    "direction": direction,
                    "source_date": source_date,
                    "supporting": supporting,
                }
            )

    if state in {"bottom_repair", "oversold_ice"}:
        add("ma20_percentile", settings.low_percentile, "below_or_equal")
        add("ma60_percentile", settings.low_percentile, "below_or_equal")
        add("ma20_change_5d", 0.0, "above" if state == "bottom_repair" else "not_above")
        if state == "bottom_repair":
            add("ma20_change_20d", 0.0, "above_or_equal")
    elif state == "high_divergence":
        add("index_return_20d", 0.0, "above")
        add("ma20_change_20d", 0.0, "below", _value(row, "ma20_change_20d") < 0)
        add("peak_decay", True, "true", bool(_value(row, "peak_decay")))
        add(
            "cross_market_divergence",
            True,
            "true",
            bool(_value(row, "cross_market_divergence")),
        )
    elif state == "high_boil":
        add("ma20_percentile", settings.high_percentile, "above_or_equal")
        add("ma60_percentile", settings.high_percentile, "above_or_equal")
        add("cross_confirmation", 0.6, "above_or_equal")
    elif state == "trend_expansion":
        add("ma20_change_5d", 0.0, "above")
        add("ma60_change_5d", 0.0, "above")
        add("arrangement", "synchronous_expansion", "equals")

    if not records:
        return records, 0.0

    margins: list[float] = []
    for record in records:
        value = record["value"]
        threshold = record["threshold"]
        if isinstance(threshold, (int, float)) and isinstance(value, (int, float)):
            direction = record["direction"]
            if direction in {"below_or_equal", "below"}:
                distance = float(threshold) - float(value)
            elif direction in {"above_or_equal", "above"}:
                distance = float(value) - float(threshold)
            else:
                distance = 1.0 if value == threshold else 0.0
            margins.append(min(max(distance / max(abs(float(threshold)), 1.0), 0.0), 1.0))
    return records, min(margins) if margins else 1.0


def _confidence(row: Mapping[str, Any], evidence: list[dict[str, Any]], margin: float, settings: Settings) -> float:
    coverage = float(row["coverage"])
    coverage_component = min(coverage / settings.coverage_warn_below, 1.0)
    agreement = sum(bool(item.get("supporting")) for item in evidence) / len(evidence)
    return max(0.0, min(1.0, 0.35 * coverage_component + 0.25 * agreement + 0.20 * margin + 0.20 * float(row["cross_confirmation"])))


def classify_state(frame: pd.DataFrame, settings: Settings) -> pd.DataFrame:
    """Add candidate, confirmed, quality, confidence, evidence, and warnings."""
    out = frame.copy()
    candidates: list[str] = []
    evidence_values: list[list[dict[str, Any]]] = []
    confidences: list[float] = []
    qualities: list[str] = []
    divergence_warnings: list[bool] = []
    peak_warnings: list[bool] = []
    conflicts: list[list[str]] = []

    for _, series in out.iterrows():
        row = series.to_dict()
        matched = candidate_states(row, settings)
        candidate = matched[0] if len(matched) == 1 else "state_uncertain"
        evidence, margin = _evidence(row, candidate, settings)
        candidates.append(candidate)
        evidence_values.append(evidence)
        coverage = float(row["coverage"])
        qualities.append(_quality_state(coverage, settings.coverage_block_below, settings.coverage_warn_below))
        divergence_warnings.append(bool(row.get("cross_market_divergence", False)))
        peak_warnings.append(bool(row.get("peak_decay", False)))
        conflicts.append(matched if len(matched) > 1 else [])
        confidences.append(
            _confidence(row, evidence, margin, settings)
            if qualities[-1] != "blocked" and len(evidence) >= 3 and candidate != "state_uncertain"
            else float("nan")
        )

    out["candidate_state"] = candidates
    out["confirmed_state"] = _confirm_candidates(pd.Series(candidates, index=out.index), settings.confirm_days)
    out["coverage_quality"] = qualities
    out["evidence"] = evidence_values
    out["confidence"] = confidences
    out["divergence_warning"] = divergence_warnings
    out["peak_decay_warning"] = peak_warnings
    out["conflicting_rules"] = conflicts
    out.loc[out["coverage_quality"] == "blocked", "confirmed_state"] = "unknown"
    return out


__all__ = ["candidate_states", "classify_state"]
