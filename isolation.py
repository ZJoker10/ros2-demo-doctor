"""Fail-closed preflight for the ROS 2 Demo Doctor.

This module verifies that the Python process is running inside an isolated
local ROS 2 environment before any rclpy context is initialized:

* a dedicated, non-default ROS_DOMAIN_ID is set;
* Jazzy's automatic discovery range is restricted to LOCALHOST;
* the selected RMW is rmw_fastrtps_cpp and no remote discovery override is set;
* the current network namespace contains only the loopback interface, and that
  interface is UP.

The bundled wrappers create that loopback-only namespace with unprivileged
bubblewrap (bwrap). If any condition is missing, callers must refuse to start.
"""

from __future__ import annotations

import os
import socket
import subprocess
from pathlib import Path
from shutil import which

REQUIRED_RMW = "rmw_fastrtps_cpp"
MIN_DOMAIN_ID = 1
MAX_DOMAIN_ID = 232
BLOCKED_ENV_VARS = (
    "ROS_STATIC_PEERS",
    "ROS_DISCOVERY_SERVER",
    "FASTRTPS_DEFAULT_PROFILES_FILE",
    "FASTDDS_BUILTIN_TRANSPORTS",
)


class IsolationError(RuntimeError):
    """The required local-only ROS 2 boundary could not be verified."""


def _env(name: str) -> str:
    return os.environ.get(name, "").strip()


def _check_loopback_interface() -> list[str]:
    try:
        interfaces = sorted(name for _, name in socket.if_nameindex())
    except OSError as exc:
        raise IsolationError("unable to enumerate network interfaces") from exc
    if interfaces != ["lo"]:
        raise IsolationError(
            "loopback-only network namespace required; "
            f"interfaces present: {', '.join(interfaces) or 'none'}"
        )

    ip = which("ip")
    if ip is None:
        raise IsolationError("ip command unavailable for loopback interface check")
    try:
        proc = subprocess.run(
            [ip, "-o", "link", "show", "dev", "lo"],
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise IsolationError("unable to inspect loopback interface state") from exc
    if proc.returncode != 0 or "<" not in proc.stdout or ">" not in proc.stdout:
        raise IsolationError("unable to inspect loopback interface state")
    flags = proc.stdout.split("<", 1)[1].split(">", 1)[0].split(",")
    if "UP" not in flags:
        raise IsolationError("loopback interface lo is not UP")
    return interfaces


def require_isolation() -> dict[str, object]:
    """Verify the local-only environment; raise IsolationError on failure."""
    raw_domain = _env("ROS_DOMAIN_ID")
    if not raw_domain.isdigit():
        raise IsolationError("ROS_DOMAIN_ID must be set to a dedicated value 1..232")
    domain_id = int(raw_domain)
    if not (MIN_DOMAIN_ID <= domain_id <= MAX_DOMAIN_ID):
        raise IsolationError("ROS_DOMAIN_ID must be a dedicated value 1..232")

    if _env("RMW_IMPLEMENTATION") != REQUIRED_RMW:
        raise IsolationError(f"RMW_IMPLEMENTATION must be {REQUIRED_RMW}")
    if _env("ROS_AUTOMATIC_DISCOVERY_RANGE") != "LOCALHOST":
        raise IsolationError(
            "ROS_AUTOMATIC_DISCOVERY_RANGE must be LOCALHOST"
        )
    for name in BLOCKED_ENV_VARS:
        if _env(name):
            raise IsolationError(f"{name} must not be set for an isolated check")

    interfaces = _check_loopback_interface()

    try:
        from rclpy.utilities import get_rmw_implementation_identifier
    except Exception as exc:
        raise IsolationError(
            "ROS 2 Python environment is unavailable; source the Jazzy setup"
        ) from exc
    try:
        selected_rmw = get_rmw_implementation_identifier()
    except Exception as exc:
        raise IsolationError("could not verify the selected RMW") from exc
    if selected_rmw != REQUIRED_RMW:
        raise IsolationError(f"selected RMW is not {REQUIRED_RMW}")

    return {
        "domain_id": domain_id,
        "discovery_range": "LOCALHOST",
        "rmw": selected_rmw,
        "interfaces": interfaces,
    }


def preflight_line(info: dict[str, object]) -> str:
    """Return a short, non-sensitive description of the verified boundary."""
    return (
        "PREFLIGHT PASS: loopback-only network namespace (lo UP); "
        f"dedicated ROS_DOMAIN_ID={info['domain_id']}; "
        "ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST; "
        f"RMW={info['rmw']}"
    )


def repo_root() -> Path:
    return Path(__file__).resolve().parent


def main() -> int:
    import sys

    try:
        info = require_isolation()
    except IsolationError as exc:
        print(f"ISOLATION ERROR: {exc}", file=sys.stderr)
        return 2
    print(preflight_line(info))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
