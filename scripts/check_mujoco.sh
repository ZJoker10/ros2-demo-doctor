#!/usr/bin/env bash
# Launch the existing headless MuJoCo physics simulation and run one checklist
# against it in the same isolated loopback-only sandbox. No action goals or
# commands are sent by the checker.
# usage: scripts/check_mujoco.sh <checklist> <receipt>
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

if [[ $# -ne 2 ]]; then
  echo "usage: scripts/check_mujoco.sh <checklist> <receipt>" >&2
  exit 2
fi

checklist="$1"
receipt="$2"

if [[ -z "${ARM_OVERLAY_SETUP:-}" ]]; then
  echo "ARM_OVERLAY_SETUP must point to a ROS 2 setup.bash providing ik_arm and ik_sim" >&2
  exit 2
fi
if [[ ! -f "$ARM_OVERLAY_SETUP" ]]; then
  echo "ARM_OVERLAY_SETUP does not name a readable file: $ARM_OVERLAY_SETUP" >&2
  exit 2
fi
if [[ -z "${IK_SIM_PYTHON:-}" ]]; then
  echo "IK_SIM_PYTHON must point to a Python interpreter with the simulator dependencies" >&2
  exit 2
fi
if [[ ! -x "$IK_SIM_PYTHON" ]]; then
  echo "IK_SIM_PYTHON does not name an executable file: $IK_SIM_PYTHON" >&2
  exit 2
fi
export ARM_OVERLAY_SETUP IK_SIM_PYTHON

for token in "$checklist" "$receipt"; do
  if [[ ! "$token" =~ ^[A-Za-z0-9_./-]+$ || "$token" == /* || "$token" == *..* ]]; then
    echo "checklist and receipt must be relative paths inside the repository root" >&2
    exit 2
  fi
done

repro_receipt="receipts/repro_$(basename "$receipt")"
repro="scripts/check_mujoco.sh $checklist $repro_receipt"

exec "$ROOT/scripts/sandbox.sh" --with-arm-overlay -- /usr/bin/bash -c '
  set -euo pipefail
  checklist="$1"; receipt="$2"; repro="$3"

  launch_log="$(mktemp /tmp/demo_doctor_mujoco.XXXXXX.log)"
  launch_pid=""
  cleanup() {
    if [[ -n "$launch_pid" ]]; then
      kill -INT "$launch_pid" 2>/dev/null || true
      sleep 0.4
      kill -TERM "$launch_pid" 2>/dev/null || true
      wait "$launch_pid" 2>/dev/null || true
    fi
    rm -f "$launch_log"
  }
  trap cleanup EXIT

  ros2 launch ik_sim ik_arm_with_mujoco.launch.py mode:=physics render_mode:=none \
    >"$launch_log" 2>&1 &
  launch_pid=$!

  set +e
  /usr/bin/python3.12 doctor.py --checklist "$checklist" --receipt "$receipt" --repro "$repro"
  rc=$?
  set -e
  exit "$rc"
' bash "$checklist" "$receipt" "$repro"
