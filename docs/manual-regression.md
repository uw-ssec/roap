# Manual regression before a release

Before every release, run the pipeline by hand on the April 2026 dataset and
check Stage 4's verdicts (ADR-0008, `knowledge/decisions/adrs.md`). The expected
result for its 38 Samples is **22 PASS, 16 REVIEW, 0 FAIL**.

The dataset is unpublished. It is not in this repository, must never be added to
it, and this check can never run in CI. Whoever cuts the release runs it on
their own machine.

## Prerequisites

- A Pixi install of this repository at the commit you are about to release
  (`pixi install --locked`).
- The April 2026 workbook, stored as `oa_data_apr_provenance.xlsx`, in a folder
  **outside the repository**. By default the check writes its output next to the
  workbook, so keeping the workbook outside the repository keeps the unpublished
  output out of it as well. If that folder is shared or cloud-synced, point
  `--output-root` to a local folder outside the repository instead, so the Stage
  outputs, which contain the unpublished data, are not synced.
- The shipped configs in `configs/`. `configs/02_ta_ph_qc.yaml` was written for
  this workbook (`ph_observed` as the pH column, `tris` as the Standard Tag
  prefix), and `configs/08_stage4.yaml` turns on the Stage 4 carbonate
  calculation.
- Carbonate provenance in the workbook. Since #131, Stage 4 gives FAIL to every
  row that has calculated carbonate values but no value in `carbonate_solver`,
  `carbon_input_pair_used`, `carbonate_constants`, `carbonate_ph_scale` or
  `carbonate_output_temperature`. The stored `oa_data_apr_provenance.xlsx`
  already carries all five on its Sample rows, so it needs no stamping. Only a
  workbook that lacks these columns needs `tools/stamp_carbonate_provenance.py`,
  which writes all five. Its values are fixed and describe how the April 2026
  dataset was computed, so it is only for an unstamped copy of that dataset. Run
  it in its default mode, which writes a new `<name>_provenance.xlsx` next to
  the workbook and leaves the original untouched, and run the check on that new
  file. Do not use `--in-place`: it refuses a workbook with more than one sheet,
  before writing anything, so the default mode is the only one that works on a
  workbook with several sheets (#135).

  ```bash
  pixi run python tools/stamp_carbonate_provenance.py /path/outside/repo/<name>.xlsx
  ```

## Steps

Use absolute paths: `pixi run` runs from the repository root, so a relative path
is read from there. The commands below assume the workbook is at
`/path/outside/repo/oa_data_apr_provenance.xlsx`.

1. Check out the release commit and install it.

   ```bash
   git status            # clean, on the commit you will release
   pixi install --locked
   ```

2. Run the check on the workbook.

   ```bash
   pixi run manual-regression /path/outside/repo/oa_data_apr_provenance.xlsx
   ```

   The check runs the whole pipeline in process with `configs/` and writes every
   Stage's output, the run bundle and `manual_regression_summary.json` to a new
   folder `/path/outside/repo/manual_regression_<UTC time>/`. Options:
   `--config-dir` for another config folder, `--output-root` for another output
   folder, and `--expect PASS REVIEW FAIL` for other expected counts (default
   `22 16 0`). When the workbook is in a shared or cloud-synced folder, add
   `--output-root /path/to/local/folder`, a local folder outside the repository.

## What the output looks like

The example below is the **synthetic example workbook**
(`examples/example_data.xlsx`), run with `--expect 16 1 3`, the counts that
workbook gives. It is not the April 2026 dataset. The Stage log lines that come
first are left out, and long paths and hashes are shortened to `<...>`; the
script prints them in full.

```text
Stage 4 verdicts on Samples
  status  expected  actual
  PASS          16       16
  REVIEW         1        1
  FAIL           3        3
Other rows (information only)
  CRM_QC         4
  STD_QC         3
Reason codes on REVIEW and FAIL rows (analysis_audit_reason_codes)
  missing_key                                1
  range_flag                                 1
  stage3_issue                               2
  stage3_strict_issue                        2

Summary, also written to <...>/manual_regression_<UTC time>/manual_regression_summary.json:
{
  "run_utc": "2026-12-07T20:44:28Z",
  "roap_version": "2026.11.1.dev27",
  "git_commit": "6580f61<...>",
  "workbook": {
    "name": "example_data.xlsx",
    "sha256": "36749881<...>"
  },
  "config_dir": "configs",
  "expected": {
    "PASS": 16,
    "REVIEW": 1,
    "FAIL": 3
  },
  "actual": {
    "PASS": 16,
    "REVIEW": 1,
    "FAIL": 3,
    "CRM_QC": 4,
    "STD_QC": 3
  },
  "reason_codes_on_review_and_fail": {
    "missing_key": 1,
    "range_flag": 1,
    "stage3_issue": 2,
    "stage3_strict_issue": 2
  },
  "result": "MATCH"
}

RESULT: MATCH
```

The counts come from Stage 4's `analysis_audit_status` column in
`oa_stage4_outputs/data/analysis_ready.csv`. Only PASS, REVIEW and FAIL are
compared; CRM and Standard rows (`CRM_QC`, `STD_QC`) are shown for information.
The reason codes are counted from `analysis_audit_reason_codes` on the REVIEW
and FAIL rows only; one row can carry several codes. When a count differs, its
line ends in `differs` and the last line names the differing counts, for example
`RESULT: MISMATCH (PASS, REVIEW, FAIL differ from expected)`.

Exit codes: `0` the counts match, `1` they differ, `2` the check could not run
(workbook not found, or the pipeline stopped; the message starts with
`Pipeline stopped:`).

## Expected result and what to do when it differs

The release may go ahead only with `RESULT: MATCH` on 22 PASS, 16 REVIEW, 0
FAIL.

When the result is `MISMATCH`, or the pipeline stops:

1. Do not release.
2. Read the reason-code tally. The codes are listed by verdict in
   [Data standard and QC flags](explanation/data-standard-and-qc-flags.md). The
   five `unknown_*` provenance codes (`unknown_solver`, `unknown_input_pair`,
   `unknown_carbonate_constants`, `unknown_carbonate_ph_scale`,
   `unknown_carbonate_output_temperature`) mean rows with calculated carbonate
   values reached Stage 4 without one of the five provenance columns: check that
   you ran the stamped workbook.
3. Compare with the changes since the last release: the `[Unreleased]` part of
   `CHANGELOG.md` and `git log <last release tag>..HEAD`. Entries marked
   **Breaking** are the first suspects.
4. Open an issue with the summary JSON and your findings.

## Recording the result

Paste the summary JSON into the notes of the GitHub release, under
`## Manual regression`, as the `release` skill says. It holds the run time, ROAP
version, git commit, workbook file name and sha256, config folder (relative to
the repository, or an absolute path when `--config-dir` points outside it),
expected and actual counts, the reason-code tally and the result. It holds no
sample identifiers and no measured values. Paste nothing else from the output
folder: the Stage outputs contain the unpublished data.
