"""Deterministic, network-free validation for the distributed scan contract."""

from __future__ import annotations

import hashlib
import importlib.metadata
import io
import json
import os
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import jsonschema
import pandas as pd

from .config import load_settings
from .data_adapter.benchmarks import resolve_benchmark_symbols
from .data_adapter.panda import PandaDataGateway
from .errors import ValidationError
from .indicators.changes import trailing_percentile
from .storage.json_output import SCHEMA_PATH, _validate_evidence


ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests" / "fixtures"
GOLDEN = ROOT / "tests" / "golden" / "market_state.json"
PRODUCTION_REPORT = ROOT.parent / "market-moving-average-width-scanning-production" / "validation" / "ANALYSIS_REPORT.md"
ONLINE_START = "2026-08-01"
ONLINE_END = "2026-08-11"


@dataclass(frozen=True)
class ValidationCheck:
    name: str
    passed: bool
    message: str


def _check(name: str, callback: Callable[[], str]) -> ValidationCheck:
    try:
        return ValidationCheck(name, True, callback())
    except Exception as exc:  # validation must report every check
        return ValidationCheck(name, False, str(exc))


def check_default_config() -> ValidationCheck:
    def run() -> str:
        settings = load_settings(ROOT / "config" / "defaults.yml")
        return f"{settings.rule_version} loaded"

    return _check("default_config", run)


def check_fixture_schemas() -> ValidationCheck:
    def run() -> str:
        required = {
            "index_detail.csv": {"symbol", "name", "status"},
            "breadth_counts.csv": {
                "eligible_count", "calculable_count", "above_ma_count",
            },
        }
        for name, columns in required.items():
            frame = pd.read_csv(FIXTURES / name)
            if not columns.issubset(frame.columns):
                raise ValueError(f"{name} missing columns: {sorted(columns - set(frame.columns))}")
        return f"{len(required)} fixture schemas valid"

    return _check("fixture_schemas", run)


def check_universe_eligibility() -> ValidationCheck:
    def run() -> str:
        frame = pd.read_csv(FIXTURES / "index_detail.csv")
        if frame["symbol"].duplicated().any() or not frame["status"].eq(1).all():
            raise ValueError("fixture universe contains duplicate or inactive benchmarks")
        if len(frame) != 5:
            raise ValueError("fixture universe must contain five eligible benchmarks")
        return f"{len(frame)} eligible benchmarks"

    return _check("universe_eligibility", run)


def check_breadth_invariants() -> ValidationCheck:
    def run() -> str:
        frame = pd.read_csv(FIXTURES / "breadth_counts.csv")
        if not (frame["above_ma_count"] <= frame["calculable_count"]).all():
            raise ValueError("above_ma_count exceeds calculable_count")
        if not (frame["calculable_count"] <= frame["eligible_count"]).all():
            raise ValueError("calculable_count exceeds eligible_count")
        if not frame["eligible_count"].gt(0).all():
            raise ValueError("eligible_count must be positive")
        breadth = frame["above_ma_count"] / frame["calculable_count"].where(
            frame["calculable_count"].ne(0)
        )
        coverage = frame["calculable_count"] / frame["eligible_count"]
        if not breadth.dropna().between(0, 1).all() or not coverage.between(0, 1).all():
            raise ValueError("breadth or coverage outside [0, 1]")
        return f"{len(frame)} count rows valid"

    return _check("breadth_invariants", run)


def check_prior_only_percentile() -> ValidationCheck:
    def run() -> str:
        values = pd.Series([1.0, 2.0, 3.0, 100.0])
        result = trailing_percentile(values, 2)
        if result.iloc[:2].notna().any() or result.iloc[2] != 1.0:
            raise ValueError("percentile includes current or incomplete history")
        return "percentile uses preceding observations only"

    return _check("prior_only_percentile", run)


def check_causal_stability() -> ValidationCheck:
    def run() -> str:
        values = pd.Series([0.2, 0.4, 0.6, 0.8])
        before = trailing_percentile(values.iloc[:3], 2).to_json()
        after = trailing_percentile(pd.concat([values, pd.Series([0.1])]), 2).iloc[:3].to_json()
        if before != after:
            raise ValueError("future observation changed historical output")
        return "historical output is causally stable"

    return _check("causal_stability", run)


def check_state_evidence() -> ValidationCheck:
    def run() -> str:
        payload = json.loads(GOLDEN.read_text(encoding="utf-8"))
        date = pd.Timestamp(payload["date"])
        evidence_count = 0

        def walk(value):
            nonlocal evidence_count
            if isinstance(value, dict):
                for evidence in value.get("evidence", []):
                    evidence_count += 1
                    if pd.Timestamp(evidence["source_date"]) > date:
                        raise ValueError("evidence references a future date")
                for child in value.values():
                    walk(child)
            elif isinstance(value, list):
                for child in value:
                    walk(child)

        walk(payload)
        return f"{evidence_count} evidence items are prior-dated"

    return _check("state_evidence", run)


def check_daily_json_schema() -> ValidationCheck:
    def run() -> str:
        payload = json.loads(GOLDEN.read_text(encoding="utf-8"))
        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        jsonschema.validate(payload, schema)
        _validate_evidence(payload, schema)
        return "golden payload matches JSON schema"

    return _check("daily_json_schema", run)


def check_golden_hashes() -> ValidationCheck:
    def run() -> str:
        expected = (GOLDEN.with_name(GOLDEN.name + ".sha256")).read_text(encoding="utf-8").strip()
        actual = hashlib.sha256(GOLDEN.read_bytes()).hexdigest()
        if expected != actual:
            raise ValueError("golden hash mismatch")
        return actual

    return _check("golden_hashes", run)


def check_publication_artifacts(root: Path) -> ValidationCheck:
    def run() -> str:
        # Keep the artifact validator in the CLI module so the offline gate and
        # the public validation command share exactly the same safety checks.
        from .cli import validate_offline_output

        manifest = validate_offline_output(root)
        return f"{manifest['output_mode']} publication artifacts valid"

    return _check("offline_publication_artifacts", run)


def run_offline_validation(output: Path | None = None) -> list[ValidationCheck]:
    checks = [
        check_default_config(), check_fixture_schemas(), check_universe_eligibility(),
        check_breadth_invariants(), check_prior_only_percentile(), check_causal_stability(),
        check_state_evidence(), check_daily_json_schema(), check_golden_hashes(),
    ]
    if output is not None:
        checks.append(check_publication_artifacts(output))
    if not all(check.passed for check in checks):
        failed = "; ".join(
            f"{check.name}: {check.message}"
            for check in checks
            if not check.passed
        )
        raise ValidationError(f"offline validation failed: {failed}")
    return checks


def _write_acceptance_report(section: str) -> None:
    PRODUCTION_REPORT.parent.mkdir(parents=True, exist_ok=True)
    existing = PRODUCTION_REPORT.read_text(encoding="utf-8") if PRODUCTION_REPORT.exists() else "# Validation analysis report\n"
    marker = "## Manual agreement"
    if section.startswith(marker) and marker in existing:
        before, remainder = existing.split(marker, 1)
        next_section = remainder.find("\n## ")
        suffix = remainder[next_section:] if next_section >= 0 else ""
        existing = before.rstrip() + "\n\n" + section.rstrip() + suffix
    else:
        existing = existing.rstrip() + "\n\n" + section.rstrip() + "\n"
    PRODUCTION_REPORT.write_text(existing, encoding="utf-8")


def validate_manual_sample(path: Path) -> float:
    frame = pd.read_csv(path)
    required = {
        "date", "universe", "ma_window", "expected_eligible_count",
        "expected_calculable_count", "expected_above_ma_count",
        "actual_eligible_count", "actual_calculable_count", "actual_above_ma_count",
        "matched", "reviewer_note",
    }
    missing = sorted(required.difference(frame.columns))
    if missing:
        raise ValidationError(f"manual sample missing required fields: {missing}")
    if frame["date"].nunique() < 20:
        raise ValidationError("manual sample requires at least 20 distinct dates")
    count_columns = [column for column in required if column.endswith("_count")]
    for column in count_columns:
        values = pd.to_numeric(frame[column], errors="coerce")
        if values.isna().any() or (values < 0).any() or (values % 1 != 0).any():
            raise ValidationError(f"manual sample field {column} must contain non-negative integers")
        frame[column] = values.astype("int64")
    expected = frame[["expected_eligible_count", "expected_calculable_count", "expected_above_ma_count"]].to_numpy()
    actual = frame[["actual_eligible_count", "actual_calculable_count", "actual_above_ma_count"]].to_numpy()
    frame["matched"] = (expected == actual).all(axis=1)
    agreement = float(frame["matched"].mean())
    frame.to_csv(path, index=False)
    if agreement < 0.95:
        raise ValidationError(f"manual agreement {agreement:.2%} is below 95%")
    _write_acceptance_report(
        f"## Manual agreement\n\n- Sample: `{path}`\n- Agreement: **{agreement:.2%}** (PASS; exact-row agreement)"
    )
    return agreement


def _assert_frame(name: str, frame: pd.DataFrame, columns: set[str], end_date: str, keys: list[str]) -> None:
    if frame.empty:
        raise ValidationError(f"{name} returned an empty frame")
    missing = columns.difference(frame.columns)
    if missing:
        raise ValidationError(f"{name} missing normalized columns: {sorted(missing)}")
    dates = pd.to_datetime(frame["date"], errors="coerce")
    if dates.isna().any() or dates.gt(pd.Timestamp(end_date)).any():
        raise ValidationError(f"{name} contains a date later than {end_date}")
    if frame.duplicated(keys).any():
        raise ValidationError(f"{name} contains duplicate primary keys: {keys}")


def validate_online() -> list[ValidationCheck]:
    settings = load_settings(ROOT / "config" / "defaults.yml")
    gateway = PandaDataGateway.from_environment()
    captured = io.StringIO()
    with redirect_stdout(captured), redirect_stderr(captured):
        calendar = gateway.trade_calendar(ONLINE_START, ONLINE_END)
        detail = gateway.index_detail()
        resolved = resolve_benchmark_symbols(detail, settings.benchmark_names)
        trade_list = gateway.trade_list(ONLINE_END)
        stock_daily = gateway.stock_daily(["000001.SZ"], ONLINE_START, ONLINE_END)
        weights = {
            universe: gateway.index_weights(resolved[universe], "20260701", ONLINE_END)
            for universe in ("hs300", "zz500", "chinext", "star50")
        }
        index_daily = gateway.index_daily(list(resolved.values()), ONLINE_START, ONLINE_END)
    secrets = [os.environ.get(name) for name in ("PANDA_DATA_USERNAME", "PANDA_DATA_PASSWORD")]
    if any(secret and secret in captured.getvalue() for secret in secrets):
        raise ValidationError("online output contains a credential value")
    _assert_frame("trade_calendar", calendar, {"date", "is_trading_day"}, ONLINE_END, ["date"])
    _assert_frame("stock_daily", stock_daily, {"date", "symbol", "close", "trade_status", "name"}, ONLINE_END, ["date", "symbol"])
    _assert_frame("index_daily", index_daily, {"date", "symbol", "close"}, ONLINE_END, ["date", "symbol"])
    for universe, frame in weights.items():
        if frame.empty:
            raise ValidationError(f"index_weights[{universe}] returned an empty frame")
        if "date" in frame:
            dates = pd.to_datetime(frame["date"], errors="coerce")
            if dates.isna().any() or dates.gt(pd.Timestamp(ONLINE_END)).any():
                raise ValidationError(f"index_weights[{universe}] contains an invalid date")
    if trade_list.empty:
        raise ValidationError("trade_list returned an empty frame")
    package_versions = ", ".join(
        f"{name}={importlib.metadata.version(name)}" for name in ("pandas", "panda-data")
    )
    _write_acceptance_report(
        "## Online validation\n\n"
        f"- Command: `python market-moving-average-width-scanning/scripts/validate.py --online`\n"
        f"- Package versions: {package_versions}\n"
        f"- Resolved symbols: {resolved}\n"
        f"- Checked date range: {ONLINE_START} through {ONLINE_END}\n"
        "- Endpoint/schema results: PASS (calendar, trade list, stock daily, four index weights, five index daily)\n"
        "- Secret-redaction result: PASS (credential values absent from captured output)"
    )
    return [ValidationCheck("online_endpoints", True, "all required endpoint schemas and keys valid")]


__all__ = [
    "ValidationCheck", "check_publication_artifacts", "run_offline_validation",
    "validate_manual_sample", "validate_online",
]
