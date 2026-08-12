"""Validated, lock-protected publication of a complete daily result."""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile
from datetime import datetime, timezone

import jsonschema
import pandas as pd

from market_breadth.errors import DataContractError, PublicationError
from market_breadth.pipeline.common import PipelineResult
from market_breadth.reporting import render_markdown
from market_breadth.storage.json_output import SCHEMA_PATH, write_daily_payload
from market_breadth.storage.parquet import PRIMARY_KEYS, _normalized


HISTORY_FILES = tuple(f"{name}.parquet" for name in PRIMARY_KEYS)
LATEST_FILES = ("market_state.json", "report.md", "quality.json")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _json_bytes(value: object) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")


def _write_json(value: object, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(_json_bytes(value))


def _latest_payload(result: PipelineResult) -> dict[str, object]:
    if not result.daily_payloads:
        raise DataContractError("result has no daily payload")
    date = sorted(result.daily_payloads)[-1]
    payload = result.daily_payloads[date]
    if not isinstance(payload, dict) or payload.get("date") != date:
        raise DataContractError("daily payload date does not match its key")
    return payload


def _write_history(frame: pd.DataFrame, table: str, path: Path, data_date: str) -> None:
    normalized = _normalized(frame.copy(), table)
    if normalized.empty or pd.to_datetime(normalized["date"]).dt.strftime("%Y-%m-%d").max() != data_date:
        raise DataContractError(f"{table} does not cover publication date {data_date}")
    path.parent.mkdir(parents=True, exist_ok=True)
    normalized.to_parquet(path, index=False)


def write_and_validate_stage(result: PipelineResult, stage: Path) -> None:
    payload = _latest_payload(result)
    jsonschema.validate(payload, json.loads(SCHEMA_PATH.read_text(encoding="utf-8")))
    date = str(payload["date"])
    latest = stage / "latest"
    write_daily_payload(payload, json.loads(SCHEMA_PATH.read_text(encoding="utf-8")), latest / "market_state.json")
    (latest / "report.md").write_text(render_markdown(payload), encoding="utf-8")
    _write_json(payload["data_quality"], latest / "quality.json")
    frames = {
        "universe_membership": result.universe_membership,
        "breadth": result.breadth,
        "derived_indicators": result.derived_indicators,
        "market_states": result.market_states,
        "index_comparison": result.index_comparison,
        "pairwise_spreads": result.pairwise_spreads,
    }
    for table, frame in frames.items():
        _write_history(frame, table, stage / "history" / f"{table}.parquet", date)


def backup_latest(latest: Path, backup: Path) -> None:
    if backup.exists():
        shutil.rmtree(backup)
    if latest.exists():
        shutil.copytree(latest, backup)


def replace_latest_files(staged_latest: Path, latest: Path) -> None:
    latest.mkdir(parents=True, exist_ok=True)
    for source in sorted(staged_latest.iterdir()):
        target = latest / source.name
        temporary = latest / f".{source.name}.publish"
        shutil.copy2(source, temporary)
        os.replace(temporary, target)


def restore_latest(backup: Path, latest: Path) -> None:
    if not backup.exists():
        return
    if latest.exists():
        shutil.rmtree(latest)
    shutil.copytree(backup, latest)


def write_manifest_last(source: Path, target: Path) -> None:
    root = source.parent
    artifacts = [root / "latest" / name for name in LATEST_FILES]
    artifacts += [root / "history" / name for name in HISTORY_FILES]
    if not all(path.is_file() for path in artifacts):
        raise DataContractError("stage is missing expected publication files")
    payload = json.loads((root / "latest" / "market_state.json").read_text(encoding="utf-8"))
    manifest = {
        "data_date": payload["date"], "generated_at": payload["generated_at"],
        "data_version": payload["data_version"], "rule_version": payload["rule_version"],
        "price_mode": payload["price_mode"], "benchmark_symbols": payload["benchmark_symbols"],
        "command": "market-breadth publish", "validation_status": "pass",
        "files": {str(path.relative_to(root)): _sha256(path) for path in artifacts},
    }
    target.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(prefix=f".{target.name}.", suffix=".tmp", dir=target.parent)
    temporary = Path(temporary_name)
    try:
        os.close(descriptor)
        temporary.write_bytes(_json_bytes(manifest))
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)


def publish_result(result: PipelineResult, production_root: Path) -> None:
    production_root.mkdir(parents=True, exist_ok=True)
    lock_path = production_root / ".publish.lock"
    with lock_path.open("a+") as lock_handle:
        fcntl.flock(lock_handle.fileno(), fcntl.LOCK_EX)
        stage = Path(tempfile.mkdtemp(prefix="breadth-publish-", dir=production_root.parent))
        backup = production_root / ".latest.backup"
        try:
            write_and_validate_stage(result, stage)
            backup_latest(production_root / "latest", backup)
            replace_latest_files(stage / "latest", production_root / "latest")
            for source in sorted((stage / "history").iterdir()):
                target = production_root / "history" / source.name
                target.parent.mkdir(parents=True, exist_ok=True)
                temporary = target.with_name(f".{target.name}.publish")
                shutil.copy2(source, temporary)
                os.replace(temporary, target)
            write_manifest_last(stage / "MANIFEST.json", production_root / "MANIFEST.json")
        except Exception as exc:
            restore_latest(backup, production_root / "latest")
            raise PublicationError(str(exc)) from exc
        finally:
            shutil.rmtree(stage, ignore_errors=True)
            if backup.exists():
                shutil.rmtree(backup)
        fcntl.flock(lock_handle.fileno(), fcntl.LOCK_UN)


__all__ = ["PublicationError", "publish_result", "write_and_validate_stage", "backup_latest", "replace_latest_files", "restore_latest", "write_manifest_last"]
