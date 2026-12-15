# Changelog

Releases use [CalVer](https://calver.org/) `YYYY.0M.MICRO` (as
[xarray](https://github.com/pydata/xarray) does), tagged `vYYYY.0M.MICRO`.
`0.2.0` was the last SemVer release.

## [Unreleased]

### Added

- Golden-baseline test: `tests/golden/example_data/` holds the pipeline's CSV
  output on `examples/example_data.xlsx`, and `tests/test_golden_baseline.py`
  fails when that output changes. Regenerate with
  `pixi run python tools/golden_baseline.py` and list each intended difference
  in the PR description (#37)
- `roap.row_roles` decides each row's Row role (`SAMPLE`, `CRM` or `STANDARD`)
  once, at Stage QC, from the Tag prefix only (ADR-0006). Stage QC writes it as
  a new `row_role` column, which every later Stage reads and the final output
  carries. Prefixes are set with `ROW_ROLE_PREFIXES` (defaults `CRM: RM`,
  `STANDARD: TRIS`, case-insensitive); rows with a blank or unrecognised tag are
  Samples, and the run summary reports how many had no tag (#40)
- User schema aliases: `configs/schema_aliases.yaml` maps an archive's own
  headers to canonical columns (`aliases: {<canonical>: [<header>, ...]}`) with
  no renaming. `roap run` reads `<config-dir>/schema_aliases.yaml` once for
  every Stage, and notebooks 02, 04 and 06-08 take it as
  `SCHEMA_ALIASES_CONFIG`. User aliases follow the built-ins, originals are
  kept, and the loader rejects unknown canonicals, non-string entries and any
  alias that collides (ignoring case and punctuation) with a canonical name, a
  built-in alias or another user alias. A user alias that disagrees with a raw
  synonym of its canonical stops the run at Stage 1A and at Stages 2-4; pH scale
  and TA unit labels are compared after normalisation, so `Total` agrees with
  `total` and `umol/kg` with `umol kg-1`. Each Stage's manifest records the
  file's path, sha256 and aliases, and a stage notebook's run bundle lists the
  file so `roap verify-bundle` catches it changing or going missing.
  `schema.resolve_aliases` is the alias step `apply_canonical_schema` uses (#15)
- `docs/schema-deviations.md` compares every canonical column with Frontiers
  2021 Table 1 as compatible, conditional, a deviation or ROAP-only, and lists
  the Table 1 headers ROAP doesn't carry. It records the known gaps: per-litre
  oxygen and nutrients, calculated values and their provenance, measured DIC
  (#114) and aliases on a resumed run. `tests/test_frontiers_schema_audit.py`
  fails when a canonical column or Table 1 header is missing from the page (#15)
- Stage 4 writes `data/analysis_ready_export.csv` (and its Parquet twin), a
  Frontiers 2021 view of the final data: Sample rows only, a fixed column list,
  an integer `<column>_qc_flag` (Table 2: 0, 1, 2, 3, 4 or 9) after every
  measured and calculated parameter, and `-999` for every missing number, text
  or date. A check that leads to FAIL gives 4, one that leads to REVIEW gives 3;
  otherwise a range-checked measurement is 2, an unchecked one 1 and a
  calculated value 0. Row-level checks change no parameter flag. Measured DIC
  from a workbook is flagged 0 (#114), and with the Stage 4 carbonate
  calculation on the Stage 3 consistency flags still describe the imported
  values; a failed TA CRM batch or pH-standard check does not change Sample
  flags. `analysis_ready.csv`, every other output and the verdicts are unchanged
  (#16)
- Stage QC stops with `DeclaredRoleMismatchError` (a `ValueError`) before any
  CRM or Standard correction when a row's `sample_type` (or `crm_or_sample`, or
  a user alias of it) says `crm` or `std` but its Tag prefix gives another Row
  role, for example `sample_type=crm` on `Batch213_1`. Such rows used to be
  treated as Samples and get the TA correction. The message counts the rows and
  lists up to 10 with their position, Tag, `sample_type` and Tag-derived role.
  Values are matched ignoring case and surrounding whitespace; a CRM or Standard
  Tag on a row marked `sample`, and blank or other values, are not checked.
  `row_roles.check_declared_row_roles` runs the check (#17)
- Stage QC writes `qc/crm_repeatability.csv`: for each CRM batch and TA
  correction group (`GROUP_BY`; batch alone without one, provisional until the
  lab confirms the keys) the n, mean, sample SD (blank below two runs),
  certified value and mean minus certified of the measured TA of the CRM runs
  the correction uses, and `n_excluded` for the detected CRM rows it leaves out.
  TA is the only parameter with a certified value in Stage QC. No existing
  table, correction or flag changes (#105)
- `roap.validate.validate_workbook` checks a raw workbook and a config dir
  before a run, without running a Stage or writing a file, and returns a
  JSON-serialisable report; `format_report` gives its lines. An error is what
  `roap run` would stop on: an unreadable workbook or sheet, `SHEET: all` on a
  workbook with several sheets, an unusable Stage config, alias file or CRM
  values file, a missing or ambiguous Stage QC column, no Sample row with every
  Stage 2 replicate key, a user alias that disagrees with a raw synonym, an
  unknown `CRM_BATCH`, a CRM row without numeric TA, or a `sample_type` that the
  Tag prefix contradicts. A warning is a non-numeric or out-of-range value, a
  missing schema-required column the run completes without, or a CRM Tag naming
  a batch other than `CRM_BATCH`. Each issue gives the sheet, the Excel row
  (header is row 1), the column and a stable check code. The rules are the
  engine's own: `row_roles.declared_role_mismatches`,
  `qc_ta_ph.certified_crm_ta`, `qc_ta_ph.qc_column_params` and
  `qc_ta_ph.sample_type_columns` are factored out of the existing checks,
  unchanged. `roap validate` calls it (#19)
- Alka (`python -m roap.alka.app`) has a **Validate only** button next to **Run
  pipeline**. It needs only an input workbook (no output folder, no bash),
  checks it with `validate_workbook` against the sheet and config dir a run
  would use, writes nothing, and shows the `format_report` lines in the log:
  `VALID:` or `INVALID:`, then each issue with its sheet, Excel row and column.
  Run and Validate only are disabled while either is in progress.
  `config_writer.run_config_dir` is the one rule for which config dir a run
  uses, factored out of `write_stage_configs` unchanged (#19)
- `docs/manual-regression.md` describes the pre-release check on the unpublished
  April 2026 dataset (ADR-0008: 22 PASS, 16 REVIEW, 0 FAIL), which never runs in
  CI. `pixi run manual-regression WORKBOOK` (`tools/manual_regression.py`) runs
  the pipeline in process, compares Stage 4's PASS, REVIEW and FAIL counts with
  the expected ones (`--expect`), tallies the reason codes on REVIEW and FAIL
  rows, and writes `manual_regression_summary.json` with no sample identifiers
  or measured values. It exits 0 on a match, 1 on a difference and 2 when the
  run cannot finish (#20)
- `roap.sdg1431_export` turns the Stage 4 QC-flag export into a data sheet for
  IOC-UNESCO's SDG 14.3.1 Data Portal, where GOA-ON asks for discrete data.
  `build_sdg1431_sheet` maps cruise, position, date, time, depth, temperature,
  salinity, TA, pH and the pH measurement temperature, with their flags, to the
  portal template's columns (`COLUMN_MAP`, units in `UNITS`). It exports no
  calculated parameter, blanks a TA or pH value whose source is not a measured
  column (flag 9), writes every `-999` as a blank cell, leaves `TIME_UTC` blank
  when every sample date is at midnight, and stops on a missing input column or
  a measured pH not on the total scale. `write_sdg1431_xlsx` writes the sheet
  `data` (headers, units in row 2, data from row 3) with real Excel dates and
  times and refuses to overwrite a file unless asked (#20)
- `roap export OUTPUT_ROOT --out FILE.xlsx [--format sdg1431] [--overwrite]`
  writes the SDG 14.3.1 data sheet from a finished run's
  `oa_stage4_outputs/data/analysis_ready_export.csv`, read as text so a cruise
  ID such as `007` stays `007`. It runs no Stage. It prints the rows written,
  their Stage 4 verdict counts and how many `ALKALI` and `PH_TOT` values were
  written, and says when REVIEW or FAIL rows are included (the sheet has no
  verdict column). A missing export, an empty export, an existing output without
  `--overwrite`, a missing column or a pH off the total scale is an error (exit
  1, no file). `docs/sdg1431-export.md` covers the steps to the portal (#20)
- `roap export --metadata-values FILE.csv` also writes the values of the IOC
  metadata template that the run settles, as `number,element,value` rows to
  paste into the template's "Your input" column: first and last date, site or
  transect position, cruise IDs, and the column names, units and flag scheme of
  depth, TA, pH (with its measurement temperature), temperature, salinity and
  `PH_TMP`. `roap.sdg1431_export.build_sdg1431_metadata` builds them from the
  data sheet; rows the run has nothing for are left out. Both output files are
  checked before either is written. The template itself is not written (#20)
- Documentation site scaffold built with Jupyter Book 2: `myst.yml` at the
  repository root lists the pages in `docs/` and `GLOSSARY.md` under five
  sections (Getting started, Tutorials, How-to guides, Explanation, API
  reference). A Pixi `docs` environment provides `jupyter-book` (and Node.js
  below 26, because Node 26.3.1 fails the static HTML export), with the tasks
  `docs-build` (static HTML into `_build/html`) and `docs-serve` (live preview).
  `_build/` is git-ignored. The duplicate top-level `pre-commit-all` task is
  removed, so `pixi run pre-commit-all` stays unambiguous (#61)
- `.github/workflows/docs.yml` builds the documentation site with
  `pixi run docs-build` on every pull request against `main`, on Linux, with the
  Pixi `docs` environment cached. The job fails when the build fails, and also
  when the build log has a MyST warning (`⚠️`) or error (`⛔️`) line, because
  `jupyter book build` exits 0 on those. Nothing is deployed yet (#56)
- Executed tutorials on the documentation site: under Tutorials, a getting
  started notebook (`notebooks/getting_started.ipynb`, the old
  `quickstart.ipynb` rewritten: it runs every Stage with `run_pipeline` on
  `examples/example_data.xlsx`, reads `analysis_ready.csv` and checks the run
  bundle with `roap verify-bundle`, and no longer regenerates the example
  workbook) and the Stage notebooks 02 and 04-08 in pipeline order.
  `pixi run docs-build` now runs `jupyter book build --html --execute --strict`,
  so every tutorial runs at build time, the notebooks in git keep no outputs,
  and a cell that raises fails the build. Each Stage notebook now ends by
  printing its report (and notebook 02 by showing Stage QC's two QC figures).
  The notebooks print paths relative to the repository and warnings without the
  file path. Notebooks 01 and 03 and the plotting notebooks are not on the site
  yet (#59)
- API reference rendered from the docstrings by a small Sphinx project in
  `docs/api/sphinx/` (autodoc, autosummary, napoleon for numpydoc, viewcode),
  since Jupyter Book 2 has no autodoc. It covers `roap.pipeline`, each Stage's
  `run`, `roap.stage_result`, `roap.row_roles`, `roap.stage_config` and a
  command-line page built from the live `--help` of `roap` and each command.
  `pixi run docs-build` now builds the book and then this sub-site into
  `_build/html/api` with `sphinx-build -W`; the book's API reference page links
  to it, and it links back to the book and the Glossary. `docs-serve` does not
  serve it. `sphinx` is added to the Pixi `docs` environment (#57)
- Results and plotting tutorial: `notebooks/oa_figures.ipynb` is on the site
  after the Stage tutorials and draws its figures from the example workbook.
  Neither figures notebook needs `seaborn` any more, which ROAP never depended
  on: its styling calls are replaced by the same matplotlib settings written
  out, so both run in the project environment. `oa_figures_extended.ipynb` stays
  a working notebook for a finished run and is not on the site. The PNG files
  the tutorial saves to `notebooks/oa_figures/` are git-ignored (#59)
- How-to guides on the documentation site, under How-to guides: configure a
  Stage (the config files and their precedence, overriding a Range policy, the
  config version check), use your own cruise workbook (the columns ROAP needs,
  user column aliases, Tag prefixes for CRM and Standard rows), verify a run
  bundle (`roap verify-bundle`), run from the desktop GUI, and cut a CalVer
  release. Each command and quoted message on these pages comes from a run on
  `examples/example_data.xlsx` or a copy of it. `tests/test_docs_how_to.py`
  checks the section's toc and glossary links, and that every Pixi task, `roap`
  command and `--option` in the guides' commands, and every repository path they
  name, exists (#60)
- Explanation pages on the documentation site, under Explanation before the
  Glossary: the pipeline architecture (one engine, three doors; ADR-0010 and
  ADR-0011), Row roles and what each Stage does with CRM and Standard rows
  (ADR-0006, ADR-0012), the Frontiers 2021 data standard and how a Stage 4
  verdict relates to the QC flags (ADR-0009), the Stage 4 carbonate calculation
  with the PyCO2SYS options it passes and the provenance it records, and an
  index of the ADRs with their status in the code. Each page links its glossary
  terms. `tests/test_docs_explanation.py` checks the table of contents, the
  glossary links, the PyCO2SYS option values against the code, the ADR numbers
  and the repository paths the pages name (#60)

### Changed

- Notebooks 04-08 run on their own: with `INPUT_CSV` unset they run the whole
  pipeline on `examples/example_data.xlsx` into
  `outputs/notebooks/<notebook>_input/` and read the previous Stage's output
  from there, and with `OUT_DIR` unset they write to
  `outputs/notebooks/oa_stage<1a|1b|2|3|4>_outputs/` (git-ignored). They used to
  stop with "INPUT_CSV is required" / "OUT_DIR is required". An explicit
  `INPUT_CSV` and `OUT_DIR`, set by hand or by Papermill, work as before.
  `examples/example_data__qc_outputs/`, where notebook 02 writes by default, is
  git-ignored (#59)

- **Breaking:** notebook 02 no longer accepts `CRM_TAG_PREFIX`,
  `PHSTD_TAG_PREFIX`, `ALLOW_CRM_FLAG_COL` or `CRM_OR_SAMPLE_COL`; it stops with
  a message naming the replacement. The `sample_type` / `crm_or_sample` column
  no longer affects which rows are CRMs, Standards or Samples, and rows whose
  `sample_type` is `phstd` / `ph_standard` are no longer given the CRM role.
  Stage 1B's `classify_rows_sample` and `qc_ta_ph`'s `detect_ta_crm_rows` /
  `detect_phstd_rows` are removed. Stage 1B and later need the `row_role`
  column, so rerun Stage QC on outputs written before this release (#40)
- **Breaking:** Stage 4 now FAILs a row with calculated carbonate values that is
  missing `carbonate_constants`, `carbonate_ph_scale` or
  `carbonate_output_temperature`, as it already did for `carbonate_solver` and
  `carbon_input_pair_used`. The new reason codes are
  `unknown_carbonate_constants`, `unknown_carbonate_ph_scale` and
  `unknown_carbonate_output_temperature`, with row flags
  `flag_carbonate_<column>_unknown` and audit flags
  `flag_audit_unknown_carbonate_<column>`. The Stage 4 report counts the three
  row flags next to `flag_solver_unknown` and `flag_carbon_input_pair_unknown`.
  Blank and whitespace values count as missing. With `carbonate_calc` off, a
  workbook that has calculated carbonate values but none of the three columns
  now FAILs every such row. Supply them with
  `tools/stamp_carbonate_provenance.py`, or set `carbonate_calc.enabled` so
  Stage 4 calculates and stamps them. The example workbook now carries the three
  columns with synthetic labels, so its verdicts are unchanged (#16)
- **Breaking:** `roap validate INPUT_XLSX [--config-dir DIR] [--sheet N]` now
  checks the workbook with `validate_workbook` and prints `format_report`'s
  lines, or the report as JSON with `--json`. It exits 1 when there is an error
  (something `roap run` would stop on, including a missing workbook or config
  dir) and 0 otherwise; warnings do not change the exit code. It used to print a
  `[STUB]` line and `{"status": "stub", ...}` and exit 0 on any readable
  workbook. `--sheet` is new and, as in `roap run`, a QC config's `SHEET` wins
  over it. The no-op `--gui` option is removed and is now a usage error (#19)
- The documented interface (each Stage's `run`, `roap.stage_result`,
  `roap.pipeline.run_pipeline`, `roap.row_roles`, `roap.stage_config` and the
  `roap.cli` module) has numpydoc docstrings: `Parameters`, `Returns`, `Raises`
  and, for `run_pipeline` and each Stage's `run`, an `Examples` section on
  `examples/example_data.xlsx` that runs as a doctest. `pixi run docstring-lint`
  checks every docstring under `src/roap` with ruff's pydocstyle rules (numpy
  convention), and the test suite runs it, so CI fails on a missing or badly
  formed docstring. No code changed (#58)
- The eight per-notebook README files (`notebooks/0*_README.md`) are reduced to
  a few lines that link to their notebook and to the documentation pages. What
  they held that is still true and not already documented moved into the
  notebooks' text cells: Stage QC's `crm_repeatability.csv` and five of its
  parameters, Stage 1A's alias resolution, the config settings of Stages 1B to
  3, and Stage 4's QC-flag export, with links from Stage 4 to the full list of
  reason codes. Descriptions of the prototype (its refactoring history,
  Papermill commands, smoke tests), a personal storage path given as a default,
  the file name of a workbook outside the repository, and literature citations
  found nowhere else in the repository were dropped. `README.md`,
  `docs/manual-regression.md` and the notebooks no longer point into the README
  files, and `tests/test_notebook_readmes.py` checks the pointers and their
  links (#60)

### Deprecated

- The `row_classification` column (`SAMPLE` / `CRM` / `STD`) is now derived from
  `row_role` and will be removed in the next release; read `row_role` instead
  (#40)

### Fixed

- `knowledge/domain/data-standards.md` no longer maps Frontiers headers to the
  wrong ROAP columns. There is no `chlorophyll_umol_l` column, Table 1 oxygen
  and nutrients are per kilogram, `DIC` is measured rather than calculated, and
  `pH_T_measured` needs the total scale and a spectrophotometric method (#15)
- Stage 1B stores `is_sample_row` as a boolean again, so CRM and standard rows
  are no longer treated as samples and no longer get
  `flag_core_chemistry_missing` (#47)
- Stage 1B `classify_rows_sample` no longer raises `NameError` on rows with a
  blank or unrecognised `sample_type`, or `IndexError` on frames without a
  `RangeIndex`; such rows fall back to the CRM/pH-standard QC flags (#38)
- Notebook 06 (Stage 2) no longer silently drops user config keys that are not
  in `STAGE2_DEFAULTS`, such as `required_stage2_input_columns` (#39)
- With `carbonate_calc` enabled, Stage 4 no longer fails every recomputed Sample
  with `strict_dic_species_fail`. The calculation now writes its DIC to
  `dic_calculated_umol_kg` and `dic_best_umol_kg`, and its pCO2 to
  `pco2_best_uatm`, so the audit compares DIC with species from the same
  calculation. Rows it does not recompute keep their values (#27)
- Stage QC no longer stops with `Column 'ph_observed' not found` on the example
  workbook with the shipped `02_ta_ph_qc.yaml`. When a configured `TA_COL`,
  `PH_COL`, `PH_TEMP_COL` or `SAMPLE_TAG_COL` is missing, Stage QC uses the
  single raw synonym of that column that is present (never a corrected column)
  and records the column it used per sheet in its manifest's `resolved_columns`
  (#112)
- A workbook header that matches a canonical column only when case or
  punctuation is ignored, such as `SALINITY` for `salinity`, no longer stops the
  run at Stage 2 with `Ambiguous column alias for 'Salinity'`. A column named
  exactly as the canonical is the canonical column, not a rival alias, so
  resolving aliases again gives the same result. The canonical value still wins
  and the alias fills only its blanks. Two different loose headers for one
  canonical still stop the run (#17)
- With `carbonate_calc` enabled, `carbonate_constants` and `carbonate_ph_scale`
  now record the `opt_k_carbonic`, `opt_k_bisulfate`, `opt_total_borate`,
  `opt_k_fluoride` and `opt_pH_scale` settings PyCO2SYS ran with, instead of
  always saying Lueker 2000 and total. A setting without a checked name is
  written as `opt_<name>=<code>`. The defaults give the same strings as before
  (#16)
- With `carbonate_calc` enabled, Stage 4 no longer fails a recomputed row with
  `unknown_solver` or `unknown_input_pair` when the row arrived without a solver
  or input pair. Stage 4 now sets `flag_solver_unknown` and
  `flag_carbon_input_pair_unknown` again after the calculation stamps them (#16)
- A `-999` cell in an input workbook, the Frontiers 2021 missing-value sentinel,
  is now read as an empty cell, instead of as a measured value that failed range
  checks and fed the CRM and carbonate checks. This covers any cell numerically
  equal to -999 in any column: the number `-999` and text such as `-999`,
  `-999.0` or `-999.00`, surrounding whitespace ignored. `-9999`, `-99` and
  other values are unchanged. Rows are never dropped, so a row made only of
  `-999` cells stays as a row with no values (#16)
- `roap run` now shows a Stage QC error, such as an invalid parameter or a
  CRM/Standard Tag mismatch, as one line (`Stage 02 failed: <message>`) with
  exit code 2, as it does for Stages 1A to 4, instead of a traceback. Other
  exceptions still show a traceback (#129)
- `tools/stamp_carbonate_provenance.py --in-place` no longer replaces a workbook
  that has more than one sheet with the stamped sheet alone. It now stops before
  writing anything, with no `.bak`, and says to run without `--in-place`, which
  writes `<name>_provenance.xlsx` (the stamped sheet only) and leaves the source
  untouched. `--in-place` on a one-sheet workbook is unchanged (#128)
- Stage QC no longer crashes with `cannot insert n, already exists`, or silently
  drops the groups, when `GROUP_BY` names an existing column called like a
  column of the TA or pH-standard corrections table (`n`, `correction`, `sd`,
  `group_has_min_n`, `overall_n`, `overall_correction`, `overall_sd`). It now
  stops before any correction with a `ValueError` that names the `GROUP_BY`
  value and those columns and asks for the column to be renamed. A `GROUP_BY`
  that names no column is still ignored (#127)
- `notebooks/oa_figures.ipynb` and `notebooks/oa_figures_extended.ipynb` no
  longer refer to data, results, people or places outside this repository: the
  descriptions and results of field datasets that are not in the repository, a
  person's name and real site names are removed, and so is the extended
  notebook's section listing figures for one person. The transects are now
  ordered west to east by their mean longitude in the input, or in order of
  first appearance without the west-to-east wording and narrative when the input
  has no usable longitude, and are coloured from matplotlib's colour cycle. The
  extended notebook's vertical-profile section now takes `INPUT_PROFILE` and
  writes `vertical_profile.png` and `omega_temp_model.png`
- The comments of `configs/02_ta_ph_qc.yaml` and the module docstring of
  `tools/stamp_carbonate_provenance.py` no longer name a workbook that is not in
  this repository, describe its contents or mention a manuscript; they describe
  the config and the tool for a workbook in general. The config comment also
  says that `roap run`, not a notebook cell, reads the overrides. The usage
  examples of `run_pipeline.sh` and the pipeline diagram at the top of
  `notebooks/02_ta_ph_qc.ipynb` use `examples/example_data.xlsx` instead of
  workbook file names from outside the repository
- The Stage 1B report no longer says that `data/analysis_ready_samples.csv` is a
  Sample-only subset. It says the analysis-ready frame keeps every row, CRM and
  Standard rows included, with the analysis gates, as Stage 1B has always
  written it

## [2026.11.0] - 2026-11-04

### Added

- Automated publishing: every merge to `main` uploads a CalVer dev build
  (`YYYY.0M.MICRO.devN`) to TestPyPI, and a published GitHub Release uploads the
  release to PyPI (trusted publishing, no stored tokens)

- Each stage notebook (02, 04–08) writes `run_bundle_manifest.json` into its
  `OUT_DIR`, recording the stage's input, configs and outputs, so a notebook run
  by hand without `run_pipeline.sh` can be checked with `roap verify-bundle`

### Changed

- Versioning switches from SemVer to CalVer `YYYY.0M.MICRO`, starting with
  `v2026.11.0`
- Config compatibility gate compares every version component, so CalVer releases
  and same-month MICRO releases order correctly
- The package version comes from the `vYYYY.0M.MICRO` git tag (hatchling and
  hatch-vcs replace setuptools); `pyproject.toml` and `pixi.toml` no longer
  hardcode it, and a release needs no version-bump commit

### Fixed

- `roap verify-bundle` now checks the SHA256 of the input, config and output
  files recorded in `run_bundle_manifest.json`, reports each missing or changed
  file, and exits 1 when any check fails (it was a stub that always exited 0);
  `--json` prints the per-file report
- `run_pipeline.sh` now records the git commit in `run_bundle_manifest.json`; it
  was always `unknown` because `GIT_COMMIT` was never exported
- Notebook 02 finds `configs/crm_certified_values.yaml` when run from
  `notebooks/` (as JupyterLab does); the default path was relative to the
  working directory, so a direct run failed
- A run without `--config-dir` now records the configuration it used in
  `run_bundle_manifest.json`: each stage's `logs/effective_config.json` and the
  CRM certified-values YAML that notebook 02 loads. It previously recorded no
  config files, so a changed config passed `roap verify-bundle`
- Desktop launcher: Cancel, Quit and closing the window now stop the whole
  pipeline process tree, including the Jupyter kernel, instead of leaving
  papermill running in the background, and force-stop anything still running 5
  seconds later; quitting mid-run asks first
- Desktop launcher: a cancelled run is reported as having incomplete outputs
  that must not be used
- Desktop launcher: the output folder is no longer created when input validation
  fails

## [0.2.0] - 2026-10-11

### Added

- Config compatibility gate enforcement
- Run bundle manifest generation
- `verify-bundle` CLI command
- `__version__` sourced from `importlib.metadata`
- CRM/TRIS row preservation in Stage 1B audit trail
- CRM correction robustness without config

### Changed

- Updated pipeline to use `importlib.metadata` for version
- Improved error handling in config validation
- Enhanced stage1b row classification logic

### Fixed

- CRM/TRIS row preservation in Stage 1B audit trail (Issue #29)
- CRM correction robustness without config (Issue #30)
- Config version drift prevention

### Deprecated

- None

### Removed

- None

### Security

- None
