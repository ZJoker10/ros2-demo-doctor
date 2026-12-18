# ROS 2 Demo Doctor receipt

- Case ID: `public-demo-nodes-cpp-talker`
- Checklist version: `1`
- Result: **PASS** — all stated checks passed
- Scope: bounded local graph observation for the stated checks only. This receipt does not verify robot safety, controller behavior, real hardware, or action goal execution.

## Checks

| Check | Expected | Observed | Outcome |
| --- | --- | --- | --- |
| Node | `/talker` | present | `present` |
| Topic | `/chatter` — `std_msgs/msg/String`; fresh sample required (min 2) | advertised with expected type; new samples observed: 2 | `new_samples_observed` |

## Bounds and sample counts

- Discovery grace limit (monotonic): `4.0 s`
- Fresh-sample window limit (monotonic): `4.0 s` (monotonic limit)
- New samples required: `2`
- New samples observed: `2`
- Subscriber QoS: `BEST_EFFORT`, `VOLATILE`, `KEEP_LAST(10)` (compatible with reliable/best-effort and volatile/transient-local publishers)

## Repro steps

From the repository root, run inside one isolated loopback-only ROS 2 Jazzy sandbox:

```bash
scripts/sandbox.sh python3.12 doctor.py --checklist examples/public_talker_v1.yaml --receipt receipts/repro_public-demo-nodes-cpp-talker.md
```

Choose a receipt path that does not already exist; existing receipts are never overwritten.
