# Configure a Stage

Change how one [Stage](../../GLOSSARY.md#pipeline) behaves, for example its
[Range policy](../../GLOSSARY.md#pipeline), with a config file and no change to
the code.

## How a run finds its configs

- **Without `--config-dir`**, every Stage uses the defaults built into ROAP. The
  run does not read the files in `configs/`. The one exception is Stage QC,
  which loads the CRM [Certified values](../../GLOSSARY.md#rows) from
  `configs/crm_certified_values.yaml` in the working directory or the checkout,
  if that file exists.
- **With `--config-dir DIR`**, each Stage looks in `DIR` for its own file and
  for two shared files:

  | Stage      | File in `DIR`                                              |
  | ---------- | ---------------------------------------------------------- |
  | Stage QC   | `02_ta_ph_qc.yaml`, settings under a `parameters:` mapping |
  | Stage 1A   | `04_stage1a.yaml`                                          |
  | Stage 1B   | `05_stage1b.yaml`                                          |
  | Stage 2    | `06_stage2.yaml`                                           |
  | Stage 3    | `07_stage3.yaml`                                           |
  | Stage 4    | `08_stage4.yaml`                                           |
  | All Stages | `schema_aliases.yaml`, your own column names               |
  | Stage QC   | `crm_certified_values.yaml`, the CRM Certified values      |

  Each Stage file may also be `.yml` or `.json`; `.yaml` is tried first. A Stage
  with no file in `DIR` uses its defaults, and the run log says so:

  ```text
  WARNING: no per stage config found for 04_stage1a in <repo>/my-configs; using defaults.
  ```

  `<repo>` stands for the absolute path of your checkout; the run prints it in
  full. The other files in `configs/` (`regional.yaml`,
  `cruise_grade_thresholds.yaml`) are never read by a run.

**Precedence.** A Stage's config is that Stage's built-in defaults merged with
that Stage's own file, and nothing else: no Stage reads another Stage's file. A
mapping in your file is merged key by key into the default mapping; any other
value, such as a list or a number, replaces the default whole. Stage QC's
`SHEET` setting wins over the `--sheet` option.

## Override a Range policy

Stages 1A, 1B and 4 each have their own Range policy; Stages QC, 2 and 3 have
none. This recipe narrows Stage 4's salinity range to 0 to 34 on the example
workbook.

1. Make a config folder. Once you pass `--config-dir`, Stage QC reads
   `crm_certified_values.yaml` from that folder, so copy it in:

   ```bash
   mkdir my-configs
   cp configs/crm_certified_values.yaml my-configs/
   ```

2. Write `my-configs/08_stage4.yaml`:

   ```yaml
   compatible_pipeline_version: ">=2026.11.0"
   range_policy:
     sal_max: 34.0
   ```

   Only the keys you set change; the others keep Stage 4's defaults. The keys
   are `sal`, `temp`, `ph`, `ta`, `dic`, `pco2`, `depth`, `lat`, `lon`, `omega`,
   `omega_ar` and `omega_ca`, each with `_min` or `_max` (for example `ph_min`).
   A few longer spellings are accepted too, such as `temp_max_c` and
   `ta_max_umolkg`. To change Stage 1A or 1B as well, put a `range_policy`
   mapping in `04_stage1a.yaml` or `05_stage1b.yaml`: Stage 4's file does not
   change them.

3. Check the folder before you run. `roap validate` loads every Stage's config
   the way the run does, and runs no Stage:

   ```bash
   pixi run validate examples/example_data.xlsx --config-dir my-configs
   ```

   ```text
   VALID: examples/example_data.xlsx has 0 errors and 1 warning.
   WARNING sheet oa_data, row 6, column salinity [out_of_range]: 50.0 is outside the plausible range 0.0 to 42.0 for salinity; the run flags it.
   ```

   It exits 1 when there is an error. Its range warnings use Stage 1A's Range
   policy, so this one is unchanged by the Stage 4 file.

4. Run the pipeline with the folder:

   ```bash
   pixi run pipeline examples/example_data.xlsx outputs/test-range --config-dir my-configs
   ```

   The header it prints shows `config dir   : <repo>/my-configs`, followed by a
   `no per stage config found` warning for each Stage without a file.

5. Check that the change took effect. The "Range checks" table in
   `outputs/test-range/oa_stage4_outputs/reports/report.md` now has
   `max_allowed` 34 on the `salinity` row, with 21 cells flagged. Stage 4's
   merged config is in `oa_stage4_outputs/logs/effective_config.json`. On the
   example workbook the Sample verdicts in `analysis_ready.csv` move from 16
   PASS, 1 REVIEW and 3 FAIL to 5 PASS, 12 REVIEW and 3 FAIL.

## The config version check

Every config file may declare the ROAP versions it was written for:

```yaml
compatible_pipeline_version: ">=2026.11.0"
```

Two forms are accepted, `">=X"` and `"==X"`, compared as Python package
versions. `pixi run roap --version` prints the installed version. The files in
`configs/` declare `">=0.2.0"`, which every CalVer version satisfies.

- **Missing:** the run continues and logs
  `WARNING: <repo>/my-configs/08_stage4.yaml has no compatible_pipeline_version; it was not checked against this pipeline version.`
  `roap validate` does not report this warning.
- **Not met:** the run stops when it reaches that Stage, with an error that
  names the installed version, here a development build:
  `Error: Config '<repo>/my-configs/08_stage4.yaml' requires pipeline version >=2099.1.0, but current version is 2026.11.1.dev50. Update config or downgrade pipeline.`
- **Another form**, such as a bare `"2026.11.0"`: an error,
  `... has an invalid compatible_pipeline_version '2026.11.0': supported forms are '>=X' and '==X'`.

## What goes wrong most often

- **A misspelt key.** Every key is checked, and an unknown one is an error that
  lists the keys the Stage accepts:

  ```text
  Error: ERROR: <repo>/my-configs/08_stage4.yaml: unknown key(s) ['range_polcy'] for stage4. Allowed keys: ['canonical_aliases', 'carbonate_calc', 'compatible_pipeline_version', 'dic_species_audit', 'duplicate_keys', 'expected_stage3_columns', 'expected_stage4_columns', 'range_policy', 'required_stage3_columns', 'required_stage4_analysis_columns', 'required_stage4_key_columns', 'strict_dic_candidates', 'unit_equivalents'].
  ```

  The run stops with exit code 2, but only when it reaches that Stage: here
  Stages QC to 3 had already written their outputs. Run `pixi run validate`
  first, and do not reuse an output folder after a stopped run.

- **A misspelt Range policy key**, such as `salinty_max`:
  `invalid range_policy: Unknown range_policy keys: salinty_max`.
- **A `range_policy` in the file of Stage QC, 2 or 3**, which have none: the
  same `unknown key(s) ['range_policy']` error.
- **A config folder without `crm_certified_values.yaml`:**
  `CRM certified-values file not found: <repo>/my-configs/crm_certified_values.yaml.`
- **No `--config-dir`.** The run then uses the built-in defaults and your files
  are ignored; its header shows `config dir   : (none)`.

## See also

- [Use your own cruise workbook](use-your-own-workbook.md), for Stage QC's
  settings and `schema_aliases.yaml`.
- The [Stage tutorials](../tutorials/tutorials.md) show each Stage's config and
  report on the example workbook.
- The [API reference](../api/api-reference.md) documents `roap.stage_config`,
  the module that loads and checks these files.
