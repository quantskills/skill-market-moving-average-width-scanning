from __future__ import annotations

from market_breadth.reporting import render_markdown


def test_report_contains_only_payload_facts() -> None:
    payload = {
        "date": "2026-08-11",
        "universes": {
            "all_a": {
                "date": "2026-08-11",
                "state": "bottom_repair",
                "confidence": 0.8,
                "evidence": [],
            }
        },
        "index_comparison": [{
            "date": "2026-08-11", "universe": "all_a", "status": "aligned",
        }],
        "pairwise_spreads": [],
        "cross_universe_state": {},
        "data_quality": {"date": "2026-08-11", "status": "pass"},
    }

    report = render_markdown(payload)

    assert "数据日期：2026-08-11" in report
    assert "不构成投资建议" in report
    assert "政策利好" not in report
    assert "建议买入" not in report
