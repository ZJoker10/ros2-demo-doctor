# Changelog

All notable changes to this project are documented here.

## [0.2.0] - 2026-12-18

### Added

- Installable `ros2-demo-doctor` package with a console entry point, `python -m ros2_demo_doctor`
  support, `--version`, and an optional `--root` project directory.
- Machine-readable receipt formats: Markdown (default), JSON (`--format json` or `.json` extension),
  and JUnit XML (`--format junit` or `.xml` extension), all deterministic and allowlist-only.
- Unit test suite covering schema strictness, path/receipt safety, repro validation, all receipt
  renderers, CLI format inference, no-clobber behavior, and fail-closed isolation handling.
- GitHub Actions CI: Ruff and unit tests on Ubuntu 24.04, plus the generic acceptance suite inside a
  ROS 2 Jazzy container.
- Architecture diagram, terminal demo GIF (`docs/demo.gif`), design and threat-model notes
  (`docs/DESIGN.md`), benchmark methodology and measurements (`docs/BENCHMARKS.md`), and public ROS 2
  demo validation (`docs/VALIDATION.md`).
- Public demo checklists and sample receipts for `demo_nodes_cpp talker` and `turtlesim_node`.
- Acceptance check for JSON/JUnit receipts.

### Changed

- Refactored the monolithic `doctor.py` into `ros2_demo_doctor/{cli,graph,isolation,receipt,schema}.py`;
  `doctor.py` and `isolation.py` remain compatible wrappers for the existing shell scripts.
- Receipt format is inferred from the receipt extension unless `--format` is supplied.
- `pyproject.toml` added for packaging, pytest, Ruff, and coverage configuration.

### Preserved

- Read-only checker behavior: no publishing, service calls, action goals, parameter changes, or
  process control.
- Loopback-only bubblewrap sandbox and fail-closed isolation preflight before ROS starts.
- Scrubbed, deterministic receipts with `O_CREAT | O_EXCL` no-clobber writes.
- Exit codes: `0` pass, `1` unmet checks, `2` invalid input or unevaluable run.

## [0.1.0] - 2026-12-18

- Initial repository: strict YAML checklist checker, generic healthy/broken fixture, optional MuJoCo
  arm example, loopback sandbox, acceptance suite, sample receipts, MIT license.
