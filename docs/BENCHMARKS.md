# Benchmarks

These measurements are illustrative, not universal performance claims. They were collected on the
local development machine on 2026-12-18 against the generic fixture in an isolated loopback-only
sandbox, using Python 3.12 and ROS 2 Jazzy with `rmw_fastrtps_cpp`.

## Method

Each timing wrapped one full `scripts/check_generic.sh` or `scripts/generic_demo.sh` invocation
(including bubblewrap startup, isolation preflight, fixture startup, checker execution, receipt write,
and fixture cleanup) and measured wall-clock time with `date +%s%N` in milliseconds. Receipts were
written under `receipts/acceptance/bench/` and are not committed.

| Scenario | Checklist | Runs | Exit | Samples observed | Mean | Min | Max |
| --- | --- | ---: | --- | --- | ---: | ---: | ---: |
| Healthy fixture | `checklists/generic_fixture_healthy_v1.yaml` | 5 | 0 | 1 every run | 1239 ms | 1153 ms | 1299 ms |
| Broken (advertised, silent) | `checklists/generic_fixture_broken_v1.yaml` | 5 | 1 | 0 every run | 2384 ms | 2146 ms | 2469 ms |
| Missing node | `tests/checklists/missing_node_v1.yaml` | 3 | 1 | topic sample 1 | 1906 ms | 1875 ms | 1962 ms |
| Missing topic | `tests/checklists/missing_topic_v1.yaml` | 3 | 1 | not checked | 1878 ms | 1863 ms | 1887 ms |

Expected qualitative shape:

- **Healthy** is fastest because discovery finds all endpoints quickly and sampling stops after the
  first fresh message (about 0.1 s publish period) instead of waiting out the 1.2 s window.
- **Broken** has all endpoints present, so it spends the full 1.2 s fresh-sample window observing
  zero messages before writing the failed receipt.
- **Missing node/topic** use a 1.0 s `discovery_grace_s` test checklist; missing-node then samples
  the still-present topic, while missing-topic skips subscription.

## Startup-lag stability

The startup-lag acceptance case runs the healthy fixture with a 0.8 s delay before `rclpy.init`
against a 4.0 s discovery grace. Across 10 consecutive isolated runs, all 10 passed with one fresh
sample observed and exit `0`; see `tests/run_acceptance.sh` for the repeatable acceptance version.

## Reproduce

```bash
# From the repository root
make_measure() {
  label="$1"; shift
  for i in 1 2 3; do
    rm -f "receipts/acceptance/bench/${label}_${i}.md"
    start=$(date +%s%N)
    "$@" "receipts/acceptance/bench/${label}_${i}.md" >/dev/null 2>&1 || true
    end=$(date +%s%N)
    echo "$label run=$i ms=$(( (end - start) / 1000000 ))"
  done
}
mkdir -p receipts/acceptance/bench
make_measure healthy scripts/check_generic.sh checklists/generic_fixture_healthy_v1.yaml
make_measure broken scripts/generic_demo.sh broken
```

For the machine-readable/unit layer, run `python3.12 -m pytest -q` (no ROS or sandbox required).
