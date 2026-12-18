# Validation against public ROS 2 demos

Besides the self-contained generic fixture and the local MuJoCo example, the checker was run against
standard demos from ROS 2 Jazzy that ship with the desktop/demo packages. These are optional manual
validations; the default acceptance suite does not require them.

## `demo_nodes_cpp talker`

- Checklist: [`examples/public_talker_v1.yaml`](../examples/public_talker_v1.yaml)
- Expected node: `/talker`
- Expected topic: `/chatter` (`std_msgs/msg/String`), minimum 2 fresh samples in a 4.0 s window
- Result: `PASS`, `node=/talker:present`, `topic=/chatter:new_samples_observed`,
  required `2`, observed `2`, exit `0`
- Receipt: [`receipts/sample_public_talker.md`](../receipts/sample_public_talker.md)

## `turtlesim_node` (headless Qt)

- Checklist: [`examples/public_turtlesim_v1.yaml`](../examples/public_turtlesim_v1.yaml)
- Expected node: `/turtlesim`
- Expected topic: `/turtle1/pose` (`turtlesim/msg/Pose`), minimum 3 fresh samples in a 2.0 s window
- Result: `PASS`, `node=/turtlesim:present`, `topic=/turtle1/pose:new_samples_observed`,
  required `3`, observed `3`, exit `0`
- Receipt: [`receipts/sample_public_turtlesim.md`](../receipts/sample_public_turtlesim.md)

## Reproduce manually

From the repository root with ROS 2 Jazzy installed (`ros-jazzy-demo-nodes-cpp` and
`ros-jazzy-turtlesim` available). Choose fresh receipt paths each run.

```bash
# demo_nodes_cpp talker
scripts/sandbox.sh -- /usr/bin/bash -c '
  set -uo pipefail
  log="$(mktemp /tmp/talker.XXXXXX.log)"
  ros2 run demo_nodes_cpp talker >"$log" 2>&1 &
  pid=$!
  cleanup() { kill "$pid" 2>/dev/null || true; wait "$pid" 2>/dev/null || true; rm -f "$log"; }
  trap cleanup EXIT
  /usr/bin/python3.12 doctor.py \
    --checklist examples/public_talker_v1.yaml \
    --receipt receipts/quickstart_public_talker.md
'

# turtlesim_node with an offscreen Qt platform
scripts/sandbox.sh -- /usr/bin/bash -c '
  set -uo pipefail
  export QT_QPA_PLATFORM=offscreen
  log="$(mktemp /tmp/turtlesim.XXXXXX.log)"
  ros2 run turtlesim turtlesim_node >"$log" 2>&1 &
  pid=$!
  cleanup() { kill "$pid" 2>/dev/null || true; wait "$pid" 2>/dev/null || true; rm -f "$log"; }
  trap cleanup EXIT
  /usr/bin/python3.12 doctor.py \
    --checklist examples/public_turtlesim_v1.yaml \
    --receipt receipts/quickstart_public_turtlesim.md
'
```

## Local MuJoCo arm simulator (optional)

The headless physics example was also verified against an existing local overlay and simulator
environment using `ARM_OVERLAY_SETUP` and `IK_SIM_PYTHON`:

- Checklist: [`checklists/mujoco_arm_v1.yaml`](../checklists/mujoco_arm_v1.yaml)
- Expected node: `/mujoco_sim_node`
- Expected topic: `/joint_states_sim` (`sensor_msgs/msg/JointState`), minimum 5 fresh samples
- Expected action server: `/compute_ik` (`ik_arm/action/ComputeIK`), presence/type only
- Result: `PASS`, fresh samples observed (5), action server present, exit `0`
- Receipt: [`receipts/sample_mujoco_arm.md`](../receipts/sample_mujoco_arm.md)

This is one healthy graph observation, not simulator certification. Failure modes are deliberately
exercised with the tiny generic fixture rather than by breaking the simulator.
