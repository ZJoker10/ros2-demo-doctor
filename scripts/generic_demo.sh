#!/usr/bin/env bash
# Short before/after demo for the generic fixture.
# usage: scripts/generic_demo.sh <healthy|broken> <receipt>
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

if [[ $# -ne 2 ]]; then
  echo "usage: scripts/generic_demo.sh <healthy|broken> <receipt>" >&2
  exit 2
fi

mode="$1"
receipt="$2"
case "$mode" in
  healthy) checklist="checklists/generic_fixture_healthy_v1.yaml" ;;
  broken) checklist="checklists/generic_fixture_broken_v1.yaml" ;;
  *) echo "mode must be healthy or broken" >&2; exit 2 ;;
esac

exec "$ROOT/scripts/check_generic.sh" "$checklist" "$receipt" "$mode"
