"""Strict checklist loading, validation, and path safety."""

from __future__ import annotations

import math
import os
import re
from pathlib import Path
from typing import Any

import yaml

from .errors import InputError

CHECKLIST_VERSION = 1
MAX_CHECKLIST_BYTES = 65536
GRACE_MIN_S = 0.5
GRACE_MAX_S = 30.0
SAMPLE_WAIT_MIN_S = 0.2
SAMPLE_WAIT_MAX_S = 10.0
MAX_MIN_SAMPLES = 100

NAME_RE = re.compile(
    r"^/(?:[A-Za-z_][A-Za-z0-9_]*)(?:/[A-Za-z_][A-Za-z0-9_]*)*$"
)
TYPE_RE = re.compile(r"^[a-z][a-z0-9_]*/(msg|action)/[A-Z][A-Za-z0-9_]*$")
CASE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$")
REPRO_TOKEN_RE = re.compile(r"^[A-Za-z0-9_./=+-]+$")
REPRO_FIRST_RE = re.compile(r"^scripts/[a-z0-9_]+\.sh$")

RECEIPT_FORMATS = ("markdown", "json", "junit")
RECEIPT_EXTENSIONS = {"markdown": "md", "json": "json", "junit": "xml"}


class UniqueKeyLoader(yaml.SafeLoader):
    """YAML loader that rejects duplicate mapping keys."""


def _unique_mapping(
    loader: UniqueKeyLoader, node: yaml.MappingNode, deep: bool = False
) -> dict[str, Any]:
    mapping: dict[str, Any] = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)
        if not isinstance(key, str):
            raise InputError("checklist keys must be strings")
        if key in mapping:
            raise InputError(f"duplicate checklist key '{key}'")
        mapping[key] = loader.construct_object(value_node, deep=deep)
    return mapping


UniqueKeyLoader.add_constructor(
    yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _unique_mapping
)


def _require_mapping(value: Any, label: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise InputError(f"{label} must be a mapping")
    return value


def _reject_unknown_keys(
    mapping: dict[str, Any], allowed: set[str], label: str
) -> None:
    unknown = sorted(set(mapping) - allowed)
    if unknown:
        raise InputError(f"unsupported key(s) in {label}: {', '.join(unknown)}")


def _require_bounded_number(
    mapping: dict[str, Any], key: str, low: float, high: float
) -> float:
    if key not in mapping:
        raise InputError(f"missing required key '{key}'")
    value = mapping[key]
    if type(value) not in (int, float) or not math.isfinite(float(value)):
        raise InputError(f"{key} must be a finite number")
    number = float(value)
    if not (low <= number <= high):
        raise InputError(f"{key} must be within {low}..{high} seconds")
    return number


def _require_string(mapping: dict[str, Any], key: str) -> str:
    if key not in mapping:
        raise InputError(f"missing required key '{key}'")
    value = mapping[key]
    if not isinstance(value, str) or not value:
        raise InputError(f"{key} must be a non-empty string")
    return value


def _validate_name(value: Any, label: str) -> str:
    if not isinstance(value, str) or not NAME_RE.fullmatch(value):
        raise InputError(f"{label} must be an absolute ROS name with valid identifiers")
    return value


def _validate_type(value: Any, label: str, section: str) -> str:
    if not isinstance(value, str):
        raise InputError(f"{label} must be a ROS type string")
    match = TYPE_RE.fullmatch(value)
    if match is None or match.group(1) != section:
        raise InputError(
            f"{label} must be a ROS {section} type like package/{section}/Name"
        )
    return value


def parse_checklist_document(doc: Any) -> dict[str, Any]:
    """Validate a parsed YAML checklist document and return a normalized copy."""
    top = _require_mapping(doc, "checklist")
    _reject_unknown_keys(
        top,
        {"checklist_version", "case_id", "discovery_grace_s", "sample_wait_s", "expect"},
        "checklist",
    )

    if "checklist_version" not in top:
        raise InputError("missing required key 'checklist_version'")
    version = top["checklist_version"]
    if type(version) is not int or version != CHECKLIST_VERSION:
        raise InputError(
            f"unsupported checklist_version (supported: {CHECKLIST_VERSION})"
        )

    case_id = _require_string(top, "case_id")
    if not CASE_ID_RE.fullmatch(case_id):
        raise InputError("case_id must match [A-Za-z0-9][A-Za-z0-9._-]{0,79}")

    grace = _require_bounded_number(top, "discovery_grace_s", GRACE_MIN_S, GRACE_MAX_S)
    sample_wait = _require_bounded_number(
        top, "sample_wait_s", SAMPLE_WAIT_MIN_S, SAMPLE_WAIT_MAX_S
    )

    if "expect" not in top:
        raise InputError("missing required key 'expect'")
    expect = _require_mapping(top["expect"], "expect")
    _reject_unknown_keys(expect, {"node", "topic", "action_server"}, "expect")

    node = _validate_name(_require_string(expect, "node"), "expect.node")

    if "topic" not in expect:
        raise InputError("missing required key 'expect.topic'")
    topic_raw = _require_mapping(expect["topic"], "expect.topic")
    _reject_unknown_keys(
        topic_raw, {"name", "type", "fresh_sample", "min_samples"}, "expect.topic"
    )
    topic_name = _validate_name(
        _require_string(topic_raw, "name"), "expect.topic.name"
    )
    topic_type = _validate_type(
        _require_string(topic_raw, "type"), "expect.topic.type", "msg"
    )

    fresh_raw = topic_raw.get("fresh_sample", False)
    if not isinstance(fresh_raw, bool):
        raise InputError("expect.topic.fresh_sample must be true or false")
    fresh_sample = fresh_raw

    if "min_samples" in topic_raw:
        if not fresh_sample:
            raise InputError("expect.topic.min_samples requires fresh_sample: true")
        min_samples = topic_raw["min_samples"]
        if type(min_samples) is not int or not (1 <= min_samples <= MAX_MIN_SAMPLES):
            raise InputError(
                f"expect.topic.min_samples must be an integer within 1..{MAX_MIN_SAMPLES}"
            )
    else:
        min_samples = 1 if fresh_sample else 0

    action = None
    if "action_server" in expect:
        action_raw = _require_mapping(expect["action_server"], "expect.action_server")
        _reject_unknown_keys(action_raw, {"name", "type"}, "expect.action_server")
        action = {
            "name": _validate_name(
                _require_string(action_raw, "name"), "expect.action_server.name"
            ),
            "type": _validate_type(
                _require_string(action_raw, "type"),
                "expect.action_server.type",
                "action",
            ),
        }

    return {
        "checklist_version": version,
        "case_id": case_id,
        "discovery_grace_s": grace,
        "sample_wait_s": sample_wait,
        "expect": {
            "node": node,
            "topic": {
                "name": topic_name,
                "type": topic_type,
                "fresh_sample": fresh_sample,
                "min_samples": min_samples,
            },
            "action_server": action,
        },
    }


def resolve_inside_root(root: Path, raw: str, label: str) -> tuple[Path, Path]:
    """Resolve a user path and require it to stay inside root."""
    if not isinstance(raw, str) or not raw:
        raise InputError(f"{label} path is required")
    root = root.resolve()
    candidate = Path(raw)
    if not candidate.is_absolute():
        candidate = root / candidate
    try:
        resolved = candidate.resolve(strict=False)
    except OSError as exc:
        raise InputError(f"{label} path cannot be resolved") from exc
    try:
        resolved.relative_to(root)
    except ValueError as exc:
        raise InputError(f"{label} must be inside the repository root") from exc
    if resolved == root:
        raise InputError(f"{label} must name a file inside the repository root")
    return candidate, resolved


def load_checklist(root: Path, raw_path: str) -> tuple[dict[str, Any], str]:
    """Load one bounded YAML checklist from inside root."""
    candidate, resolved = resolve_inside_root(root, raw_path, "checklist")
    if not candidate.exists() or not resolved.is_file():
        raise InputError("checklist file does not exist")
    try:
        size = resolved.stat().st_size
    except OSError as exc:
        raise InputError("checklist file cannot be read") from exc
    if size > MAX_CHECKLIST_BYTES:
        raise InputError("checklist file is too large")
    try:
        text = resolved.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise InputError("checklist file cannot be read") from exc
    try:
        doc = yaml.load(text, Loader=UniqueKeyLoader)
    except InputError:
        raise
    except yaml.YAMLError as exc:
        problem = getattr(exc, "problem", None) or "syntax error"
        raise InputError(f"invalid YAML: {problem}") from exc
    checklist = parse_checklist_document(doc)
    return checklist, resolved.relative_to(root.resolve()).as_posix()


def validate_receipt_target(root: Path, raw_path: str) -> tuple[Path, str]:
    """Validate a new receipt path inside root without creating it."""
    candidate, resolved = resolve_inside_root(root, raw_path, "receipt")
    if os.path.lexists(candidate):
        raise InputError("receipt path already exists; refusing to overwrite")
    if not resolved.parent.is_dir():
        raise InputError("receipt parent directory does not exist")
    try:
        resolved.parent.relative_to(root.resolve())
    except ValueError as exc:
        raise InputError("receipt must be inside the repository root") from exc
    return resolved, resolved.relative_to(root.resolve()).as_posix()


def validate_repro(raw: str) -> str:
    """Validate the copyable relative repro command embedded in a receipt."""
    if not isinstance(raw, str) or not raw or raw != raw.strip():
        raise InputError("repro command must be a single non-empty line")
    if len(raw) > 240 or any(ord(ch) < 32 or ord(ch) == 127 for ch in raw):
        raise InputError("repro command is too long or contains control characters")
    tokens = raw.split(" ")
    if any(not token for token in tokens) or len(tokens) > 12:
        raise InputError("repro command has unsupported spacing or too many tokens")
    if not REPRO_FIRST_RE.fullmatch(tokens[0]):
        raise InputError("repro command must start with a relative scripts/ wrapper")
    for token in tokens[1:]:
        if not REPRO_TOKEN_RE.fullmatch(token):
            raise InputError("repro command contains unsupported characters")
        if token.startswith("/") or token.startswith("~") or ".." in token:
            raise InputError("repro command must use relative paths without '..'")
    return raw
