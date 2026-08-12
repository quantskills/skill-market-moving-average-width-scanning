"""Command-line parsers and entry points for market breadth scans."""

from __future__ import annotations

import argparse
from dataclasses import replace
from datetime import date as date_type
from pathlib import Path
from typing import Sequence


UNIVERSES = ("all_a", "hs300", "zz500", "chinext", "star50")


def iso_date(value: str) -> str:
    try:
        return date_type.fromisoformat(value).isoformat()
    except ValueError as exc:
        raise argparse.ArgumentTypeError("date must be YYYY-MM-DD") from exc


def parse_universes(value: str) -> str:
    universes = tuple(item.strip() for item in value.split(",") if item.strip())
    invalid = sorted(set(universes).difference(UNIVERSES))
    if not universes or invalid:
        raise argparse.ArgumentTypeError(
            "universes must be a comma-separated list of: " + ",".join(UNIVERSES)
        )
    return ",".join(universes)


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


def build_scan_parser() -> argparse.ArgumentParser:
    parser = _ScanParser(prog="scan.py")
    commands = parser.add_subparsers(dest="command", required=True)
    backfill = commands.add_parser("backfill")
    backfill.add_argument("--start-date", type=iso_date)
    backfill.add_argument("--end-date", type=iso_date)
    backfill.add_argument("--universes", type=parse_universes, default=",".join(UNIVERSES))
    backfill.add_argument("--percentile-window", type=int, choices=(120, 250, 500), default=250)
    backfill.add_argument("--output-dir", type=Path)
    daily = commands.add_parser("daily")
    daily.add_argument("--date", type=iso_date)
    daily.add_argument("--recompute-start-date", type=iso_date)
    daily.add_argument("--revision-reason")
    daily.add_argument("--output-dir", type=Path)
    return parser


def build_validate_parser() -> argparse.ArgumentParser:
    parser = _ValidateParser(prog="validate.py")
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--offline", action="store_true")
    modes.add_argument("--online", action="store_true")
    modes.add_argument("--consistency", type=Path, metavar="BACKFILL_DIR")
    modes.add_argument("--prepare-manual-sample", type=Path, metavar="OUTPUT_CSV")
    modes.add_argument("--manual-sample", type=Path, metavar="INPUT_CSV")
    parser.add_argument("--daily-output", type=Path)
    parser.add_argument("--latest-days", type=int, default=20)
    parser.add_argument("--sample-size", type=int, default=20)
    parser.add_argument("--seed", type=int)
    return parser


def main_scan(argv: Sequence[str] | None = None) -> int:
    args = build_scan_parser().parse_args(argv)
    from market_breadth.config import load_settings
    from market_breadth.data_adapter.panda import PandaDataGateway
    from market_breadth.pipeline.backfill import run_backfill
    from market_breadth.pipeline.daily import run_daily

    root = Path(__file__).resolve().parents[2]
    settings = load_settings(root / "config" / "defaults.yml")
    if args.command == "backfill":
        settings = replace(settings, percentile_window=args.percentile_window)
        run_backfill(
            PandaDataGateway.from_environment(), settings, args.start_date, args.end_date, args.output_dir
        )
    else:
        run_daily(
            PandaDataGateway.from_environment(), settings, args.date or date_type.today().isoformat(),
            args.output_dir, recompute_start_date=args.recompute_start_date,
            revision_reason=args.revision_reason,
        )
    return 0


def main_validate(argv: Sequence[str] | None = None) -> int:
    args = build_validate_parser().parse_args(argv)
    if args.consistency is not None and not args.consistency.exists():
        raise FileNotFoundError(args.consistency)
    if args.manual_sample is not None and not args.manual_sample.exists():
        raise FileNotFoundError(args.manual_sample)
    return 0


__all__ = [
    "build_scan_parser", "build_validate_parser", "iso_date", "main_scan",
    "main_validate", "parse_universes",
]
