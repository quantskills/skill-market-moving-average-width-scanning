"""Shared, side-effect-free calculations for market breadth pipelines."""

from __future__ import annotations

from dataclasses import dataclass
from collections.abc import Mapping, Sequence
import pandas as pd

from market_breadth.breadth.calculator import aggregate_breadth, compute_security_mas
from market_breadth.data_adapter.benchmarks import resolve_benchmark_symbols
from market_breadth.indicators.arrangement import classify_arrangement
from market_breadth.indicators.changes import add_change_metrics
from market_breadth.indicators.cross_market import compare_markets
from market_breadth.indicators.divergence import add_divergence_metrics, add_index_features
from market_breadth.indicators.peaks import confirm_peaks
from market_breadth.models import Settings
from market_breadth.state_engine.classifier import classify_state
from market_breadth.storage.json_output import build_daily_payload
from market_breadth.universes.builder import (
    build_all_a_membership,
    expand_index_memberships,
)


@dataclass(frozen=True)
class NormalizedInputs:
    calendar: pd.DataFrame
    trade_lists: dict[str, pd.DataFrame]
    stock_daily: pd.DataFrame
    stock_detail: pd.DataFrame
    index_detail: pd.DataFrame
    index_weights: dict[str, pd.DataFrame]
    index_daily: pd.DataFrame


@dataclass(frozen=True)
class PipelineResult:
    universe_membership: pd.DataFrame
    breadth: pd.DataFrame
    derived_indicators: pd.DataFrame
    market_states: pd.DataFrame
    index_comparison: pd.DataFrame
    pairwise_spreads: pd.DataFrame
    daily_payloads: dict[str, dict[str, object]]
    quality: pd.DataFrame
    revision_reason: str | None = None
    source_revision: str = "source-v1"
    start_date: str | None = None
    end_date: str | None = None


def _dates(inputs: NormalizedInputs) -> list[str]:
    return sorted(pd.to_datetime(inputs.calendar["date"]).dt.strftime("%Y-%m-%d").unique())


def build_universes(inputs: NormalizedInputs, settings: Settings) -> pd.DataFrame:
    dates = _dates(inputs)
    all_a = [
        build_all_a_membership(
            date,
            inputs.trade_lists[date],
            inputs.stock_daily,
            inputs.stock_detail,
            inputs.calendar,
            settings.min_listing_days,
        )
        for date in dates
        if date in inputs.trade_lists
    ]
    index_membership = expand_index_memberships(inputs.index_weights, dates)
    if not all_a:
        return index_membership
    return pd.concat([*all_a, index_membership], ignore_index=True).sort_values(
        ["date", "universe", "symbol"], kind="mergesort"
    ).reset_index(drop=True)


def _market_frame(breadth: pd.DataFrame, settings: Settings) -> tuple[pd.DataFrame, pd.DataFrame]:
    changes = add_change_metrics(breadth, settings.change_windows, settings.percentile_window)
    wide = changes.pivot(index=["date", "universe"], columns="ma_window")
    wide.columns = [f"{metric}_ma{window}" for metric, window in wide.columns]
    wide = wide.reset_index()
    for window in settings.ma_windows:
        wide[f"ma{window}_breadth"] = wide.pop(f"breadth_ma{window}")
        wide[f"ma{window}_change_5d"] = wide.pop(f"breadth_change_5d_ma{window}")
        wide[f"ma{window}_change_20d"] = wide.pop(f"breadth_change_20d_ma{window}")
        wide[f"ma{window}_percentile"] = wide.pop(f"breadth_percentile_ma{window}")
        wide[f"ma{window}_change_5d_percentile"] = wide.pop(f"breadth_change_5d_percentile_ma{window}")
    metric_columns = [column for column in wide.columns if column not in {"date", "universe"}]
    wide[metric_columns] = wide[metric_columns].apply(pd.to_numeric, errors="coerce")
    return changes, wide


def build_derived_indicators(
    breadth: pd.DataFrame, index_daily: pd.DataFrame, settings: Settings,
) -> pd.DataFrame:
    changes, market = _market_frame(breadth, settings)
    if "benchmark_index" not in index_daily.columns:
        raise ValueError("index_daily must include benchmark_index")
    index_features = add_index_features(index_daily.rename(columns={"benchmark_index": "benchmark_index"}))
    index_features["date"] = index_features["date"].dt.strftime("%Y-%m-%d")
    mapping = {universe: universe for universe in market["universe"].unique()}
    index_features["universe"] = index_features["benchmark_index"].map(mapping)
    market = market.merge(index_features, on=["date", "universe"], how="left")
    market["breadth_change_5d"] = market["ma20_change_5d"]
    market = add_divergence_metrics(market, settings.percentile_window)
    market["date"] = pd.to_datetime(market["date"]).dt.strftime("%Y-%m-%d")
    derived = changes.merge(
        market.drop(columns=["benchmark_index", "close"], errors="ignore"),
        on=["date", "universe"], how="left",
    )
    return derived.sort_values(["date", "universe", "ma_window"], kind="mergesort").reset_index(drop=True)


def _prepare_market_inputs(derived: pd.DataFrame, settings: Settings) -> pd.DataFrame:
    out = derived.loc[derived["ma_window"].eq(20)].copy()
    out["repair_speed_5d"] = out["ma20_change_5d"]
    out["cross_market_divergence"] = False
    out["cross_confirmation"] = 1.0
    out["peak_decay"] = False
    out["arrangement"] = "conflict"
    for (date, universe), indices in out.groupby(["date", "universe"]).groups.items():
        row = out.loc[indices[0]]
        out.loc[indices, "arrangement"] = classify_arrangement(row.to_dict(), settings.arrangement_tolerance)
    required = [
        column for column in out.columns
        if column == "return_20d"
        or column == "repair_speed_5d"
        or column.startswith("ma") and any(
            token in column for token in ("_breadth", "_change_", "_percentile")
        )
    ]
    out = out.loc[out[required].notna().all(axis=1)].reset_index(drop=True)
    for universe, indices in out.groupby("universe", sort=False).groups.items():
        ordered = out.loc[indices].sort_values("date", kind="mergesort")
        peaks = confirm_peaks(
            ordered.set_index(pd.to_datetime(ordered["date"]))["ma20_breadth"],
            settings.peak_lookback,
            settings.peak_min_drop,
        )
        out.loc[ordered.index, "peak_decay"] = peaks["confirmed"].to_numpy(dtype=bool)
    return out


def classify_all_states(
    derived: pd.DataFrame, comparison: pd.DataFrame, settings: Settings,
) -> pd.DataFrame:
    state_input = _prepare_market_inputs(derived, settings)
    comparison = comparison.copy()
    comparison["date"] = pd.to_datetime(comparison["date"]).dt.strftime("%Y-%m-%d")
    state_input = state_input.merge(
        comparison[["date", "universe", "structure_label", "participation_mismatch"]],
        on=["date", "universe"], how="left",
    )
    state_input["cross_market_divergence"] = state_input["participation_mismatch"].fillna(False)
    state_input["cross_confirmation"] = 1.0
    states = classify_state(state_input, settings)
    if "rule_version" not in states.columns:
        states["rule_version"] = settings.rule_version
    return states


def assemble_pipeline_result(
    membership: pd.DataFrame,
    breadth: pd.DataFrame,
    derived: pd.DataFrame,
    states: pd.DataFrame,
    comparison: pd.DataFrame,
    spreads: pd.DataFrame,
    settings: Settings,
    benchmark_symbols: Mapping[str, str] | Sequence[str] = (),
) -> PipelineResult:
    quality = breadth[["date", "universe", "coverage", "quality_flag"]].copy()
    if isinstance(benchmark_symbols, Mapping):
        benchmark_label_map = {str(key): str(value) for key, value in benchmark_symbols.items()}
        resolved_symbols = list(benchmark_label_map.values())
    else:
        resolved_symbols = [str(value) for value in benchmark_symbols]
        benchmark_label_map = dict(zip(settings.benchmark_names, resolved_symbols))
    payloads: dict[str, dict[str, object]] = {}
    for date in sorted(states["date"].astype(str).unique()):
        current_comparison = comparison.loc[comparison["date"].astype(str).eq(date)]
        current_spreads = spreads.loc[spreads["date"].astype(str).eq(date)]
        current_states = states.loc[states["date"].astype(str).eq(date)]
        current_quality = quality.loc[quality["date"].astype(str).eq(date)]
        universes = {
            str(row["universe"]): {
                "date": date,
                "state": str(row.get("confirmed_state", "state_uncertain")),
                **({"confidence": float(row["confidence"])} if pd.notna(row.get("confidence")) else {}),
                "evidence": row.get("evidence", []),
            }
            for _, row in current_states.iterrows()
        }
        comparisons = [
            {
                "date": date,
                "benchmark_index": benchmark_label_map.get(
                    str(row["universe"]), settings.benchmark_names.get(str(row["universe"]), str(row["universe"]))
                ),
                "status": str(row.get("structure_label", "unknown")),
            }
            for _, row in current_comparison.iterrows()
        ]
        spreads_payload = [
            {"date": date, "left_index": str(row["left_index"]), "right_index": str(row["right_index"]),
             "value": float(row.get("return_20d_spread", 0.0))}
            for _, row in current_spreads.iterrows()
        ]
        payloads[date] = build_daily_payload(
            date, settings, resolved_symbols, universes, comparisons, spreads_payload,
            {"date": date, "status": "pass"}, {"date": date, "status": "pass"},
        )
    dates = pd.to_datetime(breadth["date"], errors="coerce").dt.strftime("%Y-%m-%d")
    return PipelineResult(
        membership, breadth, derived, states, comparison, spreads, payloads, quality,
        source_revision=settings.source_revision,
        start_date=dates.min() if not dates.empty else None,
        end_date=dates.max() if not dates.empty else None,
    )


def calculate_range(
    inputs: NormalizedInputs,
    settings: Settings,
    *,
    universes: Sequence[str] | None = None,
) -> PipelineResult:
    # Cross-market indicators require the complete configured comparison set.
    # Keep the selection at the orchestration boundary so callers can forward
    # it consistently without weakening the calculation contract.
    if universes is not None:
        unknown = set(universes).difference({"all_a", "hs300", "zz500", "chinext", "star50"})
        if unknown:
            raise ValueError(f"unknown universes: {sorted(unknown)}")
    membership = build_universes(inputs, settings)
    security_mas = compute_security_mas(inputs.stock_daily, settings.ma_windows)
    breadth = aggregate_breadth(membership, security_mas, settings.ma_windows)
    # Resolve benchmark symbols here, then pass a normalized benchmark-index table
    # into the pure indicator stage.
    symbols = resolve_benchmark_symbols(inputs.index_detail, settings.benchmark_names)
    index_daily = inputs.index_daily.copy()
    index_daily["benchmark_index"] = index_daily["symbol"].map({v: k for k, v in symbols.items()})
    index_daily = index_daily.dropna(subset=["benchmark_index"])
    derived = build_derived_indicators(breadth, index_daily, settings)
    market = _prepare_market_inputs(derived, settings)
    comparison, spreads = compare_markets(market, settings=settings)
    comparison["benchmark_index"] = comparison["universe"].map(symbols)
    states = classify_all_states(derived, comparison, settings)
    return assemble_pipeline_result(
        membership, breadth, derived, states, comparison, spreads, settings,
        benchmark_symbols=symbols,
    )


__all__ = [
    "NormalizedInputs", "PipelineResult", "calculate_range", "build_universes",
    "build_derived_indicators", "classify_all_states", "assemble_pipeline_result",
]
