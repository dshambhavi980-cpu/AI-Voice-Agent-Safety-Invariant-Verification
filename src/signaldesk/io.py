"""Bounded UTF-8/JSON input, with ambiguous JSON rejected."""

import json
from pathlib import Path

from .models import ValidationError

MAX_INPUT_BYTES = 2 * 1024 * 1024
MAX_BATCH_CALLS = 500


def _object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValidationError(f"Duplicate JSON key: {key!r}")
        result[key] = value
    return result


def _constant(_value):
    raise ValidationError("NaN and Infinity are not valid JSON numbers")


def decode_json(text):
    try:
        return json.loads(text, object_pairs_hook=_object, parse_constant=_constant)
    except (json.JSONDecodeError, RecursionError) as exc:
        raise ValidationError("Invalid or excessively nested JSON") from exc


def parse_calls(raw: bytes, *, jsonl: bool = False):
    if len(raw) > MAX_INPUT_BYTES:
        raise ValidationError("Input exceeds the 2 MiB limit")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValidationError("Input must be UTF-8 JSON or JSONL") from exc
    if jsonl:
        calls = [decode_json(line) for line in text.splitlines() if line.strip()]
    else:
        value = decode_json(text)
        if isinstance(value, dict) and "calls" in value:
            if set(value) != {"calls"}:
                raise ValidationError("A batch envelope may only contain calls")
            calls = value["calls"]
        elif isinstance(value, list):
            calls = value
        elif isinstance(value, dict):
            calls = [value]
        else:
            raise ValidationError("Expected a call, array of calls, or {calls: [...]} envelope")
    if not isinstance(calls, list) or not 1 <= len(calls) <= MAX_BATCH_CALLS:
        raise ValidationError("A batch must contain 1 to 500 calls")
    return calls


def read_calls(path):
    path = Path(path)
    with path.open("rb") as stream:
        raw = stream.read(MAX_INPUT_BYTES + 1)
    return parse_calls(raw, jsonl=path.suffix.lower() == ".jsonl")
