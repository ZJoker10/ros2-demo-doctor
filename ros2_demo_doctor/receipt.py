"""Deterministic, allowlist-only receipt renderers and writer."""

from __future__ import annotations

import json
import os
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

from .errors import InputError, RunError
from .schema import RECEIPT_EXTENSIONS, RECEIPT_FORMATS

SCOPE_TEXT = (
    "bounded local graph observation for the stated checks only. "
    "This receipt does not verify robot safety, controller behavior, "
    "real hardware, or action goal execution."
)
SUBSCRIBER_QOS = {
    "reliability": "BEST_EFFORT",
    "durability": "VOLATILE",
    "history": "KEEP_LAST",
    "depth": 10,
}
SUBSCRIBER_QOS_TEXT = (
    "`BEST_EFFORT`, `VOLATILE`, `KEEP_LAST(10)` "
    "(compatible with reliable/best-effort and volatile/transient-local publishers)"
)


def infer_format(receipt_path: str, explicit: str | None) -> str:
    """Resolve the receipt format from --format or the receipt extension."""
    if explicit is not None:
        if explicit not in RECEIPT_FORMATS:
            raise InputError(
                f"unsupported receipt format '{explicit}' "
                f"(supported: {', '.join(RECEIPT_FORMATS)})"
            )
        return explicit
    suffix = Path(receipt_path).suffix.lower()
    for fmt, ext in RECEIPT_EXTENSIONS.items():
        if suffix == f".{ext}":
            return fmt
    return "markdown"


def _checklist_for_render(checklist: dict[str, Any]) -> tuple[Any, ...]:
    topic = checklist["expect"]["topic"]
    sample_required = topic["min_samples"] if topic["fresh_sample"] else 0
    return (
        checklist["checklist_version"],
        checklist["case_id"],
        checklist["discovery_grace_s"],
        checklist["sample_wait_s"],
        sample_required,
    )


def render_markdown(
    checklist: dict[str, Any],
    repro: str,
    result: dict[str, Any],
) -> str:
    (
        version,
        case_id,
        grace,
        sample_wait,
        _sample_required,
    ) = _checklist_for_render(checklist)
    passed = result["passed"]
    checks = result["checks"]
    node = checks["node"]
    topic = checks["topic"]
    action = checks["action_server"]

    result_text = (
        "**PASS** — all stated checks passed"
        if passed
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
        f"- Scope: {SCOPE_TEXT}",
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
        f"- Subscriber QoS: {SUBSCRIBER_QOS_TEXT}",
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


def _json_document(
    checklist: dict[str, Any], repro: str, result: dict[str, Any]
) -> dict[str, Any]:
    version, case_id, grace, sample_wait, _sample_required = _checklist_for_render(
        checklist
    )
    checks = result["checks"]
    node = checks["node"]
    topic = checks["topic"]
    action = checks["action_server"]

    topic_doc: dict[str, Any] = {
        "name": topic["name"],
        "type": topic["type"],
        "fresh_sample": topic["fresh_sample"],
        "min_samples": topic["min_samples"],
        "observed": topic["observed"],
        "outcome": topic["outcome"],
        "observed_samples": topic["observed_samples"],
        "sample_checked": topic["sample_checked"],
    }
    action_doc = None
    if action is not None:
        action_doc = {
            "name": action["name"],
            "type": action["type"],
            "observed": action["observed"],
            "outcome": action["outcome"],
        }
    return {
        "schema_version": 1,
        "tool": "ros2-demo-doctor",
        "case_id": case_id,
        "checklist_version": version,
        "passed": result["passed"],
        "result": "pass" if result["passed"] else "fail",
        "scope": SCOPE_TEXT,
        "checks": {
            "node": {
                "name": node["name"],
                "observed": node["observed"],
                "outcome": node["outcome"],
            },
            "topic": topic_doc,
            "action_server": action_doc,
        },
        "limits": {
            "discovery_grace_s": grace,
            "sample_wait_s": sample_wait,
            "subscriber_qos": dict(SUBSCRIBER_QOS),
        },
        "repro": repro,
    }


def render_json(
    checklist: dict[str, Any], repro: str, result: dict[str, Any]
) -> str:
    document = _json_document(checklist, repro, result)
    return json.dumps(document, indent=2, sort_keys=True, ensure_ascii=True) + "\n"


def render_junit(
    checklist: dict[str, Any], repro: str, result: dict[str, Any]
) -> str:
    document = _json_document(checklist, repro, result)
    failed = not result["passed"]
    suite = ET.Element(
        "testsuite",
        {
            "name": "ros2-demo-doctor",
            "tests": "1",
            "failures": "1" if failed else "0",
            "errors": "0",
            "skipped": "0",
        },
    )
    testcase = ET.SubElement(
        suite,
        "testcase",
        {"classname": "ros2-demo-doctor", "name": document["case_id"]},
    )
    if failed:
        failure = ET.SubElement(
            testcase,
            "failure",
            {
                "message": "one or more stated checks were not met",
                "type": "ChecklistFailure",
            },
        )
        failure.text = render_markdown(checklist, repro, result)
    output = ET.SubElement(testcase, "system-out")
    output.text = json.dumps(document, sort_keys=True, ensure_ascii=True)
    ET.indent(suite, space="  ")
    body = ET.tostring(suite, encoding="unicode", short_empty_elements=False)
    return f'<?xml version="1.0" encoding="UTF-8"?>\n{body}\n'


def render_receipt(
    receipt_format: str,
    checklist: dict[str, Any],
    repro: str,
    result: dict[str, Any],
) -> str:
    if receipt_format == "markdown":
        return render_markdown(checklist, repro, result)
    if receipt_format == "json":
        return render_json(checklist, repro, result)
    if receipt_format == "junit":
        return render_junit(checklist, repro, result)
    raise InputError(f"unsupported receipt format '{receipt_format}'")


def render_summary(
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


def write_receipt(target: Path, content: str) -> None:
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
