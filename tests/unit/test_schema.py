from __future__ import annotations

import os
from pathlib import Path

import pytest
import yaml

from ros2_demo_doctor.errors import InputError
from ros2_demo_doctor.receipt import infer_format
from ros2_demo_doctor.schema import (
    MAX_CHECKLIST_BYTES,
    UniqueKeyLoader,
    load_checklist,
    parse_checklist_document,
    resolve_inside_root,
    validate_receipt_target,
    validate_repro,
)

VALID = """
checklist_version: 1
case_id: generic-fixture-healthy
discovery_grace_s: 2.0
sample_wait_s: 1.2
expect:
  node: /demo_doctor_fixture
  topic:
    name: /demo_doctor/state
    type: std_msgs/msg/String
    fresh_sample: true
    min_samples: 3
  action_server:
    name: /demo_doctor_action
    type: example_interfaces/action/Fibonacci
"""


def valid_doc() -> dict:
    return yaml.safe_load(VALID)


def test_parse_valid_document_normalizes() -> None:
    parsed = parse_checklist_document(valid_doc())
    assert parsed["case_id"] == "generic-fixture-healthy"
    assert parsed["discovery_grace_s"] == 2.0
    assert parsed["expect"]["node"] == "/demo_doctor_fixture"
    assert parsed["expect"]["topic"]["min_samples"] == 3
    assert parsed["expect"]["action_server"]["type"] == (
        "example_interfaces/action/Fibonacci"
    )


def test_duplicate_keys_rejected() -> None:
    with pytest.raises(InputError, match="duplicate checklist key"):
        yaml.load("checklist_version: 1\nchecklist_version: 1\n", Loader=UniqueKeyLoader)


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        ("checklist_version: 1", "checklist_version: 2", "unsupported checklist_version"),
        ("case_id: generic-fixture-healthy", "case_id: '../bad'", "case_id must match"),
        ("discovery_grace_s: 2.0", "discovery_grace_s: 0.1", "discovery_grace_s"),
        ("sample_wait_s: 1.2", "sample_wait_s: 11", "sample_wait_s"),
        ("min_samples: 3", "min_samples: 0", "min_samples"),
        ("min_samples: 3", "min_samples: true", "min_samples"),
        ("fresh_sample: true", "fresh_sample: 'yes'", "fresh_sample"),
        ("node: /demo_doctor_fixture", "node: relative", "expect.node"),
        (
            "type: std_msgs/msg/String",
            "type: std_msgs/action/String",
            "expect.topic.type",
        ),
        (
            "type: example_interfaces/action/Fibonacci",
            "type: example_interfaces/msg/Fibonacci",
            "expect.action_server.type",
        ),
        ("name: /demo_doctor/state", "name: /bad//name", "expect.topic.name"),
    ],
)
def test_parse_rejects_invalid_values(old: str, new: str, message: str) -> None:
    text = VALID.replace(old, new)
    doc = yaml.safe_load(text)
    with pytest.raises(InputError, match=message):
        parse_checklist_document(doc)


@pytest.mark.parametrize(
    ("key", "value", "message"),
    [
        ("unknown_top", 1, "unsupported key"),
        ("expect.extra", 1, "unsupported key"),
    ],
)
def test_parse_rejects_unknown_keys(key: str, value: int, message: str) -> None:
    doc = valid_doc()
    if key == "expect.extra":
        doc["expect"]["extra"] = value
    else:
        doc[key] = value
    with pytest.raises(InputError, match=message):
        parse_checklist_document(doc)


def test_min_samples_requires_fresh_sample() -> None:
    doc = valid_doc()
    doc["expect"]["topic"]["fresh_sample"] = False
    with pytest.raises(InputError, match="requires fresh_sample: true"):
        parse_checklist_document(doc)


def test_non_finite_and_boolean_numbers_rejected() -> None:
    doc = valid_doc()
    doc["discovery_grace_s"] = float("nan")
    with pytest.raises(InputError, match="finite number"):
        parse_checklist_document(doc)
    doc = valid_doc()
    doc["sample_wait_s"] = True
    with pytest.raises(InputError, match="finite number"):
        parse_checklist_document(doc)


def test_missing_required_keys_rejected() -> None:
    for key in ("checklist_version", "case_id", "discovery_grace_s", "expect"):
        doc = valid_doc()
        del doc[key]
        with pytest.raises(InputError):
            parse_checklist_document(doc)


def test_load_checklist_valid_and_relative(tmp_path: Path) -> None:
    (tmp_path / "checklists").mkdir()
    (tmp_path / "checklists" / "ok.yaml").write_text(VALID, encoding="utf-8")
    checklist, rel = load_checklist(tmp_path, "checklists/ok.yaml")
    assert checklist["case_id"] == "generic-fixture-healthy"
    assert rel == "checklists/ok.yaml"


def test_load_checklist_rejects_outside_root(tmp_path: Path) -> None:
    outside = tmp_path.parent / "outside-demo-doctor.yaml"
    outside.write_text(VALID, encoding="utf-8")
    root = tmp_path / "root"
    root.mkdir()
    with pytest.raises(InputError, match="inside the repository root"):
        load_checklist(root, "../outside-demo-doctor.yaml")
    outside.unlink()


def test_load_checklist_rejects_symlink_escape(tmp_path: Path) -> None:
    root = tmp_path / "root"
    root.mkdir()
    outside = tmp_path / "outside.yaml"
    outside.write_text(VALID, encoding="utf-8")
    link = root / "link.yaml"
    link.symlink_to(outside)
    with pytest.raises(InputError, match="inside the repository root"):
        load_checklist(root, "link.yaml")


def test_load_checklist_rejects_oversized_and_invalid_utf8(tmp_path: Path) -> None:
    big = tmp_path / "big.yaml"
    big.write_text(" " * (MAX_CHECKLIST_BYTES + 1), encoding="utf-8")
    with pytest.raises(InputError, match="too large"):
        load_checklist(tmp_path, "big.yaml")
    bad = tmp_path / "bad.yaml"
    bad.write_bytes(b"\xff\xfe")
    with pytest.raises(InputError, match="cannot be read"):
        load_checklist(tmp_path, "bad.yaml")


def test_receipt_target_validation(tmp_path: Path) -> None:
    (tmp_path / "receipts").mkdir()
    target, rel = validate_receipt_target(tmp_path, "receipts/new.md")
    assert target == (tmp_path / "receipts/new.md").resolve()
    assert rel == "receipts/new.md"

    existing = tmp_path / "receipts" / "existing.md"
    existing.write_text("keep", encoding="utf-8")
    with pytest.raises(InputError, match="already exists"):
        validate_receipt_target(tmp_path, "receipts/existing.md")

    broken = tmp_path / "receipts" / "broken.md"
    broken.symlink_to(tmp_path / "receipts" / "missing-target.md")
    with pytest.raises(InputError, match="already exists"):
        validate_receipt_target(tmp_path, "receipts/broken.md")

    with pytest.raises(InputError, match="parent directory"):
        validate_receipt_target(tmp_path, "missing/new.md")
    with pytest.raises(InputError, match="inside the repository root"):
        validate_receipt_target(tmp_path, "/tmp/outside.md")


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "scripts/check_generic.sh /etc/passwd",
        "scripts/check_generic.sh ../escape",
        "scripts/check_generic.sh a;rm",
        "scripts/check_generic.sh a\nrm",
        "scripts/check_generic.sh a  double-space",
        "../scripts/check_generic.sh a",
        "scripts/check_generic.sh " + "a" * 240,
    ],
)
def test_validate_repro_rejects_unsafe(raw: str) -> None:
    with pytest.raises(InputError):
        validate_repro(raw)


def test_validate_repro_accepts_expected_format() -> None:
    raw = (
        "scripts/check_generic.sh checklists/generic_fixture_healthy_v1.yaml "
        "receipts/repro_healthy.md healthy 0.8"
    )
    assert validate_repro(raw) == raw


def test_infer_format() -> None:
    assert infer_format("receipts/a.md", None) == "markdown"
    assert infer_format("receipts/a.json", None) == "json"
    assert infer_format("receipts/a.xml", None) == "junit"
    assert infer_format("receipts/a.txt", None) == "markdown"
    assert infer_format("receipts/a.txt", "json") == "json"
    with pytest.raises(InputError, match="unsupported receipt format"):
        infer_format("receipts/a.md", "yaml")


def test_resolve_inside_root_rejects_root_itself(tmp_path: Path) -> None:
    with pytest.raises(InputError, match="must name a file"):
        resolve_inside_root(tmp_path, ".", "checklist")
    assert os.path.isdir(tmp_path)
