# ROS 2 Demo Doctor receipt

- Case ID: `mujoco-arm-physics-healthy`
- Checklist version: `1`
- Result: **PASS** — all stated checks passed
- Scope: bounded local graph observation for the stated checks only. This receipt does not verify robot safety, controller behavior, real hardware, or action goal execution.

## Checks

| Check | Expected | Observed | Outcome |
| --- | --- | --- | --- |
| Node | `/mujoco_sim_node` | present | `present` |
| Topic | `/joint_states_sim` — `sensor_msgs/msg/JointState`; fresh sample required (min 5) | advertised with expected type; new samples observed: 5 | `new_samples_observed` |
| Action server | `/compute_ik` — `ik_arm/action/ComputeIK` | action server present with expected type | `server_present` |

## Bounds and sample counts

- Discovery grace limit (monotonic): `10.0 s`
- Fresh-sample window limit (monotonic): `2.0 s` (monotonic limit)
- New samples required: `5`
- New samples observed: `5`
- Subscriber QoS: `BEST_EFFORT`, `VOLATILE`, `KEEP_LAST(10)` (compatible with reliable/best-effort and volatile/transient-local publishers)

## Repro steps

From the repository root, run inside one isolated loopback-only ROS 2 Jazzy sandbox:

```bash
scripts/check_mujoco.sh checklists/mujoco_arm_v1.yaml receipts/repro_sample_mujoco_arm.md
```

Choose a receipt path that does not already exist; existing receipts are never overwritten.
