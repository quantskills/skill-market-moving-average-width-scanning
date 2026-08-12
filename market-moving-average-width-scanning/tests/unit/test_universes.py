import pandas as pd

from market_breadth.universes.builder import (
    build_all_a_membership,
    expand_index_membership,
    expand_index_memberships,
)


def trade_list_fixture() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "date": ["2026-08-11"] * 4,
            "symbol": ["000001.SZ", "000002.SZ", "000003.SZ", "000004.SZ"],
        }
    )


def daily_status_fixture() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "date": ["2026-08-11"] * 4,
            "symbol": ["000001.SZ", "000002.SZ", "000003.SZ", "000004.SZ"],
            "trade_status": [1, 0, 1, 1],
            "name": ["平安银行", "万科A", "ST风险股", "新股"],
        }
    )


def stock_detail_fixture(delist_date: str | None = None) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "symbol": ["000001.SZ", "000002.SZ", "000003.SZ", "000004.SZ"],
            "name": ["平安银行", "万科A", "ST风险股", "新股"],
            "list_date": ["2020-01-01", "2020-01-01", "2020-01-01", "2026-08-01"],
            "delist_date": [delist_date, None, None, None],
            "status": [0, 1, 1, 1],
        }
    )


def calendar_fixture() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "date": pd.date_range("2020-01-01", "2026-08-11", freq="B").strftime("%Y-%m-%d")
        }
    )


def weights_fixture() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "date": ["2026-06-30", "2026-07-02"],
            "symbol": ["000001.SZ", "000002.SZ"],
            "weight": [1.0, 1.0],
        }
    )


def test_all_a_excludes_st_suspension_and_young_listing() -> None:
    got = build_all_a_membership(
        date="2026-08-11",
        trade_list=trade_list_fixture(),
        daily=daily_status_fixture(),
        details=stock_detail_fixture(),
        trading_days=calendar_fixture(),
        min_listing_days=60,
    )
    assert set(got.loc[got["included"], "symbol"]) == {"000001.SZ"}
    assert set(got.loc[~got["included"], "exclusion_reason"]) == {
        "risk_warning", "suspended", "listing_age"
    }


def test_index_membership_never_uses_future_snapshot() -> None:
    got = expand_index_membership(weights_fixture(), ["2026-06-30", "2026-07-01"])
    assert got.query("date == '2026-06-30'")["snapshot_date"].max() <= "2026-06-30"
    assert got.query("date == '2026-07-01'")["snapshot_date"].max() == "2026-06-30"


def test_index_memberships_keep_four_universes_distinct_and_auditable() -> None:
    weights = {
        universe: pd.DataFrame(
            {
                "date": ["2026-06-30", "2026-07-02"],
                "symbol": [f"{symbol}.SZ", f"{symbol}9.SZ"],
                "weight": [1.0, 1.0],
            }
        )
        for universe, symbol in {
            "hs300": "000001",
            "zz500": "000002",
            "chinext": "000003",
            "star50": "000004",
        }.items()
    }

    got = expand_index_memberships(weights, ["2026-07-01", "2026-07-03"])

    assert set(got["universe"]) == set(weights)
    assert set(got["symbol"]) == {
        f"{symbol}.SZ"
        for symbol in ("000001", "000002", "000003", "000004")
    } | {
        f"{symbol}9.SZ"
        for symbol in ("000001", "000002", "000003", "000004")
    }
    assert set(got["snapshot_date"]) == {"2026-06-30", "2026-07-02"}
    assert (got["snapshot_date"] <= got["date"]).all()
    assert set(got["audit_quality"]) == {"historical_snapshot"}
    assert {"date", "universe", "symbol", "snapshot_date", "audit_quality"}.issubset(got.columns)


def test_stock_delisted_after_analysis_date_remains_historically_eligible() -> None:
    details = stock_detail_fixture(delist_date="2026-12-31")
    got = build_all_a_membership(
        "2026-08-11", trade_list_fixture(), daily_status_fixture(),
        details, calendar_fixture(), 60,
    )
    assert bool(got.query("symbol == '000001.SZ'").iloc[0]["included"])
