# ROS 2 Demo Doctor receipt

- Case ID: `generic-fixture-healthy`
- Checklist version: `1`
- Result: **PASS** — all stated checks passed
- Scope: bounded local graph observation for the stated checks only. This receipt does not verify robot safety, controller behavior, real hardware, or action goal execution.

## Checks

| Check | Expected | Observed | Outcome |
| --- | --- | --- | --- |
| Node | `/demo_doctor_fixture` | present | `present` |
| Topic | `/demo_doctor/state` — `std_msgs/msg/String`; fresh sample required (min 1) | advertised with expected type; new samples observed: 1 | `new_samples_observed` |
| Action server | `/demo_doctor_action` — `example_interfaces/action/Fibonacci` | action server present with expected type | `server_present` |

## Bounds and sample counts

- Discovery grace limit (monotonic): `4.0 s`
- Fresh-sample window limit (monotonic): `1.2 s` (monotonic limit)
- New samples required: `1`
- New samples observed: `1`
- Subscriber QoS: `BEST_EFFORT`, `VOLATILE`, `KEEP_LAST(10)` (compatible with reliable/best-effort and volatile/transient-local publishers)

## Repro steps

From the repository root, run inside one isolated loopback-only ROS 2 Jazzy sandbox:

```bash
scripts/check_generic.sh checklists/generic_fixture_healthy_v1.yaml receipts/repro_sample_generic_healthy.md healthy
```

Choose a receipt path that does not already exist; existing receipts are never overwritten.
