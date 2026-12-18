from __future__ import annotations

import json
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from ros2_demo_doctor import __version__, cli


def fake_result(passed: bool = True) -> dict:
    return {
        "passed": passed,
        "checks": {
            "node": {
                "name": "/demo_doctor_fixture",
                "observed": "present",
                "outcome": "present",
            },
            "topic": {
                "name": "/demo_doctor/state",
                "type": "std_msgs/msg/String",
                "fresh_sample": True,
                "min_samples": 1,
                "observed": "advertised with expected type; new samples observed: 1",
                "outcome": "new_samples_observed",
                "observed_samples": 1,
                "sample_checked": True,
            },
            "action_server": None,
        },
    }


CHECKLIST = """
checklist_version: 1
case_id: cli-test
discovery_grace_s: 1.0
sample_wait_s: 0.5
expect:
  node: /demo_doctor_fixture
  topic:
    name: /demo_doctor/state
    type: std_msgs/msg/String
    fresh_sample: true
"""


def setup_root(tmp_path: Path) -> Path:
    (tmp_path / "checklists").mkdir()
    (tmp_path / "receipts").mkdir()
    (tmp_path / "checklists" / "ok.yaml").write_text(CHECKLIST, encoding="utf-8")
    return tmp_path


def test_version_flag(tmp_path: Path) -> None:
    proc = subprocess.run(
        [sys.executable, "doctor.py", "--version"],
        cwd=Path(__file__).resolve().parents[2],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0
    assert __version__ in proc.stdout


def test_cli_renders_json_and_infers_format(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = setup_root(tmp_path)
    monkeypatch.setattr(cli, "require_isolation", lambda: {})
    monkeypatch.setattr(cli, "resolve_expected_types", lambda checklist: object())
    monkeypatch.setattr(cli, "run_checklist", lambda checklist, topic_cls: fake_result())

    rc = cli.main(
        [
            "--root",
            str(root),
            "--checklist",
            "checklists/ok.yaml",
            "--receipt",
            "receipts/out.json",
        ]
    )
    assert rc == 0
    document = json.loads((root / "receipts" / "out.json").read_text(encoding="utf-8"))
    assert document["case_id"] == "cli-test"
    assert document["repro"].endswith("receipts/repro_cli-test.json")


def test_cli_renders_junit_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    root = setup_root(tmp_path)
    monkeypatch.setattr(cli, "require_isolation", lambda: {})
    monkeypatch.setattr(cli, "resolve_expected_types", lambda checklist: object())
    monkeypatch.setattr(
        cli, "run_checklist", lambda checklist, topic_cls: fake_result(passed=False)
    )

    rc = cli.main(
        [
            "--root",
            str(root),
            "--checklist",
            "checklists/ok.yaml",
            "--receipt",
            "receipts/out.xml",
            "--format",
            "junit",
        ]
    )
    assert rc == 1
    xml_root = ET.fromstring((root / "receipts" / "out.xml").read_text(encoding="utf-8"))
    assert xml_root.attrib["failures"] == "1"
    assert "FAIL case=cli-test" in capsys.readouterr().out


def test_cli_invalid_checklist_writes_no_receipt(tmp_path: Path) -> None:
    root = setup_root(tmp_path)
    (root / "checklists" / "bad.yaml").write_text("checklist_version: 1\n", encoding="utf-8")
    rc = cli.main(
        [
            "--root",
            str(root),
            "--checklist",
            "checklists/bad.yaml",
            "--receipt",
            "receipts/out.md",
        ]
    )
    assert rc == 2
    assert not (root / "receipts" / "out.md").exists()


def test_cli_rejects_bad_format_before_touching_receipt(tmp_path: Path) -> None:
    root = setup_root(tmp_path)
    with pytest.raises(SystemExit) as excinfo:
        cli.main(
            [
                "--root",
                str(root),
                "--checklist",
                "checklists/ok.yaml",
                "--receipt",
                "receipts/out.md",
                "--format",
                "yaml",
            ]
        )
    assert excinfo.value.code == 2
    assert not (root / "receipts" / "out.md").exists()


def test_cli_requires_isolation_even_for_valid_input(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = setup_root(tmp_path)

    def fail() -> dict:
        raise cli.IsolationError("not isolated")

    monkeypatch.setattr(cli, "require_isolation", fail)
    rc = cli.main(
        [
            "--root",
            str(root),
            "--checklist",
            "checklists/ok.yaml",
            "--receipt",
            "receipts/out.md",
        ]
    )
    assert rc == 2
    assert not (root / "receipts" / "out.md").exists()


def test_cli_refuses_existing_receipt(tmp_path: Path) -> None:
    root = setup_root(tmp_path)
    (root / "receipts" / "out.md").write_text("existing\n", encoding="utf-8")
    rc = cli.main(
        [
            "--root",
            str(root),
            "--checklist",
            "checklists/ok.yaml",
            "--receipt",
            "receipts/out.md",
        ]
    )
    assert rc == 2
    assert (root / "receipts" / "out.md").read_text(encoding="utf-8") == "existing\n"
