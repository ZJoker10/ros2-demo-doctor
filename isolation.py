"""Fail-closed preflight wrapper and legacy CLI entry point."""

from __future__ import annotations

import sys
from pathlib import Path

from ros2_demo_doctor.isolation import (
    BLOCKED_ENV_VARS,
    MAX_DOMAIN_ID,
    MIN_DOMAIN_ID,
    REQUIRED_RMW,
    IsolationError,
    preflight_line,
    require_isolation,
)


def repo_root() -> Path:
    return Path(__file__).resolve().parent


def main() -> int:
    try:
        info = require_isolation()
    except IsolationError as exc:
        print(f"ISOLATION ERROR: {exc}", file=sys.stderr)
        return 2
    print(preflight_line(info))
    return 0


__all__ = [
    "BLOCKED_ENV_VARS",
    "IsolationError",
    "MAX_DOMAIN_ID",
    "MIN_DOMAIN_ID",
    "REQUIRED_RMW",
    "main",
    "preflight_line",
    "repo_root",
    "require_isolation",
]


if __name__ == "__main__":
    raise SystemExit(main())
