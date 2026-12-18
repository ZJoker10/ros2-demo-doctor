from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from ros2_demo_doctor.errors import InputError
from ros2_demo_doctor.receipt import (
    render_json,
    render_junit,
    render_markdown,
    render_receipt,
    render_summary,
    write_receipt,
)


def checklist() -> dict:
    return {
        "checklist_version": 1,
        "case_id": "generic-fixture-healthy",
        "discovery_grace_s": 2.0,
        "sample_wait_s": 1.2,
        "expect": {
            "node": "/demo_doctor_fixture",
            "topic": {
                "name": "/demo_doctor/state",
                "type": "std_msgs/msg/String",
                "fresh_sample": True,
                "min_samples": 3,
            },
            "action_server": {
                "name": "/demo_doctor_action",
                "type": "example_interfaces/action/Fibonacci",
            },
        },
    }


def result(*, passed: bool = True, samples: int = 3) -> dict:
    return {
        "passed": passed,
        "checks": {
            "node": {
                "name": "/demo_doctor_fixture",
                "observed": "present" if passed else "not observed during discovery grace",
                "outcome": "present" if passed else "missing_node",
            },
            "topic": {
                "name": "/demo_doctor/state",
                "type": "std_msgs/msg/String",
                "fresh_sample": True,
                "min_samples": 3,
                "observed": "advertised with expected type; new samples observed: 3",
                "outcome": "new_samples_observed" if passed else "advertised_no_new_samples",
                "observed_samples": samples,
                "sample_checked": True,
            },
            "action_server": {
                "name": "/demo_doctor_action",
                "type": "example_interfaces/action/Fibonacci",
                "observed": "action server present with expected type",
                "outcome": "server_present",
            },
        },
    }


REPRO = (
    "scripts/check_generic.sh checklists/generic_fixture_healthy_v1.yaml "
    "receipts/repro_healthy.md healthy"
)


def test_markdown_receipt_is_deterministic_and_allowlisted() -> None:
    first = render_markdown(checklist(), REPRO, result())
    second = render_markdown(checklist(), REPRO, result())
    assert first == second
    assert "`new_samples_observed`" in first
    assert "New samples observed: `3`" in first
    assert "`server_present`" in first
    assert "`BEST_EFFORT`, `VOLATILE`, `KEEP_LAST(10)`" in first
    assert REPRO in first


def test_json_receipt_structure_is_deterministic() -> None:
    first = render_json(checklist(), REPRO, result())
    second = render_json(checklist(), REPRO, result())
    assert first == second
    document = json.loads(first)
    assert document["tool"] == "ros2-demo-doctor"
    assert document["schema_version"] == 1
    assert document["case_id"] == "generic-fixture-healthy"
    assert document["passed"] is True
    assert document["result"] == "pass"
    assert document["checks"]["topic"]["observed_samples"] == 3
    assert document["limits"]["discovery_grace_s"] == 2.0
    assert document["limits"]["subscriber_qos"]["durability"] == "VOLATILE"
    assert document["repro"] == REPRO
    assert set(document) == {
        "schema_version",
        "tool",
        "case_id",
        "checklist_version",
        "passed",
        "result",
        "scope",
        "checks",
        "limits",
        "repro",
    }


def test_junit_success_and_failure_documents() -> None:
    passed_xml = render_junit(checklist(), REPRO, result())
    root = ET.fromstring(passed_xml)
    assert root.tag == "testsuite"
    assert root.attrib["tests"] == "1"
    assert root.attrib["failures"] == "0"
    testcase = root.find("testcase")
    assert testcase is not None
    assert testcase.attrib["name"] == "generic-fixture-healthy"
    assert testcase.find("failure") is None

    failed_xml = render_junit(checklist(), REPRO, result(passed=False, samples=0))
    failed_root = ET.fromstring(failed_xml)
    assert failed_root.attrib["failures"] == "1"
    failure = failed_root.find("./testcase/failure")
    assert failure is not None
    assert "one or more stated checks were not met" in failure.attrib["message"]
    assert "advertised_no_new_samples" in (failure.text or "")


def test_render_receipt_dispatch_rejects_unknown() -> None:
    with pytest.raises(InputError, match="unsupported receipt format"):
        render_receipt("yaml", checklist(), REPRO, result())


def test_render_summary_includes_required_counts() -> None:
    summary = render_summary(checklist(), "receipts/r.md", result())
    assert summary.startswith("PASS case=generic-fixture-healthy")
    assert "required=3, observed=3, window=1.2s" in summary
    assert "action=/demo_doctor_action:server_present" in summary


def test_write_receipt_refuses_to_clobber(tmp_path: Path) -> None:
    target = tmp_path / "receipt.md"
    write_receipt(target, "one\n")
    assert target.read_text(encoding="utf-8") == "one\n"
    with pytest.raises(InputError, match="already exists"):
        write_receipt(target, "two\n")
    assert target.read_text(encoding="utf-8") == "one\n"
