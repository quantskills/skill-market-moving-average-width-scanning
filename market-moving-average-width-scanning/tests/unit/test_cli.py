import pytest

from market_breadth.cli import build_scan_parser, build_validate_parser


def test_scan_parser_has_backfill_and_daily() -> None:
    parser = build_scan_parser()
    assert parser.parse_args(["backfill"]).command == "backfill"
    assert parser.parse_args(["daily", "--date", "2026-08-11"]).date == "2026-08-11"


def test_parser_rejects_credential_arguments() -> None:
    help_text = build_scan_parser().format_help()
    assert "password" not in help_text.lower()
    assert "username" not in help_text.lower()


def test_validate_modes_are_mutually_exclusive() -> None:
    parser = build_validate_parser()
    assert parser.parse_args(["--offline"]).offline
    with pytest.raises(SystemExit):
        parser.parse_args(["--offline", "--online"])
