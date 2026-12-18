#!/usr/bin/env python3
"""ROS 2 Demo Doctor: bounded, read-only graph checks with a scrubbed receipt.

The checker reads one versioned YAML checklist, inspects the already-running
local ROS 2 graph, optionally subscribes to one expected state topic to count
new samples, and writes one Markdown receipt. It never publishes, calls
services, sends action goals, changes parameters, or starts/stops ROS
processes.

Exit codes:
  0  pass (all stated checks met)
  1  at least one stated check was not met
  2  invalid input, refused receipt path, failed isolation, or unevaluable run
"""

from __future__ import annotations

import argparse
import math
import os
import re
import sys
import time
from pathlib import Path
from typing import Any

import yaml

from isolation import IsolationError, require_isolation

ROOT = Path(__file__).resolve().parent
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


class InputError(Exception):
    """Checklist, path, or repro input is invalid."""


class RunError(Exception):
    """The check could not be evaluated."""


class UniqueKeyLoader(yaml.SafeLoader):
    pass


def _unique_mapping(loader: UniqueKeyLoader, node: yaml.MappingNode, deep: bool = False):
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


def _reject_unknown_keys(mapping: dict[str, Any], allowed: set[str], label: str) -> None:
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


def _parse_checklist_document(doc: Any) -> dict[str, Any]:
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
    topic_name = _validate_name(_require_string(topic_raw, "name"), "expect.topic.name")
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
                _require_string(action_raw, "type"), "expect.action_server.type", "action"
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


def _resolve_inside_root(raw: str, label: str) -> tuple[Path, Path]:
    if not isinstance(raw, str) or not raw:
        raise InputError(f"{label} path is required")
    candidate = Path(raw)
    if not candidate.is_absolute():
        candidate = ROOT / candidate
    try:
        resolved = candidate.resolve(strict=False)
    except OSError as exc:
        raise InputError(f"{label} path cannot be resolved") from exc
    try:
        resolved.relative_to(ROOT)
    except ValueError as exc:
        raise InputError(f"{label} must be inside the repository root") from exc
    if resolved == ROOT:
        raise InputError(f"{label} must name a file inside the repository root")
    return candidate, resolved


def _load_checklist(raw_path: str) -> tuple[dict[str, Any], str]:
    candidate, resolved = _resolve_inside_root(raw_path, "checklist")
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
    except OSError as exc:
        raise InputError("checklist file cannot be read") from exc
    try:
        doc = yaml.load(text, Loader=UniqueKeyLoader)
    except InputError:
        raise
    except yaml.YAMLError as exc:
        problem = getattr(exc, "problem", None) or "syntax error"
        raise InputError(f"invalid YAML: {problem}") from exc
    checklist = _parse_checklist_document(doc)
    return checklist, resolved.relative_to(ROOT).as_posix()


def _validate_receipt_target(raw_path: str) -> tuple[Path, str]:
    candidate, resolved = _resolve_inside_root(raw_path, "receipt")
    if os.path.lexists(candidate):
        raise InputError("receipt path already exists; refusing to overwrite")
    if not resolved.parent.is_dir():
        raise InputError("receipt parent directory does not exist")
    try:
        resolved.parent.relative_to(ROOT)
    except ValueError as exc:
        raise InputError("receipt must be inside the repository root") from exc
    return resolved, resolved.relative_to(ROOT).as_posix()


def _validate_repro(raw: str) -> str:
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


def _resolve_expected_types(checklist: dict[str, Any]) -> Any:
    try:
        from rosidl_runtime_py.utilities import get_interface, get_message
    except Exception as exc:
        raise RunError("ROS 2 message utilities are unavailable") from exc
    topic_type = checklist["expect"]["topic"]["type"]
    try:
        topic_cls = get_message(topic_type)
    except Exception as exc:
        raise InputError(f"expected topic type is not available: {topic_type}") from exc
    action = checklist["expect"]["action_server"]
    if action is not None:
        try:
            get_interface(action["type"])
        except Exception as exc:
            raise InputError(
                f"expected action type is not available: {action['type']}"
            ) from exc
    return topic_cls


def _fq_node(name: str, namespace: str) -> str:
    name = name.lstrip("/")
    ns = "/" + namespace.strip("/") if namespace.strip("/") else "/"
    return f"/{name}" if ns == "/" else f"{ns}/{name}"


def _observed_nodes(node: Any, expected: str) -> bool:
    for name, namespace in node.get_node_names_and_namespaces():
        if _fq_node(name, namespace) == expected:
            return True
    return False


def _observed_topics(node: Any) -> dict[str, set[str]]:
    topics: dict[str, set[str]] = {}
    for name, types in node.get_topic_names_and_types():
        topics.setdefault(name, set()).update(types)
    return topics


def _observed_action_servers(node: Any) -> dict[str, set[str]]:
    from rclpy.action import get_action_server_names_and_types_by_node

    servers: dict[str, set[str]] = {}
    try:
        nodes = list(node.get_node_names_and_namespaces())
    except Exception:
        return servers
    for name, namespace in nodes:
        try:
            pairs = get_action_server_names_and_types_by_node(node, name, namespace)
        except Exception:
            continue
        for action_name, types in pairs:
            servers.setdefault(action_name, set()).update(types)
    return servers


def _count_new_samples(
    node: Any, topic_cls: Any, topic_name: str, min_samples: int, wait_s: float
) -> int:
    from rclpy.qos import (
        DurabilityPolicy,
        HistoryPolicy,
        QoSProfile,
        ReliabilityPolicy,
    )

    count = 0

    def _on_message(_msg: Any) -> None:
        nonlocal count
        count += 1

    # BEST_EFFORT + VOLATILE + KEEP_LAST(10) is compatible with both reliable
    # and best-effort, and with volatile or transient-local publishers. VOLATILE
    # also avoids replaying historical samples.
    qos = QoSProfile(
        depth=10,
        history=HistoryPolicy.KEEP_LAST,
        reliability=ReliabilityPolicy.BEST_EFFORT,
        durability=DurabilityPolicy.VOLATILE,
    )
    subscription = node.create_subscription(topic_cls, topic_name, _on_message, qos)
    try:
        deadline = time.monotonic() + wait_s
        while count < min_samples:
            remaining = deadline - time.monotonic()
            if remaining <= 0.0:
                break
            spin_once(node, timeout_sec=min(0.05, max(0.0, remaining)))
    finally:
        node.destroy_subscription(subscription)
    return count


def spin_once(node: Any, *, timeout_sec: float) -> None:
    import rclpy

    rclpy.spin_once(node, timeout_sec=timeout_sec)


def _fmt_types(types: set[str]) -> str:
    safe = sorted(
        {t if TYPE_RE.fullmatch(t) else "<unrecognized>" for t in types}
    )
    return ", ".join(f"`{t}`" for t in safe) if safe else "`<none>`"


def _run_checklist(checklist: dict[str, Any], topic_cls: Any) -> dict[str, Any]:
    import rclpy
    from rclpy.node import Node

    expect = checklist["expect"]
    expected_node = expect["node"]
    topic_expect = expect["topic"]
    action_expect = expect["action_server"]

    rclpy.init(args=[])
    node = None
    try:
        node = Node("demo_doctor_checker")

        # ── Bounded discovery phase ──────────────────────────────
        deadline = time.monotonic() + checklist["discovery_grace_s"]
        node_seen = False
        topic_seen = False
        action_seen = False
        topic_types: set[str] = set()
        action_types: set[str] = set()

        while True:
            node_seen = _observed_nodes(node, expected_node)
            topics = _observed_topics(node)
            topic_seen = topic_expect["name"] in topics
            topic_types = topics.get(topic_expect["name"], set())
            if action_expect is not None:
                servers = _observed_action_servers(node)
                action_seen = action_expect["name"] in servers
                action_types = servers.get(action_expect["name"], set())
            endpoints_present = (
                node_seen
                and topic_seen
                and (action_expect is None or action_seen)
            )
            if endpoints_present:
                break
            remaining = deadline - time.monotonic()
            if remaining <= 0.0:
                break
            spin_once(node, timeout_sec=min(0.05, max(0.0, remaining)))

        # ── Evaluate node ─────────────────────────────────────────
        node_outcome = "present" if node_seen else "missing_node"
        node_observed = (
            "present" if node_seen else "not observed during discovery grace"
        )

        # ── Evaluate topic and fresh samples ──────────────────────
        sample_required = topic_expect["min_samples"] if topic_expect["fresh_sample"] else 0
        observed_samples: int | str = "not checked"
        sample_checked = False

        if not topic_seen:
            topic_outcome = "missing_topic"
            topic_observed = "not advertised during discovery grace"
        elif topic_expect["type"] not in topic_types:
            topic_outcome = "wrong_topic_type"
            topic_observed = f"advertised as {_fmt_types(topic_types)}"
        elif not topic_expect["fresh_sample"]:
            topic_outcome = "present"
            topic_observed = (
                "advertised with expected type; fresh sample not requested"
            )
        else:
            sample_checked = True
            observed_count = _count_new_samples(
                node,
                topic_cls,
                topic_expect["name"],
                topic_expect["min_samples"],
                checklist["sample_wait_s"],
            )
            observed_samples = observed_count
            if observed_count >= topic_expect["min_samples"]:
                topic_outcome = "new_samples_observed"
                topic_observed = (
                    "advertised with expected type; "
                    f"new samples observed: {observed_count}"
                )
            elif observed_count == 0:
                topic_outcome = "advertised_no_new_samples"
                topic_observed = (
                    "advertised with expected type; new samples observed: 0 "
                    "(no new samples within the bounded window)"
                )
            else:
                topic_outcome = "insufficient_new_samples"
                topic_observed = (
                    "advertised with expected type; "
                    f"new samples observed: {observed_count}; "
                    f"required: {topic_expect['min_samples']}"
                )

        # ── Evaluate optional action server ───────────────────────
        action_result = None
        if action_expect is not None:
            if not action_seen:
                action_outcome = "missing_action_server"
                action_observed = "not advertised as an action server during discovery grace"
            elif action_expect["type"] not in action_types:
                action_outcome = "wrong_action_type"
                action_observed = (
                    f"action server present; observed type(s): {_fmt_types(action_types)}"
                )
            else:
                action_outcome = "server_present"
                action_observed = "action server present with expected type"
            action_result = {
                "name": action_expect["name"],
                "type": action_expect["type"],
                "observed": action_observed,
                "outcome": action_outcome,
            }

        topic_pass = topic_outcome in ("present", "new_samples_observed")
        action_pass = action_result is None or action_result["outcome"] == "server_present"
        passed = (node_outcome == "present") and topic_pass and action_pass

        return {
            "passed": passed,
            "checks": {
                "node": {
                    "name": expected_node,
                    "observed": node_observed,
                    "outcome": node_outcome,
                },
                "topic": {
                    "name": topic_expect["name"],
                    "type": topic_expect["type"],
                    "fresh_sample": topic_expect["fresh_sample"],
                    "min_samples": sample_required,
                    "observed": topic_observed,
                    "outcome": topic_outcome,
                    "observed_samples": observed_samples,
                    "sample_checked": sample_checked,
                },
                "action_server": action_result,
            },
        }
    finally:
        if node is not None:
            try:
                node.destroy_node()
            except Exception:
                pass
        try:
            if rclpy.ok():
                rclpy.shutdown()
        except Exception:
            pass


def _render_receipt(
    checklist: dict[str, Any],
    repro: str,
    result: dict[str, Any],
) -> str:
    version = checklist["checklist_version"]
    case_id = checklist["case_id"]
    grace = checklist["discovery_grace_s"]
    sample_wait = checklist["sample_wait_s"]
    passed = result["passed"]
    checks = result["checks"]
    node = checks["node"]
    topic = checks["topic"]
    action = checks["action_server"]

    result_text = (
        "**PASS** — all stated checks passed" if passed
        else "**FAIL** — one or more stated checks were not met"
    )

    rows = [
        "| Node | "
        f"`{node['name']}` | {node['observed']} | `{node['outcome']}` |",
    ]
    fresh_text = (
        f"fresh sample required (min {topic['min_samples']})"
        if topic["fresh_sample"]
        else "fresh sample not required"
    )
    rows.append(
        "| Topic | "
        f"`{topic['name']}` — `{topic['type']}`; {fresh_text} | "
        f"{topic['observed']} | `{topic['outcome']}` |"
    )
    if action is not None:
        rows.append(
            "| Action server | "
            f"`{action['name']}` — `{action['type']}` | "
            f"{action['observed']} | `{action['outcome']}` |"
        )

    if topic["fresh_sample"]:
        required_text = str(topic["min_samples"])
        sample_window_text = f"`{sample_wait:.1f} s` (monotonic limit)"
        observed_text = (
            str(topic["observed_samples"])
            if topic["sample_checked"]
            else "not checked (topic missing or wrong type)"
        )
    else:
        required_text = "0 (fresh sample not requested)"
        sample_window_text = "not requested"
        observed_text = "not requested"

    lines = [
        "# ROS 2 Demo Doctor receipt",
        "",
        f"- Case ID: `{case_id}`",
        f"- Checklist version: `{version}`",
        f"- Result: {result_text}",
        "- Scope: bounded local graph observation for the stated checks only. "
        "This receipt does not verify robot safety, controller behavior, "
        "real hardware, or action goal execution.",
        "",
        "## Checks",
        "",
        "| Check | Expected | Observed | Outcome |",
        "| --- | --- | --- | --- |",
        *rows,
        "",
        "## Bounds and sample counts",
        "",
        f"- Discovery grace limit (monotonic): `{grace:.1f} s`",
        f"- Fresh-sample window limit (monotonic): {sample_window_text}",
        f"- New samples required: `{required_text}`",
        f"- New samples observed: `{observed_text}`",
        "- Subscriber QoS: `BEST_EFFORT`, `VOLATILE`, `KEEP_LAST(10)` "
        "(compatible with reliable/best-effort and volatile/transient-local publishers)",
        "",
        "## Repro steps",
        "",
        "From the repository root, run inside one isolated loopback-only ROS 2 "
        "Jazzy sandbox:",
        "",
        "```bash",
        repro,
        "```",
        "",
        "Choose a receipt path that does not already exist; existing receipts "
        "are never overwritten.",
        "",
    ]
    return "\n".join(lines)


def _render_summary(
    checklist: dict[str, Any], receipt_rel: str, result: dict[str, Any]
) -> str:
    checks = result["checks"]
    node = checks["node"]
    topic = checks["topic"]
    action = checks["action_server"]

    parts = [
        "PASS" if result["passed"] else "FAIL",
        f"case={checklist['case_id']}",
        f"checklist_version={checklist['checklist_version']}",
        f"node={node['name']}:{node['outcome']}",
    ]

    if topic["fresh_sample"]:
        parts.append(
            f"topic={topic['name']}:{topic['outcome']} "
            f"(required={topic['min_samples']}, observed={topic['observed_samples']}, "
            f"window={checklist['sample_wait_s']:.1f}s)"
        )
    else:
        parts.append(f"topic={topic['name']}:{topic['outcome']}")

    if action is not None:
        parts.append(f"action={action['name']}:{action['outcome']}")

    parts.append(f"receipt={receipt_rel}")
    return " ".join(parts)


def _write_receipt(target: Path, content: str) -> None:
    try:
        fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    except FileExistsError as exc:
        raise InputError("receipt path already exists; refusing to overwrite") from exc
    except OSError as exc:
        raise RunError("receipt cannot be created") from exc
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(content)
    except OSError as exc:
        try:
            target.unlink()
        except OSError:
            pass
        raise RunError("receipt could not be written") from exc


def _build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Bounded read-only ROS 2 graph checklist checker"
    )
    parser.add_argument("--checklist", required=True, help="YAML checklist path")
    parser.add_argument("--receipt", required=True, help="new Markdown receipt path")
    parser.add_argument(
        "--repro",
        default=None,
        help="copyable relative repro command to include in the receipt",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_arg_parser()
    args = parser.parse_args(argv)

    try:
        checklist, _checklist_rel = _load_checklist(args.checklist)
        receipt_target, receipt_rel = _validate_receipt_target(args.receipt)
        if args.repro is None:
            fallback_repro = (
                f"scripts/sandbox.sh python3.12 doctor.py "
                f"--checklist {_checklist_rel} "
                f"--receipt receipts/repro_{checklist['case_id']}.md"
            )
            repro = _validate_repro(fallback_repro)
        else:
            repro = _validate_repro(args.repro)
    except InputError as exc:
        print(f"INVALID: {exc}", file=sys.stderr)
        return 2

    try:
        require_isolation()
    except IsolationError as exc:
        print(f"ERROR: unevaluable check: {exc}", file=sys.stderr)
        return 2

    try:
        topic_cls = _resolve_expected_types(checklist)
        result = _run_checklist(checklist, topic_cls)
    except InputError as exc:
        print(f"INVALID: {exc}", file=sys.stderr)
        return 2
    except RunError as exc:
        print(f"ERROR: unevaluable check: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:
        print(
            f"ERROR: unevaluable check ({type(exc).__name__}): {exc}",
            file=sys.stderr,
        )
        return 2

    content = _render_receipt(checklist, repro, result)
    try:
        _write_receipt(receipt_target, content)
    except InputError as exc:
        print(f"INVALID: {exc}", file=sys.stderr)
        return 2
    except RunError as exc:
        print(f"ERROR: unevaluable check: {exc}", file=sys.stderr)
        return 2

    print(_render_summary(checklist, receipt_rel, result))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
