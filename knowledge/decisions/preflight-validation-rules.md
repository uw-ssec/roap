---
type: Decision
title: "roap validate predicts the run: errors stop it, warnings do not"
description:
  "Pre-flight validation reuses the engine's own code; an issue is an error only
  when roap run would stop on it, rows are Excel row numbers, and only errors
  change the exit code."
tags: [validation, cli, gui, p3]
generated: { by: agent/claude-code, at: "2026-12-09T00:53:20Z" }
status: draft
---

## Scope and status

This note records the rules of pre-flight validation, built for
[#19](https://github.com/uw-ssec/roap/issues/19) in three pull requests: the
module (#134), the `roap validate` command (#137) and Alka's "Validate only"
button (#138). The maintainer accepted the rules on 2026-12-07. #19 is closed.

## The rule that defines everything else

`roap validate` predicts what `roap run` does on a workbook. It runs no Stage
and writes nothing.

- An **error** is something `roap run` would stop on: a missing column that
  Stage QC needs, an unusable config, an unknown `CRM_BATCH`, a CRM row without
  a numeric TA, a mis-tagged CRM or Standard row, Sample rows without complete
  replicate keys.
- A **warning** is something the run completes with but flags or gets wrong:
  other non-numeric cells, out-of-range values, a schema column whose absence
  does not stop the run.
- Only errors make the report invalid. The command exits 1 when there is an
  error and 0 otherwise; warnings are listed and do not change the exit code.

Every rule calls the engine's own code, so the two cannot drift apart silently.
The cost is that `src/roap/validate.py` imports private names from `pipeline`,
`policy` and `stage2`.

## Decisions

| Decision                                                                                       | Reason                                                                                                                        |
| ---------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------- |
| A configured `CRM_BATCH` that is not in `crm_certified_values.yaml` is an error                | The run stops on it.                                                                                                          |
| A CRM Tag that names another batch than `CRM_BATCH` (`RM220_1` with batch 213) is a warning    | The run completes and applies the configured batch. Whether it should stop is a question for the lab (#146).                  |
| `row` is the Excel row number: the header is row 1, the first data row is 2                    | It is what the user sees in Excel. The 0-based row in one `roap run` message was left alone.                                  |
| The no-op `--gui` flag of the old stub was removed (breaking)                                  | It did nothing.                                                                                                               |
| A problem with the file or the configs is an issue in the report, never an exception           | The report is JSON-serialisable and is what `--json` prints.                                                                  |
| All six Stage configs are loaded, not only the ones Stage QC reads                             | A later Stage's unusable config (for example its version gate) stops the run too.                                             |
| The catch-all around a check is narrow (`SystemExit`, `ValueError`), broad only for file reads | A broad catch would report a bug in the validator as a problem in the workbook.                                               |
| Alka's button calls `validate_workbook` in process, on a thread                                | No shell is needed. The call redirects `sys.stdout` and `sys.stderr` process-wide while it runs (about 30 ms on the example). |

## Facts about the engine that the validator depends on

- `common.die()` prints its message to stderr and raises `SystemExit(2)`. The
  message is **not** in the exception, so anything that reuses a `die`-based
  helper must capture stderr to get the text.
- `roap run` turns `SystemExit` with a text into one line `Error: <text>` and
  exit code 2. Since #133 a Stage QC `ValueError` is reported the same way.
- A workbook with no value at all in any one of `sample_id`, `cruise_id`,
  `transect_id`, `station_id`, `sample_date` or `depth_m` stops the run at Stage
  2, because no Sample row has complete replicate group keys.
- With `SHEET: all` and more than one sheet, the run stops on several
  `derived.csv` files.
- A user alias that conflicts with a raw synonym stops Stage 1A.

## How it was checked

The validator's verdict was compared with the real outcome of `run_pipeline` on
16 variants of the example workbook and its configs. 15 matched. The 16th is an
engine defect, not a validator one: an unknown key under `thresholds` in
`07_stage3.yaml` crashes the run with a `TypeError` (#142).

Use the same method when a rule changes: build the variant, run both, compare.

## Known limits

- Exotic Stage 2 configs: a numeric column used as a replicate key with all-text
  cells (false valid), only upstream-generated keys such as `row_role` (false
  invalid), `required_stage2_input_columns` naming an absent column (false
  valid). A review found these; the loop was stopped there on purpose and they
  are listed in #134.
- Non-numeric `TA_MAD_K`, `PH_MAD_K` and `*_MAX_ABS_DIFF` pass validation and
  stop Stage QC (#144).
- `PHSTD_QC: false` with no pH temperature column passes validation and crashes
  Stage 1B (#143).
- In Alka, a relative `CRM_VALUES_CONFIG` is resolved against the GUI's working
  directory, while the run uses the project root.

Source: `src/roap/validate.py` (`validate_workbook`, `format_report`,
`_attempt`), `src/roap/cli.py` (`validate`), `src/roap/alka/validator.py`,
`tests/test_validate.py`, `tests/test_alka_validate.py`. Related:
[engineering pitfalls](../project/engineering-pitfalls.md).
