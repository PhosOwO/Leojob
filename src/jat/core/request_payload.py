from __future__ import annotations

import json
import math


class RequestPayloadError(ValueError):
    pass


def normalize_request_payload(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        raise RequestPayloadError("request payload must be a JSON object")
    normalized = _normalize_json_value(value, path="payload")
    if not isinstance(normalized, dict):  # Defensive: the root check above guarantees this.
        raise RequestPayloadError("request payload must be a JSON object")
    return normalized


def dumps_request_payload(value: object) -> str:
    normalized = normalize_request_payload(value)
    return json.dumps(normalized, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def request_payload_from_config(raw: object) -> dict[str, object]:
    if not isinstance(raw, dict):
        return {}
    encoded = raw.get("payload_json")
    if encoded is not None:
        if not isinstance(encoded, str):
            raise RequestPayloadError("applications.payload_json must be a string")
        try:
            decoded = json.loads(encoded)
        except json.JSONDecodeError as exc:
            raise RequestPayloadError("applications.payload_json is invalid JSON") from exc
        return normalize_request_payload(decoded)

    # Backward compatibility for existing [company.applications.payload] tables.
    legacy = raw.get("payload") or {}
    if not isinstance(legacy, dict):
        raise RequestPayloadError("applications.payload must be a table")
    return normalize_request_payload(legacy)


def request_payloads_equal(left: object, right: object) -> bool:
    """Compare JSON values without treating bool/int or int/float as the same type."""
    if type(left) is not type(right):
        return False
    if isinstance(left, dict):
        return left.keys() == right.keys() and all(
            request_payloads_equal(left[key], right[key]) for key in left
        )
    if isinstance(left, list):
        return len(left) == len(right) and all(
            request_payloads_equal(a, b) for a, b in zip(left, right, strict=True)
        )
    return left == right


def _normalize_json_value(value: object, *, path: str) -> object:
    if value is None or isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float):
        if not math.isfinite(value):
            raise RequestPayloadError(f"{path} contains a non-finite number")
        return value
    if isinstance(value, dict):
        return {
            str(key): _normalize_json_value(item, path=f"{path}.{key}")
            for key, item in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [
            _normalize_json_value(item, path=f"{path}[{index}]")
            for index, item in enumerate(value)
        ]
    raise RequestPayloadError(f"{path} contains unsupported type {type(value).__name__}")
