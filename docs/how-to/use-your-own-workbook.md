# Use your own cruise workbook

Run ROAP on your own bench-sheet workbook instead of the example one: check it,
tell ROAP your column names and [Tag prefixes](../../GLOSSARY.md#rows), run it,
and check that every row got the right [Row role](../../GLOSSARY.md#rows).

## What the workbook needs

ROAP reads one sheet, the first by default, with the column names in the first
row. Pick another sheet with `--sheet N` (zero-based) or with `SHEET` in Stage
QC's config. Column names are matched ignoring case and punctuation, so
`Sample Tag` finds `sample_tag`.

**Columns without which the run stops.** Stage QC needs these on the sheet. If
the default name is missing, it uses the one other accepted name that is
present:

| Stage QC setting | Default name | Other accepted names                                                   | Needed when                      |
| ---------------- | ------------ | ---------------------------------------------------------------------- | -------------------------------- |
| `SAMPLE_TAG_COL` | `sample_tag` | none built in                                                          | always                           |
| `TA_COL`         | `ta`         | `TA`, `ta_umol_kg`, `ta_umolkg`                                        | `CRM_CORRECT_TA` is on (default) |
| `PH_COL`         | `pH_lab`     | `ph_observed`, `ph_lab`, `pH`, `ph`                                    | `PHSTD_QC` is on (default)       |
| `PH_TEMP_COL`    | `temp_lab`   | `temperature_measurement_c`, `temp_measurement_c`, `temperature_lab_c` | `PHSTD_QC` is on (default)       |

Stage 2 groups replicates by `cruise_id`, `transect_id`, `station_id`,
`sample_id`, the depth in `depth_m` and the day in `sample_date`. The run stops
at Stage 2 if one of these has no value in any row, or if no
[Sample](../../GLOSSARY.md#rows) row has a value for all of them.

**Columns the run flags when they are missing.** These do not stop the run, but
every row is flagged as missing them: `record_id` (read from the tag column),
`sample_id`, `sample_date`, `cruise_id`, `transect_id`, `station_id`, `depth_m`,
`latitude_deg`, `longitude_deg`, `temperature_insitu_c`, `salinity`,
`ta_umol_kg` and `ph_observed`. `examples/example_data.xlsx` has every column
ROAP reads; use it as a template.

**Row roles come from the Tag prefix only.** Each row's tag in the `sample_tag`
column decides its Row role, ignoring case and surrounding spaces:

- a tag starting with `RM` is a [CRM](../../GLOSSARY.md#rows) row;
- a tag starting with `TRIS` is a [Standard](../../GLOSSARY.md#rows) row;
- every other row, including one with a blank tag, is a Sample.

A `sample_type` or `crm_or_sample` column does not decide anything. But where it
reads `crm` or `std` and the tag gives another Row role, the run stops.

**CRM rows** need a numeric TA, and Stage QC corrects TA with the Certified
value of CRM batch `CRM_BATCH` (default `213`). The batch must be listed in
`crm_certified_values.yaml`; the number in the tag is not used.

## Steps

1. Check the workbook as it is. `roap validate` reports every problem the run
   would stop on (`ERROR`) or flag (`WARNING`), with the sheet, the Excel row
   (the header is row 1) and the column. It runs no Stage and writes nothing.
   Here the workbook is at `/path/to/my_cruise.xlsx`; use an absolute path,
   because `pixi run` runs from the repository root.

   ```bash
   pixi run validate /path/to/my_cruise.xlsx
   ```

   The workbook in this recipe is a copy of `examples/example_data.xlsx` with
   its TA column renamed `Alk_Total`, CRM tags such as `CRM213_1`, Standard tags
   such as `BUF_1`, and no `crm_or_sample` column. The output starts:

   ```text
   INVALID: /path/to/my_cruise.xlsx has 1 error and 1 warning.
   ERROR sheet oa_data, column ta [missing_column]: TA_COL column 'ta' not found, and none of its raw synonyms ['ta', 'TA', 'ta_umol_kg', 'ta_umolkg'] is present. Available columns: [...]
   ```

   The command exits 1 on an error and 0 otherwise. Add `--json` for a
   machine-readable report.

2. Make a config folder. Once you pass `--config-dir`, Stage QC reads the CRM
   Certified values from it, so copy them in:

   ```bash
   mkdir my-configs
   cp configs/crm_certified_values.yaml my-configs/
   ```

3. Map your column names in `my-configs/schema_aliases.yaml`. Each key is a ROAP
   column, each value a list of your headers. TA is `ta_umol_kg`:

   ```yaml
   compatible_pipeline_version: ">=2026.11.0"
   aliases:
     ta_umol_kg: [Alk_Total]
   ```

   Your columns are kept and nothing in the workbook is renamed. The tag column
   is `record_id`, the pH column `ph_observed`, and its measurement temperature
   `temperature_measurement_c`. Set your Tag prefixes and your CRM batch in
   `my-configs/02_ta_ph_qc.yaml`:

   ```yaml
   compatible_pipeline_version: ">=2026.11.0"
   parameters:
     ROW_ROLE_PREFIXES:
       CRM: CRM
       STANDARD: BUF
   ```

   `ROW_ROLE_PREFIXES` takes the keys `CRM` and `STANDARD`; a key you leave out
   keeps its default. Add `CRM_BATCH: "212"` under `parameters` if your CRM
   batch is not 213.

4. Check again with the folder, until it says `VALID`:

   ```bash
   pixi run validate /path/to/my_cruise.xlsx --config-dir my-configs
   ```

   ```text
   VALID: /path/to/my_cruise.xlsx has 0 errors and 1 warning.
   WARNING sheet oa_data, row 6, column salinity [out_of_range]: 50.0 is outside the plausible range 0.0 to 42.0 for salinity; the run flags it.
   ```

   Warnings are things the run completes with but flags; read them.

5. Run the pipeline:

   ```bash
   pixi run pipeline /path/to/my_cruise.xlsx outputs/my_cruise --config-dir my-configs
   ```

6. Check the Row roles. `roap validate` cannot tell whether a tag you meant as a
   CRM matches no prefix, so count them in the final table:

   ```bash
   pixi run python -c "import pandas as pd; print(pd.read_csv('outputs/my_cruise/oa_stage4_outputs/data/analysis_ready.csv')['row_role'].value_counts())"
   ```

   ```text
   row_role
   SAMPLE      20
   CRM          4
   STANDARD     3
   Name: count, dtype: int64
   ```

   The counts must match the CRM and Standard rows in your workbook. Stage QC's
   TA report,
   `outputs/my_cruise/oa_prelim_data__qc_outputs/sheet_<sheet>/reports/ta_crm_report.md`,
   also gives the CRM Tag prefix it used and `CRM detected: 4`.

## What goes wrong most often

- **Tags that match no prefix.** Without step 3's `ROW_ROLE_PREFIXES`, the
  workbook above still validates, and the run completes. But every row is a
  Sample: step 6 prints `SAMPLE 27`, the TA report says `CRM detected: 0` and
  `SOP status: **INSUFFICIENT_DATA**`, so no TA is corrected.
- **A `sample_type` value that disagrees with the tag.** One error per row:

  ```text
  ERROR sheet oa_data, row 22, column crm_or_sample [role_mismatch]: crm_or_sample 'crm' declares a CRM, but Tag 'CRM213_1' gives SAMPLE; `roap run` stops at Stage QC. Correct the Tag prefix or the crm_or_sample value.
  ```

- **Prefixes that overlap**, such as `CRM: B` with `STANDARD: BUF`:
  `Invalid ROW_ROLE_PREFIXES {'CRM': 'B', 'STANDARD': 'BUF'}: CRM prefix 'B' and Standard prefix 'BUF' overlap, so some tags would match both.`
- **A CRM batch that is not in `crm_certified_values.yaml`:**
  `ERROR [unknown_crm_batch]: Unknown CRM batch '999'. Known batches: [...]`.
  Add the batch's Certified value, copied from its certificate, to
  `my-configs/crm_certified_values.yaml`. When the tag names another batch than
  `CRM_BATCH`, `roap validate` warns with `[crm_batch_mismatch]`.
- **An alias that clashes with a built-in name.** Aliases are compared ignoring
  case and punctuation: `salinity: [Sal]` gives
  `alias 'Sal' for 'salinity' matches built-in 'sal' of 'salinity' (column lookup ignores case and punctuation).`
- **A replicate key column missing:**

  ```text
  ERROR sheet oa_data, column station_id [missing_column]: No row has a value for station_id (read from: station_id, Station, station); `roap run` stops at Stage 2, which groups replicates by it.
  ```

- **Old settings.** `CRM_TAG_PREFIX` and `PHSTD_TAG_PREFIX` were removed; a
  config that sets one stops with
  `parameter CRM_TAG_PREFIX was removed: set ROW_ROLE_PREFIXES: {CRM: <prefix>} instead.`

A clean validation and matching Row role counts show the workbook went through
the pipeline as intended. They do not show the results are correct for your
data: compare units, Certified values, verdicts and carbonate outputs against
your own QC.

## See also

- [Configure a Stage](configure-a-stage.md): config files, precedence and the
  version check.
- The [Stage QC tutorial](../../notebooks/02_ta_ph_qc.ipynb) shows the CRM and
  Standard QC on the example workbook.
- The [API reference](../api/api-reference.md) documents `roap.row_roles`.
