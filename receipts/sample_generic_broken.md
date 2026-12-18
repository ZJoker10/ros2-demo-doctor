# ROS 2 Demo Doctor receipt

- Case ID: `generic-fixture-broken`
- Checklist version: `1`
- Result: **FAIL** — one or more stated checks were not met
- Scope: bounded local graph observation for the stated checks only. This receipt does not verify robot safety, controller behavior, real hardware, or action goal execution.

## Checks

| Check | Expected | Observed | Outcome |
| --- | --- | --- | --- |
| Node | `/demo_doctor_fixture` | present | `present` |
| Topic | `/demo_doctor/state` — `std_msgs/msg/String`; fresh sample required (min 1) | advertised with expected type; new samples observed: 0 (no new samples within the bounded window) | `advertised_no_new_samples` |
| Action server | `/demo_doctor_action` — `example_interfaces/action/Fibonacci` | action server present with expected type | `server_present` |

## Bounds and sample counts

- Discovery grace limit (monotonic): `4.0 s`
- Fresh-sample window limit (monotonic): `1.2 s` (monotonic limit)
- New samples required: `1`
- New samples observed: `0`
- Subscriber QoS: `BEST_EFFORT`, `VOLATILE`, `KEEP_LAST(10)` (compatible with reliable/best-effort and volatile/transient-local publishers)

## Repro steps

From the repository root, run inside one isolated loopback-only ROS 2 Jazzy sandbox:

```bash
scripts/check_generic.sh checklists/generic_fixture_broken_v1.yaml receipts/repro_sample_generic_broken.md broken
```

Choose a receipt path that does not already exist; existing receipts are never overwritten.
