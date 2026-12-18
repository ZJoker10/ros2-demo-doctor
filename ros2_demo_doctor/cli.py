"""Command-line interface for the ROS 2 Demo Doctor."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__
from .errors import InputError, RunError
from .graph import resolve_expected_types, run_checklist
from .isolation import IsolationError, require_isolation
from .receipt import (
    infer_format,
    render_receipt,
    render_summary,
    write_receipt,
)
from .schema import (
    RECEIPT_EXTENSIONS,
    RECEIPT_FORMATS,
    load_checklist,
    validate_receipt_target,
    validate_repro,
)


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ros2-demo-doctor",
        description="Bounded read-only ROS 2 graph checklist checker",
    )
    parser.add_argument(
        "--version", action="version", version=f"%(prog)s {__version__}"
    )
    parser.add_argument("--checklist", required=True, help="YAML checklist path")
    parser.add_argument("--receipt", required=True, help="new receipt path")
    parser.add_argument(
        "--repro",
        default=None,
        help="copyable relative repro command to include in the receipt",
    )
    parser.add_argument(
        "--format",
        choices=RECEIPT_FORMATS,
        default=None,
        help="receipt format (default: inferred from receipt extension, else markdown)",
    )
    parser.add_argument(
        "--root",
        default=None,
        help="project root containing checklists and receipts (default: current directory)",
    )
    return parser


def _default_repro(
    checklist_rel: str, case_id: str, receipt_format: str
) -> str:
    ext = RECEIPT_EXTENSIONS[receipt_format]
    return (
        "scripts/sandbox.sh python3.12 doctor.py "
        f"--checklist {checklist_rel} "
        f"--receipt receipts/repro_{case_id}.{ext}"
    )


def main(argv: list[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    try:
        root = (
            Path(args.root).resolve()
            if args.root is not None
            else Path.cwd().resolve()
        )
        if not root.is_dir():
            raise InputError("repository root is not a directory")
        receipt_format = infer_format(args.receipt, args.format)
        checklist, checklist_rel = load_checklist(root, args.checklist)
        receipt_target, receipt_rel = validate_receipt_target(root, args.receipt)
        if args.repro is None:
            fallback_repro = _default_repro(
                checklist_rel, checklist["case_id"], receipt_format
            )
            repro = validate_repro(fallback_repro)
        else:
            repro = validate_repro(args.repro)
    except InputError as exc:
        print(f"INVALID: {exc}", file=sys.stderr)
        return 2

    try:
        require_isolation()
    except IsolationError as exc:
        print(f"ERROR: unevaluable check: {exc}", file=sys.stderr)
        return 2

    try:
        topic_cls = resolve_expected_types(checklist)
        result = run_checklist(checklist, topic_cls)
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

    content = render_receipt(receipt_format, checklist, repro, result)
    try:
        write_receipt(receipt_target, content)
    except InputError as exc:
        print(f"INVALID: {exc}", file=sys.stderr)
        return 2
    except RunError as exc:
        print(f"ERROR: unevaluable check: {exc}", file=sys.stderr)
        return 2

    print(render_summary(checklist, receipt_rel, result))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
