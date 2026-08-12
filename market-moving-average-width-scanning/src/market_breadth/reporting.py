"""Deterministic, evidence-only Markdown rendering for daily payloads."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from typing import Any


STATE_PHRASES = {
    "oversold_ice": "宽度处于历史极低区域",
    "bottom_repair": "低位宽度正在修复",
    "trend_expansion": "中短期参与度同步扩散",
    "high_boil": "多周期参与度处于历史高位",
    "high_divergence": "指数强势与内部参与度出现分化",
    "state_uncertain": "指标之间存在冲突",
    "unknown": "数据质量不足，无法分类",
}

_SECTIONS = ("summary", "universes", "indices", "differences", "divergences", "evidence", "quality")


def _records(value: object) -> list[Mapping[str, object]]:
    if isinstance(value, Mapping):
        if any(key in value for key in ("date", "state", "status", "value", "evidence")):
            return [value]
        return [dict({"label": key, **item}) for key, item in value.items() if isinstance(item, Mapping)]
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
        return [item for item in value if isinstance(item, Mapping)]
    return []


def _fact(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _render_collection(title: str, collection: object, *, state: bool = False) -> list[str]:
    lines = [f"## {title}"]
    records = _records(collection)
    if not records:
        return lines + ["- 无记录", ""]
    for record in records:
        label = record.get("universe", record.get("label", record.get("benchmark_index", "")))
        if state:
            current = str(record.get("state", record.get("confirmed_state", "unknown")))
            phrase = STATE_PHRASES.get(current, STATE_PHRASES["unknown"])
            lines.append(f"- {label}：{phrase}（状态：{current}）")
        else:
            facts = {key: value for key, value in record.items() if key != "label"}
            lines.append(f"- {label}：{_fact(facts)}")
    lines.append("")
    return lines


def render_universe_sections(universes: object, phrases: Mapping[str, str] | None = None) -> list[str]:
    del phrases  # Kept as an explicit API parameter for callers with custom phrase tables.
    return _render_collection("五个投资范围", universes, state=True)


def render_index_comparison(comparison: object) -> list[str]:
    return _render_collection("五个指数比较", comparison)


def render_markdown(payload: Mapping[str, object]) -> str:
    """Render only payload facts plus fixed section labels and disclaimer."""
    lines = ["# 市场均线宽度报告", "", f"数据日期：{payload['date']}", ""]
    lines.extend(_render_collection("摘要", payload.get("cross_universe_state", {})))
    lines.extend(render_universe_sections(payload.get("universes", {}), STATE_PHRASES))
    lines.extend(render_index_comparison(payload.get("index_comparison", [])))
    lines.extend(_render_collection("两两差异", payload.get("pairwise_spreads", [])))
    lines.extend(_render_collection("分化", payload.get("divergences", payload.get("cross_universe_state", {}))))
    lines.extend(_render_collection("证据", [e for record in _records(payload.get("universes", {})) for e in _records(record.get("evidence", []))]))
    lines.extend(_render_collection("质量警告", payload.get("data_quality", {})))
    lines.extend(["本报告仅供研究与教育使用，不构成投资建议。", ""])
    return "\n".join(lines)


__all__ = ["STATE_PHRASES", "render_markdown", "render_universe_sections", "render_index_comparison"]
