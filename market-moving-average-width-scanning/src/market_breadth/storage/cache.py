"""Stable keys for resumable endpoint-response cache entries."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from pathlib import Path
from typing import Any


def cache_key(
    endpoint: str,
    params: dict[str, Any],
    data_contract_version: str,
    schema_version: str = "schema-v1",
    *,
    rule_revision: str | None = None,
    data_revision: str | None = None,
    source_revision: str | None = None,
    date_start: str | None = None,
    date_end: str | None = None,
    rule_version: str | None = None,
    data_version: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
) -> str:
    rule_revision = rule_revision or rule_version
    data_revision = data_revision or data_version or data_contract_version
    date_start = date_start or start_date
    date_end = date_end or end_date
    payload = {
        "endpoint": endpoint,
        "params": params,
        "data_contract_version": data_contract_version,
        "schema_version": schema_version,
        "rule_revision": rule_revision,
        "data_revision": data_revision,
        "source_revision": source_revision,
        "date_start": date_start,
        "date_end": date_end,
    }
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _cache_path(root: Path, key: str) -> Path:
    return root / "entries" / f"{key}.json"


def write_cache(
    root: Path,
    endpoint: str,
    params: dict[str, Any],
    data_contract_version: str,
    payload: Any,
    schema_version: str = "schema-v1",
    *,
    rule_revision: str | None = None,
    data_revision: str | None = None,
    source_revision: str | None = None,
    date_start: str | None = None,
    date_end: str | None = None,
    metadata: dict[str, Any] | None = None,
    rule_version: str | None = None,
    data_version: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
) -> Path:
    """Atomically write one versioned endpoint response to the offline cache."""
    key = cache_key(
        endpoint, params, data_contract_version, schema_version,
        rule_revision=rule_revision, data_revision=data_revision,
        source_revision=source_revision, date_start=date_start, date_end=date_end,
        rule_version=rule_version, data_version=data_version,
        start_date=start_date, end_date=end_date,
    )
    path = _cache_path(root, key)
    envelope = {
        "cache_key": key,
        "endpoint": endpoint,
        "params": params,
        "data_contract_version": data_contract_version,
        "schema_version": schema_version,
        "rule_revision": rule_revision,
        "data_revision": data_revision or data_contract_version,
        "source_revision": source_revision,
        "date_start": date_start,
        "date_end": date_end,
        "metadata": metadata or {},
        "payload": payload,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    temporary = Path(temporary_name)
    try:
        os.close(descriptor)
        temporary.write_text(json.dumps(envelope, ensure_ascii=False, sort_keys=True, default=str), encoding="utf-8")
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)
    return path


def read_cache(
    root: Path,
    endpoint: str,
    params: dict[str, Any],
    data_contract_version: str,
    schema_version: str = "schema-v1",
    *,
    rule_revision: str | None = None,
    data_revision: str | None = None,
    source_revision: str | None = None,
    date_start: str | None = None,
    date_end: str | None = None,
    rule_version: str | None = None,
    data_version: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
) -> Any | None:
    """Return a cache payload only when its complete contract envelope matches."""
    key = cache_key(
        endpoint, params, data_contract_version, schema_version,
        rule_revision=rule_revision, data_revision=data_revision,
        source_revision=source_revision, date_start=date_start, date_end=date_end,
        rule_version=rule_version, data_version=data_version,
        start_date=start_date, end_date=end_date,
    )
    path = _cache_path(root, key)
    if not path.exists():
        return None
    try:
        envelope = json.loads(path.read_text(encoding="utf-8"))
        expected = {
            "cache_key": key,
            "endpoint": endpoint,
            "params": params,
            "data_contract_version": data_contract_version,
            "schema_version": schema_version,
            "rule_revision": rule_revision,
            "data_revision": data_revision or data_contract_version,
            "source_revision": source_revision,
            "date_start": date_start,
            "date_end": date_end,
        }
        if any(envelope.get(name) != value for name, value in expected.items()):
            return None
        return envelope["payload"]
    except (OSError, json.JSONDecodeError, KeyError, TypeError):
        return None
