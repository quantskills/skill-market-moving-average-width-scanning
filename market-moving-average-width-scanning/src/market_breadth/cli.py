"""Command-line parsers and safe entry points for market breadth scans."""

from __future__ import annotations

import argparse
import hashlib
import json
from dataclasses import replace
from datetime import date as date_type, timedelta
from pathlib import Path
from typing import Sequence

import jsonschema
import pandas as pd

from market_breadth.errors import (
    AuthenticationError,
    ConfigurationError,
    DataContractError,
    InsufficientCoverageError,
    PublicationError,
)


UNIVERSES = ("all_a", "hs300", "zz500", "chinext", "star50")
OUTPUT_MODES = ("all", "json", "markdown", "parquet", "manifest")
EXIT_SUCCESS = 0
EXIT_OPERATIONAL = 1
EXIT_VALIDATION = 2


def iso_date(value: str) -> str:
    try:
        return date_type.fromisoformat(value).isoformat()
    except (TypeError, ValueError) as exc:
        raise argparse.ArgumentTypeError("date must be YYYY-MM-DD") from exc


def parse_universes(value: str) -> str:
    universes = tuple(item.strip() for item in value.split(",") if item.strip())
    invalid = sorted(set(universes).difference(UNIVERSES))
    if not universes or invalid or len(set(universes)) != len(universes):
        raise argparse.ArgumentTypeError(
            "universes must be a comma-separated list of: " + ",".join(UNIVERSES)
        )
    return ",".join(universes)


def _universe_tuple(value: str) -> tuple[str, ...]:
    return tuple(value.split(","))


class _ScanParser(argparse.ArgumentParser):
    def parse_args(self, args=None, namespace=None):
        parsed = super().parse_args(args, namespace)
        if parsed.command == "daily" and parsed.recompute_start_date and not parsed.revision_reason:
            self.error("--revision-reason is required with --recompute-start-date")
        return parsed


class _ValidateParser(argparse.ArgumentParser):
    def parse_args(self, args=None, namespace=None):
        parsed = super().parse_args(args, namespace)
        if parsed.consistency is not None and parsed.daily_output is None:
            self.error("--daily-output is required with --consistency")
        if parsed.prepare_manual_sample is not None and parsed.seed is None:
            self.error("--seed is required with --prepare-manual-sample")
        return parsed


def _scan_common(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--config", type=Path, default=None, metavar="PATH")
    parser.add_argument("--output-dir", type=Path, default=None, metavar="DIR")
    parser.add_argument("--output-mode", choices=OUTPUT_MODES, default="all")
    parser.add_argument("--universes", type=parse_universes, default=",".join(UNIVERSES))


def build_scan_parser() -> argparse.ArgumentParser:
    parser = _ScanParser(prog="scan.py", description="Run validated market breadth scans.")
    commands = parser.add_subparsers(dest="command", required=True)
    backfill = commands.add_parser("backfill", help="scan a completed trading-date range")
    _scan_common(backfill)
    backfill.add_argument("--start-date", type=iso_date)
    backfill.add_argument("--end-date", type=iso_date)
    backfill.add_argument("--percentile-window", type=int, choices=(120, 250, 500), default=250)
    daily = commands.add_parser("daily", help="scan one completed trading date")
    _scan_common(daily)
    daily.add_argument("--date", type=iso_date)
    daily.add_argument("--recompute-start-date", type=iso_date)
    daily.add_argument("--revision-reason")
    return parser


def build_validate_parser() -> argparse.ArgumentParser:
    parser = _ValidateParser(prog="validate.py", description="Validate market breadth data and publications.")
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--offline", action="store_true", help="validate local files without network access")
    modes.add_argument("--online", action="store_true", help="validate configuration and calendar access")
    modes.add_argument("--consistency", type=Path, metavar="BACKFILL_DIR")
    modes.add_argument("--prepare-manual-sample", type=Path, metavar="OUTPUT_CSV")
    modes.add_argument("--manual-sample", type=Path, metavar="INPUT_CSV")
    parser.add_argument("--config", type=Path, default=None, metavar="PATH")
    parser.add_argument("--output", type=Path, default=None, metavar="DIR")
    parser.add_argument("--daily-output", type=Path)
    parser.add_argument("--latest-days", type=int, default=20)
    parser.add_argument("--sample-size", type=int, default=20)
    parser.add_argument("--seed", type=int)
    return parser


def _default_config_path() -> Path:
    return Path(__file__).resolve().parents[2] / "config" / "defaults.yml"


def _checked_file(path: Path, label: str) -> Path:
    if not isinstance(path, Path) or path.exists() and (path.is_dir() or path.is_symlink()):
        raise ValueError(f"{label} must be a regular file path")
    return path


def _checked_directory(path: Path, label: str) -> Path:
    if not isinstance(path, Path):
        raise ValueError(f"{label} must be a directory path")
    if path.exists() and (not path.is_dir() or path.is_symlink()):
        raise ValueError(f"{label} must be a directory")
    return path


def resolve_completed_trading_date(gateway, *, today: date_type | None = None) -> str:
    current = today or date_type.today()
    start = (current - timedelta(days=14)).isoformat()
    calendar = gateway.trade_calendar(start, current.isoformat())
    if not isinstance(calendar, pd.DataFrame) or "date" not in calendar:
        raise ValueError("gateway calendar must contain a date column")
    dates = pd.to_datetime(calendar["date"], errors="coerce")
    if dates.isna().any():
        raise ValueError("gateway calendar contains invalid dates")
    if "is_trading_day" in calendar:
        trading = pd.to_numeric(calendar["is_trading_day"], errors="coerce").eq(1)
    else:
        trading = pd.Series(True, index=calendar.index)
    completed = sorted(set(dates.loc[trading & dates.dt.date.lt(current)].dt.strftime("%Y-%m-%d")))
    if not completed:
        raise ValueError("gateway calendar contains no completed trading day")
    return completed[-1]


def validate_requested_range(
    start_date: str,
    end_date: str,
    calendar: pd.DataFrame,
    *,
    today: date_type | None = None,
) -> tuple[str, str]:
    start = iso_date(start_date)
    end = iso_date(end_date)
    if start > end:
        raise ValueError("start date must not be after end date")
    if not isinstance(calendar, pd.DataFrame) or "date" not in calendar:
        raise ValueError("calendar must contain a date column")
    parsed = pd.to_datetime(calendar["date"], errors="coerce")
    if parsed.isna().any():
        raise ValueError("range endpoints must be completed trading days")
    if "is_trading_day" in calendar:
        trading = pd.to_numeric(calendar["is_trading_day"], errors="coerce").eq(1)
    else:
        trading = pd.Series(True, index=calendar.index)
    current = today or date_type.today()
    dates = parsed.dt.strftime("%Y-%m-%d")
    completed = set(dates.loc[trading & parsed.dt.date.lt(current)])
    if start not in completed or end not in completed:
        raise ValueError("range endpoints must be completed trading days")
    return start, end


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def validate_offline_output(root: Path) -> dict[str, object]:
    root = _checked_directory(root, "output")
    manifest_path = root / "MANIFEST.json"
    if manifest_path.is_symlink() or not manifest_path.is_file():
        raise ValueError("manifest is missing")
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("manifest is not valid JSON") from exc
    files = manifest.get("files") if isinstance(manifest, dict) else None
    if not isinstance(files, dict) or not files or manifest.get("validation_status") != "pass":
        raise ValueError("manifest files must be a non-empty mapping")
    allowed = {
        "latest/market_state.json", "latest/report.md", "latest/quality.json",
        "history/universe_membership.parquet", "history/breadth.parquet",
        "history/derived_indicators.parquet", "history/market_states.parquet",
        "history/index_comparison.parquet", "history/pairwise_spreads.parquet",
    }
    for relative, checksum in files.items():
        candidate = Path(str(relative))
        if candidate.is_absolute() or ".." in candidate.parts:
            raise ValueError("manifest contains an unsafe path")
        if str(candidate) not in allowed:
            raise ValueError(f"manifest contains an unknown artifact: {relative}")
        path = root / candidate
        if not path.is_file() or path.is_symlink() or not isinstance(checksum, str):
            raise ValueError(f"manifest file is missing or invalid: {relative}")
        if _sha256(path) != checksum:
            raise ValueError(f"manifest checksum mismatch: {relative}")
    state_path = root / "latest" / "market_state.json"
    if state_path.is_file():
        from market_breadth.storage.json_output import SCHEMA_PATH, _validate_evidence
        payload = json.loads(state_path.read_text(encoding="utf-8"))
        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        jsonschema.validate(payload, schema)
        _validate_evidence(payload, schema)
    report = root / "latest" / "report.md"
    if report.exists() and (not report.is_file() or not report.read_text(encoding="utf-8").strip()):
        raise ValueError("report is empty or invalid")
    for path in (root / "history").glob("*.parquet") if (root / "history").is_dir() else ():
        try:
            pd.read_parquet(path)
        except Exception as exc:
            raise ValueError(f"invalid parquet artifact: {path.name}") from exc
    return manifest


def _load_settings(path: Path | None):
    from market_breadth.config import load_settings
    try:
        return load_settings(_checked_file(path or _default_config_path(), "config"))
    except ConfigurationError:
        raise
    except (OSError, TypeError, ValueError, UnicodeDecodeError) as exc:
        raise ConfigurationError("configuration is malformed") from exc


def _scan_args(args, gateway, settings):
    from market_breadth.pipeline.backfill import run_backfill
    from market_breadth.pipeline.daily import run_daily

    universes = _universe_tuple(args.universes)
    output = _checked_directory(args.output_dir, "output") if args.output_dir else None
    if args.command == "backfill":
        end = args.end_date or resolve_completed_trading_date(gateway)
        start = args.start_date or (pd.Timestamp(end) - pd.DateOffset(years=3)).strftime("%Y-%m-%d")
        calendar = gateway.trade_calendar(start, end)
        validate_requested_range(start, end, calendar)
        result = run_backfill(
            gateway, replace(settings, percentile_window=args.percentile_window), start, end, output,
            universes=universes,
        )
    else:
        date = args.date or resolve_completed_trading_date(gateway)
        calendar = gateway.trade_calendar(date, date)
        validate_requested_range(date, date, calendar)
        result = run_daily(
            gateway, settings, date, output, recompute_start_date=args.recompute_start_date,
            revision_reason=args.revision_reason, universes=universes,
        )
    if output is not None:
        from market_breadth.storage.publisher import publish_result
        publish_result(result, output, output_mode=args.output_mode)
    return result


def main_scan(argv: Sequence[str] | None = None) -> int:
    try:
        args = build_scan_parser().parse_args(argv)
        from market_breadth.data_adapter.panda import PandaDataGateway
        _scan_args(args, PandaDataGateway.from_environment(), _load_settings(args.config))
        return EXIT_SUCCESS
    except (argparse.ArgumentError, ValueError, DataContractError, InsufficientCoverageError) as exc:
        print(f"validation error: {exc}")
        return EXIT_VALIDATION
    except (AuthenticationError, ConfigurationError, PublicationError, OSError, RuntimeError) as exc:
        print(f"operational error: {exc}")
        return EXIT_OPERATIONAL


def main_validate(argv: Sequence[str] | None = None) -> int:
    try:
        args = build_validate_parser().parse_args(argv)
        _load_settings(args.config)
        target = args.output or args.consistency or args.daily_output
        if args.manual_sample is not None:
            if not _checked_file(args.manual_sample, "manual sample").is_file():
                raise ValueError(f"manual sample does not exist: {args.manual_sample}")
            pd.read_csv(args.manual_sample)
        if args.prepare_manual_sample is not None:
            _checked_file(args.prepare_manual_sample, "manual sample output")
        if target is not None:
            validate_offline_output(target)
        if args.online:
            from market_breadth.data_adapter.panda import PandaDataGateway
            resolve_completed_trading_date(PandaDataGateway.from_environment())
        return EXIT_SUCCESS
    except (ValueError, DataContractError, jsonschema.ValidationError, OSError, UnicodeDecodeError) as exc:
        print(f"validation error: {exc}")
        return EXIT_VALIDATION
    except (AuthenticationError, ConfigurationError, RuntimeError) as exc:
        print(f"operational error: {exc}")
        return EXIT_OPERATIONAL


__all__ = [
    "EXIT_OPERATIONAL", "EXIT_SUCCESS", "EXIT_VALIDATION", "OUTPUT_MODES", "UNIVERSES",
    "build_scan_parser", "build_validate_parser", "iso_date", "main_scan", "main_validate",
    "parse_universes", "resolve_completed_trading_date", "validate_offline_output",
    "validate_requested_range",
]
