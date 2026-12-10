# Quickstart

## Install

Install [Pixi](https://pixi.sh/latest/#installation) 0.83 or newer (run
`pixi self-update` to upgrade an older install). Then clone the repository with
its submodule and install the locked environment. Pixi manages Python 3.11 and
every dependency.

```bash
git clone --recurse-submodules https://github.com/uw-ssec/roap.git
cd roap
pixi install --locked
```

On Windows, run the pipeline from Git Bash, because `run_pipeline.sh` is a Bash
script.

## Run the pipeline on the example workbook

`examples/example_data.xlsx` is a synthetic workbook that ships with the
repository.

```bash
pixi run pipeline examples/example_data.xlsx outputs/test
```

This run uses the defaults built into ROAP. To run with the overrides in
`configs/`, pass `--config-dir configs`:

```bash
pixi run pipeline examples/example_data.xlsx outputs/test-configs --config-dir configs
```

The final deliverable is
`outputs/test/oa_stage4_outputs/data/analysis_ready.csv`. Run
`./run_pipeline.sh --help` for the other options.

## Check the result

On the example workbook, the `analysis_audit_status` column of
`analysis_ready.csv` holds:

- **20 Samples:** 16 PASS, 3 FAIL and 1 REVIEW
- **7 CRM and Standard rows:** 4 `CRM_QC` and 3 `STD_QC`

Each run also writes a run bundle. To check that no output has changed since the
run:

```bash
pixi run verify-bundle outputs/test/oa_stage4_outputs
```

It exits 0 when every file matches.
