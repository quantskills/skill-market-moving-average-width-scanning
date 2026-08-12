from datetime import date
import json

import pandas as pd
import pytest

import market_breadth.cli as cli


class CalendarGateway:
    def __init__(self, frame: pd.DataFrame) -> None:
        self.frame = frame
        self.calls = []

    def trade_calendar(self, start_date: str, end_date: str) -> pd.DataFrame:
        self.calls.append((start_date, end_date))
        return self.frame.copy()


def test_default_date_is_last_completed_calendar_day() -> None:
    gateway = CalendarGateway(pd.DataFrame({"date": ["2026-08-10", "2026-08-11", "2026-08-13"]}))
    assert cli.resolve_completed_trading_date(gateway, today=date(2026, 8, 13)) == "2026-08-11"


def test_default_date_is_offline_safe_with_injected_calendar() -> None:
    gateway = CalendarGateway(pd.DataFrame({"date": ["2026-08-11"]}))
    assert cli.resolve_completed_trading_date(gateway, today=date(2026, 8, 12)) == "2026-08-11"
    assert gateway.calls


def test_requested_range_rejects_reversed_and_non_trading_endpoints() -> None:
    calendar = pd.DataFrame({"date": ["2026-08-10", "2026-08-11"]})
    with pytest.raises(ValueError, match="start date must not be after end date"):
        cli.validate_requested_range("2026-08-11", "2026-08-10", calendar)
    with pytest.raises(ValueError, match="trading day"):
        cli.validate_requested_range("2026-08-09", "2026-08-11", calendar)


def test_offline_output_validation_checks_manifest_checksums(tmp_path) -> None:
    output = tmp_path / "output"
    output.mkdir()
    (output / "MANIFEST.json").write_text(json.dumps({"files": {}}), encoding="utf-8")
    with pytest.raises(ValueError, match="manifest"):
        cli.validate_offline_output(output)


def test_controlled_exit_codes_are_stable() -> None:
    assert cli.EXIT_VALIDATION == 2
    assert cli.EXIT_OPERATIONAL == 1


def test_daily_scan_forwards_selected_universes(monkeypatch, tmp_path) -> None:
    gateway = CalendarGateway(pd.DataFrame({"date": ["2026-08-11"]}))
    captured = {}

    def fake_daily(*args, **kwargs):
        captured.update(kwargs)
        return object()

    monkeypatch.setattr("market_breadth.pipeline.daily.run_daily", fake_daily)
    args = cli.build_scan_parser().parse_args([
        "daily", "--date", "2026-08-11", "--universes", "hs300,zz500",
    ])
    cli._scan_args(args, gateway, object())
    assert captured["universes"] == ("hs300", "zz500")


def test_backfill_scan_forwards_range_and_universes(monkeypatch) -> None:
    gateway = CalendarGateway(pd.DataFrame({"date": ["2026-08-10", "2026-08-11"]}))
    captured = {}

    def fake_backfill(*args, **kwargs):
        captured.update({"start": args[2], "end": args[3], **kwargs})
        return object()

    monkeypatch.setattr("market_breadth.pipeline.backfill.run_backfill", fake_backfill)
    monkeypatch.setattr(cli, "replace", lambda settings, **changes: settings)
    args = cli.build_scan_parser().parse_args([
        "backfill", "--start-date", "2026-08-10", "--end-date", "2026-08-11",
        "--universes", "all_a,hs300",
    ])
    cli._scan_args(args, gateway, object())
    assert captured["start"] == "2026-08-10"
    assert captured["end"] == "2026-08-11"
    assert captured["universes"] == ("all_a", "hs300")
