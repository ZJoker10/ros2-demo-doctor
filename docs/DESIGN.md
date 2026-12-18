# Design, safety, and threat model

ROS 2 Demo Doctor answers one narrow question: **inside an isolated bounded run, does the already
running ROS 2 graph expose the node, topic (optionally with fresh samples), and optional action
server described by this versioned checklist?**

It deliberately does not diagnose root causes or claim robot safety.

## Guarantees

- **Read-only observation.** The checker calls ROS graph discovery APIs and creates one subscription
  for at most `sample_wait_s` seconds. It never publishes to a topic, calls a service, sends or
  cancels an action goal, changes a parameter, or starts/stops ROS processes. Wrappers own fixture
  and simulator process lifecycles.
- **Fail-closed isolation.** The bundled `scripts/sandbox.sh` creates a loopback-only network
  namespace with `bwrap --unshare-user --unshare-net --unshare-pid`. `isolation.py` verifies the
  loopback-only boundary, dedicated `ROS_DOMAIN_ID`, `ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST`,
  selected Fast RTPS RMW, and absence of remote discovery overrides before the wrapped command runs.
  `doctor.py` repeats the preflight before `rclpy.init`; any failure exits `2` without a receipt.
- **Deterministic, allowlisted receipts.** Markdown, JSON, and JUnit receipts are built from an
  explicit field allowlist. They contain no timestamps, elapsed wall-clock times, logs, environment
  values, host/user names, absolute machine paths, raw messages, credentials, or unrelated graph
  entries.
- **Bounded execution.** Discovery grace and sample windows are bounded and validated. A fresh-sample
  subscription stops as soon as `min_samples` is reached. Checklist size and repro length/token count
  are capped.

## Trust boundaries and mitigations

| Asset / boundary | Threat | Mitigation |
| --- | --- | --- |
| Checklist file | Untrusted or malformed YAML; duplicate or unknown keys; wrong types; huge input; path traversal or symlink escape | Safe YAML loader that rejects duplicate keys; strict key allowlist; type/range/name/type validation; 64 KiB size cap; paths resolved and required to stay inside the project root |
| Receipt path | Overwrite an existing receipt; write outside root through traversal or symlink; race between check and write | Root-confined resolution; refuse if `lexists` (including broken symlinks); parent must already exist; open final resolved path with `O_CREAT \| O_EXCL`; on write error remove partial file |
| Repro command | Shell injection or leaked absolute paths inside a receipt | Max 240 chars and 12 tokens; must start with `scripts/<name>.sh`; tokens restricted to `[A-Za-z0-9_./=+-]`; no absolute paths, `..`, shell metacharacters, or control characters; embedded inside Markdown code block or JSON/XML escaping |
| Network / graph | Accidental discovery of other robots or interference with a live domain | Loopback-only network namespace; only `lo` UP; dedicated non-default domain; LOCALHOST discovery; Fast RTPS RMW; remote discovery/profile env vars refused |
| ROS graph | Side effects on robot state | No publishers, service clients, action clients, parameter clients, or process managers; one temporary subscription destroyed in `finally` |
| Receipt content | Secret, canary, host, unrelated-node, or log leakage; XML/JSON injection | Allowlist-only renderers; validated ROS names/types/case ID; standard JSON/XML serializers; acceptance canary check; deterministic output |
| Process cleanup | Leaked fixture/simulator after success or failure | Wrapper `trap cleanup EXIT` kills/waits child and removes sandbox temp logs; sandbox uses `--die-with-parent`; checker destroys its node and shuts down in `finally` |
| Fail-open behavior | Missing isolation or ROS environment silently continues | Isolation preflight exits `2`; missing RMW/message interfaces return exit `2`; receipts are never written on invalid input or unevaluable runs |

## QoS and timing choices

- New samples are counted with `BEST_EFFORT`, `VOLATILE`, `KEEP_LAST(10)`. That subscriber QoS is
  compatible with reliable and best-effort publishers and with volatile or transient-local
  publishers, while `VOLATILE` avoids replaying historical samples. The checker stops at
  `min_samples` so healthy counts stay deterministic.
- Deadlines use `time.monotonic()` so wall-clock adjustments cannot extend or shorten a run.
- Discovery waits up to `discovery_grace_s` for the expected node, topic, and optional action server.
  If all expected endpoints appear, discovery ends early. A delayed node (the acceptance test uses
  0.8 s against a 4.0 s grace) still passes.
- If discovery finds a topic with the wrong type, no subscription is created. If a topic is
  advertised but silent, the outcome is `advertised_no_new_samples` (an observation, not a diagnosis).

## Why not `ros2 doctor`, `ros2 topic hz`, or `ros2 topic echo`?

Those tools are useful for interactive exploration and broader system diagnostics. Demo Doctor is
aimed at a different job: a small, repeatable preflight gate.

| Concern | Demo Doctor | Ad hoc `ros2` CLI commands |
| --- | --- | --- |
| Input | One strict versioned YAML checklist | Human-selected commands and flags |
| Output | Scrubbed, deterministic Markdown/JSON/JUnit receipt | Terminal text; often includes unrelated graph data or timing noise |
| CI contract | Stable exit codes `0`/`1`/`2` and machine-readable formats | Exit status depends on tool and parsing choices |
| Scope | Bounded graph presence/type plus optional fresh-sample count | Broader diagnostics or live echo/hz streams |
| Side effects | Read-only by construction; no publish/service/action/parameter/process calls | Commands may subscribe, publish, or run indefinitely depending on tool |
| Isolation | Loopback-only namespace plus fail-closed preflight | Uses whatever ROS environment/network is active |
| Safety of inputs | Strict schema, path confinement, bounded timeouts, no-clobber receipts | Checklist concept and receipt policy do not exist |

## Known limitations

- Root-cause diagnosis is out of scope: the tool cannot say *why* a publisher is silent.
- Message contents, rates, timestamps, and semantics are not validated; only countable fresh
  arrival is checked.
- Action servers are checked for presence and type only; no goal is sent.
- The MuJoCo example depends on an external overlay and Python environment supplied through
  `ARM_OVERLAY_SETUP` and `IK_SIM_PYTHON`.
- Timing behavior depends on host load and DDS discovery; the acceptance suite keeps generous,
  explicitly bounded windows.
