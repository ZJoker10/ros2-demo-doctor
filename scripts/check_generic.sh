#!/usr/bin/env bash
# Launch the tiny generic fixture and run one checklist against it in the same
# isolated loopback-only sandbox.
# usage: scripts/check_generic.sh <checklist> <receipt> [healthy|broken] [startup_delay_s]
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

if [[ $# -lt 2 || $# -gt 4 ]]; then
  echo "usage: scripts/check_generic.sh <checklist> <receipt> [healthy|broken] [startup_delay_s]" >&2
  exit 2
fi

checklist="$1"
receipt="$2"
mode="${3:-healthy}"
delay="${4:-0}"

case "$mode" in
  healthy|broken) ;;
  *) echo "mode must be healthy or broken" >&2; exit 2 ;;
esac

for token in "$checklist" "$receipt"; do
  if [[ ! "$token" =~ ^[A-Za-z0-9_./-]+$ || "$token" == /* || "$token" == *..* ]]; then
    echo "checklist and receipt must be relative paths inside the repository root" >&2
    exit 2
  fi
done
if [[ ! "$delay" =~ ^[0-9]+([.][0-9]+)?$ ]]; then
  echo "startup delay must be a non-negative number" >&2
  exit 2
fi

repro_receipt="receipts/repro_$(basename "$receipt")"
repro="scripts/check_generic.sh $checklist $repro_receipt $mode"
if [[ "$delay" != "0" && "$delay" != "0.0" ]]; then
  repro="$repro $delay"
fi

exec "$ROOT/scripts/sandbox.sh" -- /usr/bin/bash -c '
  set -euo pipefail
  mode="$1"; checklist="$2"; receipt="$3"; repro="$4"; delay="$5"

  fixture_log="$(mktemp /tmp/demo_doctor_fixture.XXXXXX.log)"
  fixture_pid=""
  cleanup() {
    if [[ -n "$fixture_pid" ]]; then
      kill "$fixture_pid" 2>/dev/null || true
      wait "$fixture_pid" 2>/dev/null || true
    fi
    rm -f "$fixture_log"
  }
  trap cleanup EXIT

  /usr/bin/python3.12 fixture_generic.py --mode "$mode" --startup-delay-s "$delay" \
    >"$fixture_log" 2>&1 &
  fixture_pid=$!

  set +e
  /usr/bin/python3.12 doctor.py --checklist "$checklist" --receipt "$receipt" --repro "$repro"
  rc=$?
  set -e
  exit "$rc"
' bash "$mode" "$checklist" "$receipt" "$repro" "$delay"
