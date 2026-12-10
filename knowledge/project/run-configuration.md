---
type: Fact
title: A run reads configs/ only with --config-dir
description:
  "Without --config-dir a run uses the built-in defaults; the files in configs/
  are overrides that change three settings, and only the CRM certified values
  are found without the option."
tags: [config, cli, defaults, p3]
generated: { by: agent/claude-code, at: "2026-12-09T00:53:20Z" }
status: draft
---

## The fact

The files in `configs/` are per-Stage **overrides**, not the defaults. A run
reads them only when it is given `--config-dir configs`. Without the option,
each Stage uses the defaults built into the code.

Until 2026-12-09 the README's Configuration section started with "Default
configs live in `configs/`", which read as the opposite. The README now states
the fact above and shows the quickstart with and without the option
([#151](https://github.com/uw-ssec/roap/issues/151), #155).

Checked on `main` at `5770725` (2026-12-08).

## What each entry point does

| Entry point                             | Config folder it uses                                                                           |
| --------------------------------------- | ----------------------------------------------------------------------------------------------- |
| `roap run INPUT OUTPUT_ROOT`            | None: built-in defaults                                                                         |
| `pixi run pipeline` (`run_pipeline.sh`) | None, unless `--config-dir DIR` is passed                                                       |
| `tools/roap_app.py` (Tkinter launcher)  | None, unless the config box is ticked; then `configs/` is offered                               |
| Alka (`src/roap/alka`)                  | `configs/` whenever that folder holds a YAML file (`config_writer.run_config_dir`)              |
| `tools/manual_regression.py`            | `configs/` by default                                                                           |
| `roap validate`, `roap export`          | `validate` takes `--config-dir` like the run; `export` reads a finished run and takes no config |

Alka also **writes** `configs/08_stage4.yaml`: its carbonate checkbox sets
`carbonate_calc.enabled` there, and turning it off sets `enabled: false` in the
file.

## What is still found without the option

- `configs/crm_certified_values.yaml`: looked for in the working directory, then
  in the checkout (`pipeline._default_crm_values`). A `CRM_VALUES_CONFIG` in the
  QC config wins over both.
- Nothing else. `schema_aliases.yaml` and the per-Stage files are not read.

## What the shipped overrides change

| File               | Setting                         | In `configs/` | Built-in default |
| ------------------ | ------------------------------- | ------------- | ---------------- |
| `02_ta_ph_qc.yaml` | `PH_COL`                        | `ph_observed` | `pH_lab`         |
| `07_stage3.yaml`   | `ph_diag_harmonize_temperature` | `true`        | `false`          |
| `08_stage4.yaml`   | `carbonate_calc.enabled`        | `true`        | off              |

`ROW_ROLE_PREFIXES.STANDARD: tris` in `02_ta_ph_qc.yaml` is not a difference:
prefixes are compared in upper case.

## What it changes in the output

- On `examples/example_data.xlsx` the verdicts of the 20 Sample rows are the
  same both ways (16 PASS, 1 REVIEW, 3 FAIL). Without the option
  `omega_calcite_calc` and `omega_aragonite_calc` are empty in all 20 rows; with
  `--config-dir configs` they are filled in all 20.
- On other workbooks the Stage 4 verdicts themselves can differ, because the
  Stage 3 pH diagnostic compares measured and calculated pH with or without the
  temperature harmonisation.
- The expected result of the manual regression (ADR-0008 in
  [ADRs](../decisions/adrs.md), `docs/manual-regression.md`) is for a run with
  `configs/`.

## Consequences

- Compare two runs only when they used the same config folder. To see what a run
  used, read each Stage's `logs/effective_config.json`; the run bundle hashes
  the config files (`src/roap/bundle.py`).
- `roap export` carries the verdicts of whatever run it reads, so export from
  the run that would be reported (see
  [export design](../decisions/sdg1431-export-design.md)).
- Configs declare `compatible_pipeline_version`; a run stops when the installed
  version does not satisfy it.

Source: `src/roap/pipeline.py` (`_stage_config_path`, `_crm_values_path`),
`run_pipeline.sh`, `tools/roap_app.py`, `src/roap/alka/config_writer.py`,
`tools/manual_regression.py`, `configs/*.yaml`.
