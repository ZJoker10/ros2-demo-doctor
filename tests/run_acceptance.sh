#!/usr/bin/env bash
# Acceptance checks for ROS 2 Demo Doctor.
# Run from the repository root: tests/run_acceptance.sh
# The MuJoCo check runs only when ARM_OVERLAY_SETUP and IK_SIM_PYTHON are set.
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

OUT_REL="receipts/acceptance"
OUT="$ROOT/$OUT_REL"
rm -rf "$OUT"
mkdir -p "$OUT"

PASS_COUNT=0
FAIL_COUNT=0
SKIP_COUNT=0
LAST_OUTPUT=""
LAST_RC=0

ok() {
  PASS_COUNT=$((PASS_COUNT + 1))
  echo "ok $PASS_COUNT - $1"
}

skip() {
  SKIP_COUNT=$((SKIP_COUNT + 1))
  echo "skip $SKIP_COUNT - $1"
}

bad() {
  FAIL_COUNT=$((FAIL_COUNT + 1))
  echo "not ok - $1"
  if [[ -n "${LAST_OUTPUT:-}" ]]; then
    printf '%s\n' "$LAST_OUTPUT" | sed 's/^/    /' >&2
  fi
}

pass_if() {
  local label="$1"
  shift
  if "$@"; then
    ok "$label"
  else
    bad "$label"
  fi
}

run_expect() {
  local expected="$1"
  shift
  LAST_OUTPUT="$("$@" 2>&1)"
  LAST_RC=$?
  if [[ "$LAST_RC" -ne "$expected" ]]; then
    echo "expected exit $expected, got $LAST_RC: $*" >&2
    return 1
  fi
  return 0
}

receipt_has() {
  local file="$1"
  shift
  [[ -f "$file" ]] || { echo "missing receipt: $file"; return 1; }
  local needle
  for needle in "$@"; do
    if ! grep -Fq -- "$needle" "$file"; then
      echo "receipt $file missing: $needle"
      return 1
    fi
  done
  return 0
}

receipt_lacks() {
  local file="$1"
  shift
  [[ -f "$file" ]] || { echo "missing receipt: $file"; return 1; }
  local needle
  for needle in "$@"; do
    if grep -Fiq -- "$needle" "$file"; then
      echo "receipt $file unexpectedly contains: $needle"
      return 1
    fi
  done
  return 0
}

output_has() {
  local needle="$1"
  if [[ "$LAST_OUTPUT" != *"$needle"* ]]; then
    echo "output missing: $needle"
    return 1
  fi
  return 0
}

# 1. Healthy generic fixture: exit 0 with new samples.
if run_expect 0 scripts/check_generic.sh \
    checklists/generic_fixture_healthy_v1.yaml "$OUT_REL/healthy.md" healthy \
  && output_has "PASS case=generic-fixture-healthy" \
  && receipt_has "$OUT/healthy.md" \
      'Case ID: `generic-fixture-healthy`' \
      'Checklist version: `1`' \
      '`new_samples_observed`' \
      'New samples required: `1`' \
      'New samples observed: `1`' \
      '`server_present`' \
      'scripts/check_generic.sh checklists/generic_fixture_healthy_v1.yaml receipts/repro_healthy.md healthy'; then
  ok "healthy fixture returns 0 with one new sample and scrubbed receipt"
else
  bad "healthy fixture returns 0 with one new sample and scrubbed receipt"
fi

# 2. Broken generic fixture: exit 1 and advertised-but-no-samples observation.
if run_expect 1 scripts/generic_demo.sh broken "$OUT_REL/broken.md" \
  && output_has "FAIL case=generic-fixture-broken" \
  && output_has "advertised_no_new_samples" \
  && receipt_has "$OUT/broken.md" \
      'Case ID: `generic-fixture-broken`' \
      '`advertised_no_new_samples`' \
      'no new samples within the bounded window' \
      'New samples required: `1`' \
      'New samples observed: `0`' \
      '`server_present`' \
      'scripts/check_generic.sh checklists/generic_fixture_broken_v1.yaml receipts/repro_broken.md broken'; then
  ok "broken fixture returns 1 and reports advertised-no-new-samples"
else
  bad "broken fixture returns 1 and reports advertised-no-new-samples"
fi

# 3. Missing expected node is distinct.
if run_expect 1 scripts/check_generic.sh \
    tests/checklists/missing_node_v1.yaml "$OUT_REL/missing_node.md" healthy \
  && output_has "node=/demo_doctor_missing_node:missing_node" \
  && receipt_has "$OUT/missing_node.md" \
      'Case ID: `missing-node`' \
      '`missing_node`' \
      '`new_samples_observed`' \
      '`server_present`' \
    && receipt_lacks "$OUT/missing_node.md" '`missing_action_server`' '`wrong_topic_type`'; then
  ok "missing node is reported as missing_node (distinct from other failures)"
else
  bad "missing node is reported as missing_node (distinct from other failures)"
fi

# 4. Missing expected action server is distinct.
if run_expect 1 scripts/check_generic.sh \
    tests/checklists/missing_action_v1.yaml "$OUT_REL/missing_action.md" healthy \
  && output_has "action=/demo_doctor_missing_action:missing_action_server" \
  && receipt_has "$OUT/missing_action.md" \
      'Case ID: `missing-action-server`' \
      '`present`' \
      '`new_samples_observed`' \
      '`missing_action_server`' \
    && receipt_lacks "$OUT/missing_action.md" '`missing_node`' '`wrong_topic_type`'; then
  ok "missing action server is reported as missing_action_server (distinct)"
else
  bad "missing action server is reported as missing_action_server (distinct)"
fi

# 5. Wrong topic type is distinct and does not subscribe.
if run_expect 1 scripts/check_generic.sh \
    tests/checklists/wrong_topic_type_v1.yaml "$OUT_REL/wrong_type.md" healthy \
  && output_has "topic=/demo_doctor/state:wrong_topic_type" \
  && receipt_has "$OUT/wrong_type.md" \
      'Case ID: `wrong-topic-type`' \
      '`wrong_topic_type`' \
      'advertised as `std_msgs/msg/String`' \
      'not checked (topic missing or wrong type)' \
      '`server_present`' \
    && receipt_lacks "$OUT/wrong_type.md" '`missing_topic`' '`missing_action_server`'; then
  ok "wrong topic type is reported as wrong_topic_type (distinct)"
else
  bad "wrong topic type is reported as wrong_topic_type (distinct)"
fi

# 6. Missing topic is distinct too.
if run_expect 1 scripts/check_generic.sh \
    tests/checklists/missing_topic_v1.yaml "$OUT_REL/missing_topic.md" healthy \
  && output_has "topic=/demo_doctor_missing_topic:missing_topic" \
  && receipt_has "$OUT/missing_topic.md" \
      'Case ID: `missing-topic`' \
      '`missing_topic`' \
    && receipt_lacks "$OUT/missing_topic.md" '`wrong_topic_type`' '`missing_node`'; then
  ok "missing topic is reported as missing_topic (distinct)"
else
  bad "missing topic is reported as missing_topic (distinct)"
fi

# 7. Bad YAML returns 2 and writes no receipt.
BAD_REPRO="scripts/sandbox.sh python3.12 doctor.py --checklist tests/checklists/bad_yaml_v1.yaml --receipt receipts/repro_bad_yaml.md"
if run_expect 2 scripts/sandbox.sh -- /usr/bin/python3.12 doctor.py \
      --checklist tests/checklists/bad_yaml_v1.yaml \
      --receipt "$OUT_REL/bad_yaml.md" \
      --repro "$BAD_REPRO" \
  && output_has "INVALID: invalid YAML" \
  && [[ ! -e "$OUT/bad_yaml.md" ]]; then
  ok "bad YAML returns 2 and writes no receipt"
else
  bad "bad YAML returns 2 and writes no receipt"
fi

# 8. Unsupported out-of-bounds timeout returns 2 and writes no receipt.
UNSUPPORTED_REPRO="scripts/sandbox.sh python3.12 doctor.py --checklist tests/checklists/unsupported_timeout_v1.yaml --receipt receipts/repro_unsupported_timeout.md"
if run_expect 2 scripts/sandbox.sh -- /usr/bin/python3.12 doctor.py \
      --checklist tests/checklists/unsupported_timeout_v1.yaml \
      --receipt "$OUT_REL/unsupported_timeout.md" \
      --repro "$UNSUPPORTED_REPRO" \
  && output_has "INVALID: discovery_grace_s must be within" \
  && [[ ! -e "$OUT/unsupported_timeout.md" ]]; then
  ok "out-of-bounds timeout is rejected with exit 2"
else
  bad "out-of-bounds timeout is rejected with exit 2"
fi

# 9. Brief startup lag inside discovery grace passes.
if run_expect 0 scripts/check_generic.sh \
    checklists/generic_fixture_healthy_v1.yaml "$OUT_REL/healthy_lag.md" healthy 0.8 \
  && output_has "PASS case=generic-fixture-healthy" \
  && receipt_has "$OUT/healthy_lag.md" \
      '`new_samples_observed`' \
      'New samples observed: `1`' \
      'scripts/check_generic.sh checklists/generic_fixture_healthy_v1.yaml receipts/repro_healthy_lag.md healthy 0.8'; then
  ok "brief startup lag (0.8 s) inside 4.0 s grace passes"
else
  bad "brief startup lag (0.8 s) inside 4.0 s grace passes"
fi

# 10. Repeated runs produce byte-identical receipts (same basename => same repro path).
mkdir -p "$OUT/repeat_a" "$OUT/repeat_b"
RUN_A_OK=0
if run_expect 0 scripts/check_generic.sh \
    checklists/generic_fixture_healthy_v1.yaml "$OUT_REL/repeat_a/receipt.md" healthy; then
  RUN_A_OK=1
  RUN_A_SUMMARY="$(printf '%s\n' "$LAST_OUTPUT" | grep '^PASS ' | sed 's/ receipt=.*//')"
fi
RUN_B_OK=0
if run_expect 0 scripts/check_generic.sh \
    checklists/generic_fixture_healthy_v1.yaml "$OUT_REL/repeat_b/receipt.md" healthy; then
  RUN_B_OK=1
  RUN_B_SUMMARY="$(printf '%s\n' "$LAST_OUTPUT" | grep '^PASS ' | sed 's/ receipt=.*//')"
fi
if [[ "$RUN_A_OK" == 1 && "$RUN_B_OK" == 1 ]] \
  && cmp -s "$OUT/repeat_a/receipt.md" "$OUT/repeat_b/receipt.md" \
  && [[ "$RUN_A_SUMMARY" == "$RUN_B_SUMMARY" ]]; then
  ok "repeated runs have stable summary and byte-identical receipts"
else
  bad "repeated runs have stable summary and byte-identical receipts"
fi

# 11. Unrelated node and private values do not appear in the receipt.
set +e
LAST_OUTPUT="$(scripts/sandbox.sh -- /usr/bin/bash -c '
  set -euo pipefail
  export DEMO_DOCTOR_PRIVATE_CANARY="PRIVATE_CANARY_7f3a9c"
  fixture_log="$(mktemp /tmp/dd_fixture.XXXXXX.log)"
  noise_log="$(mktemp /tmp/dd_noise.XXXXXX.log)"
  fixture_pid=""
  noise_pid=""
  cleanup() {
    if [[ -n "$fixture_pid" ]]; then
      kill "$fixture_pid" 2>/dev/null || true
      wait "$fixture_pid" 2>/dev/null || true
    fi
    if [[ -n "$noise_pid" ]]; then
      kill "$noise_pid" 2>/dev/null || true
      wait "$noise_pid" 2>/dev/null || true
    fi
    rm -f "$fixture_log" "$noise_log"
  }
  trap cleanup EXIT

  /usr/bin/python3.12 fixture_generic.py --mode healthy >"$fixture_log" 2>&1 &
  fixture_pid=$!
  /usr/bin/python3.12 tests/noise_node.py >"$noise_log" 2>&1 &
  noise_pid=$!

  noise_ready=0
  for _ in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16 17 18 19 20; do
    if grep -q "noise-ready" "$noise_log" 2>/dev/null; then
      noise_ready=1
      break
    fi
    sleep 0.05
  done
  if [[ "$noise_ready" != "1" ]]; then
    exit 3
  fi

  set +e
  /usr/bin/python3.12 doctor.py \
    --checklist checklists/generic_fixture_healthy_v1.yaml \
    --receipt receipts/acceptance/noise_private.md \
    --repro "scripts/check_generic.sh checklists/generic_fixture_healthy_v1.yaml receipts/repro_noise_private.md healthy"
  rc=$?
  set -e
  exit "$rc"
' bash 2>&1)"
LAST_RC=$?
NOISE_FORBIDDEN=(
  "PRIVATE_CANARY_7f3a9c"
  "private_noise_node"
  "/private_local_noise"
  "DEMO_DOCTOR_PRIVATE_CANARY"
  "/tmp/"
  "/home/"
  "/root/"
  "ROS_DOMAIN_ID"
  "ROS_LOG_DIR"
  "rmw_fastrtps_cpp"
  "[WARN]"
  "[INFO]"
  "2026-"
  "$(hostname)"
)
# "root" is a normal word in the receipt wording; only check the username
# itself when it is something more specific than the CI container's root user.
if [[ "$(id -un)" != "root" ]]; then
  NOISE_FORBIDDEN+=("$(id -un)")
fi
if [[ "$LAST_RC" -eq 0 ]] \
  && output_has "PASS case=generic-fixture-healthy" \
  && receipt_has "$OUT/noise_private.md" 'Case ID: `generic-fixture-healthy`' \
  && receipt_lacks "$OUT/noise_private.md" "${NOISE_FORBIDDEN[@]}"; then
  ok "unrelated node, raw private canary, host/user/path/env values stay out of receipt"
else
  bad "unrelated node, raw private canary, host/user/path/env values stay out of receipt"
fi

# 12. Existing receipt is never clobbered.
SAMPLE_HASH_BEFORE="$(sha256sum "$ROOT/receipts/sample_generic_healthy.md" | awk '{print $1}')"
NO_CLOBBER_REPRO="scripts/check_generic.sh checklists/generic_fixture_healthy_v1.yaml receipts/repro_sample_generic_healthy.md healthy"
if run_expect 2 scripts/sandbox.sh -- /usr/bin/python3.12 doctor.py \
      --checklist checklists/generic_fixture_healthy_v1.yaml \
      --receipt receipts/sample_generic_healthy.md \
      --repro "$NO_CLOBBER_REPRO" \
  && output_has "INVALID: receipt path already exists; refusing to overwrite" \
  && [[ "$(sha256sum "$ROOT/receipts/sample_generic_healthy.md" | awk '{print $1}')" == "$SAMPLE_HASH_BEFORE" ]]; then
  ok "existing receipt is refused with exit 2 and left unchanged"
else
  bad "existing receipt is refused with exit 2 and left unchanged"
fi

# 13. JSON and JUnit receipts are valid, allowlisted, and deterministic.
if run_expect 0 scripts/sandbox.sh -- /usr/bin/bash -c '
  set -euo pipefail
  fixture_log="$(mktemp /tmp/dd_fixture.XXXXXX.log)"
  fixture_pid=""
  cleanup() {
    if [[ -n "$fixture_pid" ]]; then
      kill "$fixture_pid" 2>/dev/null || true
      wait "$fixture_pid" 2>/dev/null || true
    fi
    rm -f "$fixture_log"
  }
  trap cleanup EXIT
  /usr/bin/python3.12 fixture_generic.py --mode healthy >"$fixture_log" 2>&1 &
  fixture_pid=$!
  /usr/bin/python3.12 doctor.py \
    --checklist checklists/generic_fixture_healthy_v1.yaml \
    --receipt receipts/acceptance/machine.json \
    --format json \
    --repro "scripts/check_generic.sh checklists/generic_fixture_healthy_v1.yaml receipts/repro_machine.json healthy"
  rc_json=$?
  /usr/bin/python3.12 doctor.py \
    --checklist checklists/generic_fixture_healthy_v1.yaml \
    --receipt receipts/acceptance/machine.xml \
    --format junit \
    --repro "scripts/check_generic.sh checklists/generic_fixture_healthy_v1.yaml receipts/repro_machine.xml healthy"
  rc_junit=$?
  if [[ "$rc_json" -ne 0 || "$rc_junit" -ne 0 ]]; then
    exit 1
  fi
  exit 0
' \
  && output_has "PASS case=generic-fixture-healthy" \
  && /usr/bin/python3.12 -c '
import json, sys, xml.etree.ElementTree as ET

with open(sys.argv[1], encoding="utf-8") as handle:
    doc = json.load(handle)
assert doc["tool"] == "ros2-demo-doctor"
assert doc["case_id"] == "generic-fixture-healthy"
assert doc["passed"] is True
assert doc["checks"]["topic"]["outcome"] == "new_samples_observed"
assert doc["checks"]["topic"]["observed_samples"] == 1
assert doc["limits"]["subscriber_qos"]["reliability"] == "BEST_EFFORT"
assert set(doc) == {
    "schema_version", "tool", "case_id", "checklist_version",
    "passed", "result", "scope", "checks", "limits", "repro",
}
root = ET.parse(sys.argv[2]).getroot()
assert root.tag == "testsuite"
assert root.attrib["tests"] == "1"
assert root.attrib["failures"] == "0"
assert root.find("testcase").attrib["name"] == "generic-fixture-healthy"
' "$OUT/machine.json" "$OUT/machine.xml"; then
  ok "JSON and JUnit receipts parse, preserve outcomes, and stay allowlisted"
else
  bad "JSON and JUnit receipts parse, preserve outcomes, and stay allowlisted"
fi

# 14. Optional real MuJoCo arm simulator example: one healthy isolated run.
if [[ -z "${ARM_OVERLAY_SETUP:-}" || -z "${IK_SIM_PYTHON:-}" ]]; then
  skip "MuJoCo arm example (set ARM_OVERLAY_SETUP and IK_SIM_PYTHON to enable)"
elif run_expect 0 scripts/check_mujoco.sh \
    checklists/mujoco_arm_v1.yaml "$OUT_REL/mujoco_arm.md" \
  && output_has "PASS case=mujoco-arm-physics-healthy" \
  && receipt_has "$OUT/mujoco_arm.md" \
      'Case ID: `mujoco-arm-physics-healthy`' \
      '`/mujoco_sim_node`' \
      '`/joint_states_sim` — `sensor_msgs/msg/JointState`' \
      '`new_samples_observed`' \
      '`/compute_ik` — `ik_arm/action/ComputeIK`' \
      '`server_present`' \
      'scripts/check_mujoco.sh checklists/mujoco_arm_v1.yaml receipts/repro_mujoco_arm.md' \
  && grep -Eq 'New samples observed: `([5-9]|[1-9][0-9]+)`' "$OUT/mujoco_arm.md"; then
  ok "MuJoCo arm example passes once against an isolated headless physics launch"
else
  bad "MuJoCo arm example passes once against an isolated headless physics launch"
fi

echo "SUMMARY: $PASS_COUNT passed, $FAIL_COUNT failed, $SKIP_COUNT skipped"
if [[ "$FAIL_COUNT" -ne 0 ]]; then
  exit 1
fi
exit 0
