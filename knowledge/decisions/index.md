# Decisions

- [Council Review of Epic Plan](council-review.md) - Four-voice council
  identified missing P-1 migration phase and restructured priorities
- [Architecture Decision Records](adrs.md) - 10 ADRs covering NetCDF export, CI,
  invariant test, config aliases, Excel round-trip, CRM detection, property
  testing, regression gate, Frontiers 2021, single engine
- [Prototype Migration Plan](migration-plan.md) - P-1 blocking phase: copy
  prototype code, tests, configs, examples; create pyproject.toml; extract CLI;
  verify 221 tests pass
- [ROAP v1.0.0 Engineering Decisions](engineering-decisions.md) - ADR 0001
  (Option B: File Manifest), PyCO2SYS v1 stable, dataset access, GPG deferral,
  manual PyPI, CI strategy, single engine, Frontiers 2021, invariant tests,
  config gate

* [Portable notebook defaults and live package references](portable-notebook-defaults.md) -
  P1 notebooks use repository-local inputs while Papermill overrides and
  historical prototype references remain intact.

* [Invariant tests compare each stage with its own input, as exact text](invariant-test-comparison.md) -
  Untouched columns keep exact text; serialisation-only equivalence only for
  named numeric and timestamp columns.

* [Automated publishing to TestPyPI and PyPI with trusted publishing](automated-pypi-publishing.md) -
  Merges to main publish CalVer dev builds to TestPyPI; GitHub Releases publish
  to PyPI.

* [GUI Cancel and Quit stop the whole pipeline process tree](gui-cancel-stops-process-tree.md) -
  Process-group launch, detached-descendant sweep, SIGKILL after 5 s; cancelled
  runs are flagged incomplete, not deleted.

* [GUI and notebooks launch through Pixi, with JupyterLab locked](pixi-launch-and-jupyterlab.md) -
  `pixi run` entry points and a locked `jupyterlab` dependency; no pip or system
  Python in onboarding.
* [How roap export builds the SDG 14.3.1 data sheet and metadata values](sdg1431-export-design.md) -
  roap export reads the QC-flag export of a finished run and writes the portal's
  data sheet plus a CSV of metadata values; it never rewrites the IOC template,
  and nothing has been uploaded yet.
* [roap validate predicts the run: errors stop it, warnings do not](preflight-validation-rules.md) -
  Pre-flight validation reuses the engine's own code; an issue is an error only
  when roap run would stop on it, rows are Excel row numbers, and only errors
  change the exit code.
