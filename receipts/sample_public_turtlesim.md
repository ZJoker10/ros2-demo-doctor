# ROS 2 Demo Doctor receipt

- Case ID: `public-turtlesim-pose`
- Checklist version: `1`
- Result: **PASS** — all stated checks passed
- Scope: bounded local graph observation for the stated checks only. This receipt does not verify robot safety, controller behavior, real hardware, or action goal execution.

## Checks

| Check | Expected | Observed | Outcome |
| --- | --- | --- | --- |
| Node | `/turtlesim` | present | `present` |
| Topic | `/turtle1/pose` — `turtlesim/msg/Pose`; fresh sample required (min 3) | advertised with expected type; new samples observed: 3 | `new_samples_observed` |

## Bounds and sample counts

- Discovery grace limit (monotonic): `6.0 s`
- Fresh-sample window limit (monotonic): `2.0 s` (monotonic limit)
- New samples required: `3`
- New samples observed: `3`
- Subscriber QoS: `BEST_EFFORT`, `VOLATILE`, `KEEP_LAST(10)` (compatible with reliable/best-effort and volatile/transient-local publishers)

## Repro steps

From the repository root, run inside one isolated loopback-only ROS 2 Jazzy sandbox:

```bash
scripts/sandbox.sh python3.12 doctor.py --checklist examples/public_turtlesim_v1.yaml --receipt receipts/repro_public-turtlesim-pose.md
```

Choose a receipt path that does not already exist; existing receipts are never overwritten.
