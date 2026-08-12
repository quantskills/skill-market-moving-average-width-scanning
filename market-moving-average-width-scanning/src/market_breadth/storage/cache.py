"""Stable keys for resumable endpoint-response cache entries."""

from __future__ import annotations

import hashlib
import json
from typing import Any


def cache_key(
    endpoint: str,
    params: dict[str, Any],
    data_contract_version: str,
    schema_version: str = "schema-v1",
) -> str:
    payload = {
        "endpoint": endpoint,
        "params": params,
        "data_contract_version": data_contract_version,
        "schema_version": schema_version,
    }
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()
