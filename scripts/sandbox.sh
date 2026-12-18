#!/usr/bin/env bash
# Run one command inside a fresh, loopback-only network namespace.
# The isolation preflight runs before the command (and therefore before any
# ROS process launched by that command).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
WITH_ARM_OVERLAY=0
if [[ ${1:-} == "--with-arm-overlay" ]]; then
  WITH_ARM_OVERLAY=1
  shift
fi
if [[ ${1:-} == "--" ]]; then
  shift
fi

if [[ $# -eq 0 ]]; then
  echo "usage: scripts/sandbox.sh [--with-arm-overlay] -- <command...>" >&2
  exit 2
fi

# Optional ROS 2 overlay for the MuJoCo example. It is supplied by the caller
# so the repository contains no machine-specific workspace path.
OVERLAY_MOUNT=()
if [[ "$WITH_ARM_OVERLAY" == "1" ]]; then
  if [[ -z "${ARM_OVERLAY_SETUP:-}" ]]; then
    echo "ARM_OVERLAY_SETUP must point to the ROS 2 setup.bash providing ik_arm and ik_sim" >&2
    exit 2
  fi
  if [[ ! -f "$ARM_OVERLAY_SETUP" ]]; then
    echo "ARM_OVERLAY_SETUP does not name a readable file: $ARM_OVERLAY_SETUP" >&2
    exit 2
  fi
  OVERLAY_DIR="$(dirname "$ARM_OVERLAY_SETUP")"
  # /tmp is replaced with a private tmpfs inside the sandbox. Re-expose the
  # overlay read-only when it lives under /tmp so it remains sourceable.
  if [[ "$OVERLAY_DIR" == /tmp/* ]]; then
    OVERLAY_MOUNT=(--ro-bind "$OVERLAY_DIR" "$OVERLAY_DIR")
  fi
fi

# Fixed, dedicated local-only test boundary.
export ROS_DOMAIN_ID=197
export RMW_IMPLEMENTATION=rmw_fastrtps_cpp
export ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST
unset ROS_LOCALHOST_ONLY ROS_STATIC_PEERS ROS_DISCOVERY_SERVER FASTRTPS_DEFAULT_PROFILES_FILE FASTDDS_BUILTIN_TRANSPORTS || true
export ROS_LOG_DIR=/tmp/ros_logs
export PYTHONDONTWRITEBYTECODE=1

exec bwrap --die-with-parent --unshare-user --unshare-net --unshare-pid \
  --uid 0 --gid 0 --cap-add CAP_NET_ADMIN \
  --ro-bind / / --dev /dev --proc /proc --tmpfs /tmp \
  "${OVERLAY_MOUNT[@]}" \
  --bind "$ROOT" "$ROOT" \
  --chdir "$ROOT" \
  /usr/bin/bash -c '
    set -euo pipefail
    ip link set lo up
    mkdir -p "$ROS_LOG_DIR"
    set +u
    # shellcheck disable=SC1091
    source /opt/ros/jazzy/setup.bash
    if [[ "$1" == "1" ]]; then
      # shellcheck disable=SC1091
      source "$ARM_OVERLAY_SETUP"
    fi
    set -u
    shift
    # Verify loopback-only boundary and selected RMW before anything starts.
    /usr/bin/python3.12 ./isolation.py
    exec "$@"
  ' bash "$WITH_ARM_OVERLAY" "$@"
