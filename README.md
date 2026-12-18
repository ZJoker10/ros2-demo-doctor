# ROS 2 Demo Doctor

A small read-only checklist checker for an already-running ROS 2 graph. It checks one expected node, one expected
state topic/type (optionally requiring fresh samples), and an optional action server, then writes a short scrubbed
Markdown receipt.

**Hook.** A tiny ROS 2 graph advertises the right state topic but sends no messages. The Demo Doctor reports
`FAIL ... advertised_no_new_samples` (exit `1`) in about a second; run the healthy twin of the same graph and it reports
`PASS ... new_samples_observed` (exit `0`). Run it with real local Jazzy processes:
see [`previews/before_after.txt`](previews/before_after.txt), [`receipts/sample_generic_broken.md`](receipts/sample_generic_broken.md),
and [`receipts/sample_generic_healthy.md`](receipts/sample_generic_healthy.md).

## Quickstart

From the repository root, using an already-installed ROS 2 Jazzy environment. Choose a receipt path that does not
already exist; receipts are never overwritten.

```bash
# Broken fixture: same node/topic/action, but no messages published -> exit 1
scripts/generic_demo.sh broken receipts/quickstart_broken.md

# Healthy fixture: new messages published -> exit 0
scripts/generic_demo.sh healthy receipts/quickstart_healthy.md

# Generic acceptance matrix (12 checks; MuJoCo check is optional) -> exit 0
tests/run_acceptance.sh

# Optional MuJoCo arm simulator example (requires existing local setup, see below) -> exit 0
export ARM_OVERLAY_SETUP=/path/to/ros2_ws/install/setup.bash
export IK_SIM_PYTHON=/path/to/ik_sim/.venv/bin/python
scripts/check_mujoco.sh checklists/mujoco_arm_v1.yaml receipts/quickstart_mujoco.md
```

With `ARM_OVERLAY_SETUP` and `IK_SIM_PYTHON` set, `tests/run_acceptance.sh` runs all 13 checks including the MuJoCo
example; without them it reports the MuJoCo check as skipped.

## Requirements

- Linux with `bubblewrap`, `iproute2` (`ip`), and `/bin/bash`/`/usr/bin/bash`.
- ROS 2 Jazzy installed at `/opt/ros/jazzy` with `rmw_fastrtps_cpp`, Python 3.12, and PyYAML.
- For the optional MuJoCo example: an existing built ROS 2 overlay providing `ik_arm` and `ik_sim` (point
  `ARM_OVERLAY_SETUP` at its `install/setup.bash`) and an executable Python environment with the simulator
  dependencies (point `IK_SIM_PYTHON` at it). The example launch command is
  `ros2 launch ik_sim ik_arm_with_mujoco.launch.py mode:=physics render_mode:=none`.

Each wrapper creates one fresh loopback-only `bubblewrap` network namespace, brings up only `lo`, sets a dedicated
`ROS_DOMAIN_ID=197`, `RMW_IMPLEMENTATION=rmw_fastrtps_cpp`, and `ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST`, and runs
`isolation.py` **before** starting any fixture/simulator/checker ROS process. All processes for one check share that one
namespace. Receipts are never overwritten: choose a new relative receipt path for each run.

## What this does not verify

- A pass means **only that the checklist's stated checks were observed inside the bounded window**. It is not proof of robot safety, real-hardware readiness, controller correctness, message content or quality, publish rate/stability, end-to-end task success, or action goal execution.
- An action server is checked for **presence and type only**; no goal is sent and no behavior is exercised. The checker never publishes commands, calls services, changes parameters, starts/stops ROS processes, or controls hardware.
- "Advertised; no new samples" is an **observation** (the endpoint existed, the bounded subscription window received no new messages), not a diagnosis of why.
- This tool does not test the sorter, real controllers, or the arm abort path. The MuJoCo example is one healthy graph observation, not a simulator certification.

## What the checker does

`doctor.py` reads one versioned YAML checklist, inspects the already-running local ROS 2 graph, optionally subscribes to
one expected state topic to count new samples, prints one short summary line, and writes one Markdown receipt.

- Reads only: graph names/types, action-server discovery by node, and one newly created state-topic subscription.
- Never publishes to any topic, never calls a service, never sends/cancels an action goal, never changes parameters, and never launches or kills graph processes. The demo wrappers own fixture/simulator launch and cleanup.
- Uses `time.monotonic()` for one bounded discovery grace period and one bounded sample window; every timeout/config value is validated and bounded.
- Locally isolated before ROS starts: exactly the `lo` interface must exist and be UP; dedicated domain; Fast DDS RMW; `ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST`; static peers/discovery server/custom profile overrides refused; selected RMW identifier checked. The deprecated `ROS_LOCALHOST_ONLY` variable is left unset because the loopback-only network namespace is the actual network boundary.
- Exit codes: `0` all stated checks passed; `1` one or more stated checks were not met; `2` invalid input, refused receipt path, failed isolation, or unevaluable run.

## Checklist schema (version 1)

Example: [`checklists/generic_fixture_healthy_v1.yaml`](checklists/generic_fixture_healthy_v1.yaml).

```yaml
checklist_version: 1
case_id: generic-fixture-healthy          # [A-Za-z0-9][A-Za-z0-9._-]{0,79}
discovery_grace_s: 4.0                    # bounded 0.5..30.0
sample_wait_s: 1.2                        # bounded 0.2..10.0
expect:
  node: /demo_doctor_fixture              # required, absolute ROS name
  topic:                                  # required
    name: /demo_doctor/state
    type: std_msgs/msg/String             # package/msg/Name
    fresh_sample: true                    # optional, default false
    min_samples: 1                        # optional with fresh_sample: 1..100 (default 1)
  action_server:                          # optional
    name: /demo_doctor_action
    type: example_interfaces/action/Fibonacci  # package/action/Name
```

Strictness and bounds:

- Unknown keys, duplicate keys, wrong YAML types, unsupported versions, invalid ROS names/types, and out-of-range timeouts are rejected with exit `2` (no receipt).
- Expected message/action interfaces must be importable in the sourced ROS environment; otherwise exit `2`.
- Fresh samples are counted on a new `BEST_EFFORT`, `VOLATILE`, `KEEP_LAST(10)` subscription. That QoS is compatible with reliable and best-effort, and with volatile and transient-local publishers; volatile avoids replaying historical samples. The checker stops counting as soon as `min_samples` is reached, so healthy counts are stable.
- Discovery waits up to `discovery_grace_s` for the expected node, topic, and optional action server, then evaluates whichever are present; a short startup lag inside grace passes.
- Only expected endpoints are reported. Unrelated graph entries are ignored and never named in the receipt.

Outcome codes:

| Area | Outcomes |
| --- | --- |
| Node | `present`, `missing_node` |
| Topic | `present` (fresh sample not requested), `new_samples_observed`, `advertised_no_new_samples`, `insufficient_new_samples`, `missing_topic`, `wrong_topic_type` |
| Action server (optional) | `server_present`, `missing_action_server`, `wrong_action_type` |

## Examples

### 1. Tiny generic fixture (healthy + induced failures)

- Fixture: [`fixture_generic.py`](fixture_generic.py), node `/demo_doctor_fixture`.
- Healthy (`--mode healthy`): advertises `/demo_doctor/state` (`std_msgs/msg/String`, 10 Hz), offers `/demo_doctor_action` (`example_interfaces/action/Fibonacci`), and publishes new messages. Expected execution: `/demo_doctor_fixture` present, fresh sample observed, action server present -> exit `0`.
- Broken (`--mode broken`): creates the **same node, publisher, topic, and action server**, but publishes **zero messages** on `/demo_doctor/state`. Expected execution: advertised with expected type, `advertised_no_new_samples`, exit `1`.
- Startup lag: `scripts/check_generic.sh <checklist> <receipt> healthy 0.8` delays node creation by 0.8 s; with the 4.0 s discovery grace it passes.
- Copyable steps:

```bash
scripts/check_generic.sh checklists/generic_fixture_healthy_v1.yaml receipts/repro_healthy.md healthy
scripts/check_generic.sh checklists/generic_fixture_broken_v1.yaml receipts/repro_broken.md broken
```

Failure-distinction checklists live in [`tests/checklists/`](tests/checklists): missing node, missing action server,
missing topic, wrong topic type, bad YAML, and out-of-bounds timeout. They are exercised by
[`tests/run_acceptance.sh`](tests/run_acceptance.sh).

### 2. Existing MuJoCo arm simulator checklist

[`checklists/mujoco_arm_v1.yaml`](checklists/mujoco_arm_v1.yaml) is derived from the existing local launch/config/source
(reference only; those repositories were not modified):

| Item | Exact local value |
| --- | --- |
| Launch | `ros2 launch ik_sim ik_arm_with_mujoco.launch.py mode:=physics render_mode:=none` |
| Expected node | `/mujoco_sim_node` |
| Expected state topic | `/joint_states_sim`, type `sensor_msgs/msg/JointState`, fresh samples required (`min_samples: 5`) |
| Expected action server | `/compute_ik`, type `ik_arm/action/ComputeIK` (presence/type only; no goal sent) |

`scripts/check_mujoco.sh` requires `ARM_OVERLAY_SETUP` and `IK_SIM_PYTHON` to be set (it exits `2` with a clear
message otherwise), starts that existing **simulation-only, headless** launch inside the same isolated namespace,
waits not at all in the wrapper (the checker's 10.0 s discovery grace handles startup), runs the checker, and cleans the
launch up. The combined launch also starts `/ik_arm_node` and `/arm_to_sim_bridge`; this one checklist intentionally
checks only `/mujoco_sim_node`, the simulator state stream, and the arm action server. It does not send commands or goals.
No repository-specific workspace or interpreter path is hardcoded in the scripts.

Verified status: one real healthy run against the existing headless physics launch passed with fresh samples observed
(see [`receipts/sample_mujoco_arm.md`](receipts/sample_mujoco_arm.md)). Failure modes were induced with the tiny generic
fixture, not by breaking or aborting the simulator; the arm abort test was not rerun.

## Receipt and scrubbing policy

Each receipt is built from an explicit allowlist template containing only:

- case ID and checklist version;
- expected node/topic/type/action and observed outcome statuses plus observed ROS type names (or the fixed label "advertised"; no raw data);
- configured discovery/sample timeouts, required/observed sample counts, and fixed subscriber QoS policy;
- one validated copyable repro command using relative paths.

It contains no timestamps or elapsed wall-clock/run times, logs, environment variable values, raw message contents,
credentials, host/user names, machine paths, or unrelated nodes/topics. Receipts are created with `O_CREAT | O_EXCL` and
never clobber an existing file. `--repro` commands are restricted to relative tokens with no absolute paths, `..`, or
shell metacharacters.

## Isolation and safety notes

- `scripts/sandbox.sh` runs `bwrap --unshare-user --unshare-net --unshare-pid` with only loopback and CAP_NET_ADMIN inside the new user namespace; it runs `/usr/bin/python3.12 ./isolation.py` before `exec`ing the wrapped command.
- `doctor.py` repeats the isolation preflight before `rclpy.init`. If any condition is missing, it exits `2` without writing a receipt.
- Simulator/fixture stdout/stderr are redirected to temporary files inside the sandbox's tmpfs and removed on exit; they are not part of any receipt.
- Repositories referenced by the MuJoCo example are read-only inputs. The sandbox binds the host filesystem read-only except the repository root so receipts can be written.

## Verification snapshot

With the local MuJoCo environment configured (`ARM_OVERLAY_SETUP` and `IK_SIM_PYTHON` set),
`tests/run_acceptance.sh` passed **13/13** checks: healthy exit 0 with a new sample; broken exit 1 with
`advertised_no_new_samples`; distinct missing node, missing action server, missing topic, and wrong topic type;
bad YAML exit 2 with no receipt; bounded timeout rejection exit 2; 0.8 s startup lag inside 4.0 s grace; repeated-run
byte-identical receipts and stable summary; unrelated-node/private-canary/host/user/path/env leak check; no-clobber
rejection; and one real isolated MuJoCo arm healthy run. Without those environment variables, the 12 generic checks
pass and the MuJoCo check is reported as skipped. Generated acceptance artifacts are under `receipts/acceptance/`
(gitignored); sample receipts are under `receipts/`, and the actual before/after terminal transcript is
`previews/before_after.txt`.

## License

[MIT](LICENSE)
