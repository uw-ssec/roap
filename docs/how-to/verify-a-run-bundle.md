# Verify a run bundle

Check that the files of a finished run have not changed since the run, before
you use or share them.

## What a run bundle is

Every run writes `run_bundle_manifest.json` files. Each records the SHA256 hash
of the files it covers, with the ROAP version, the git commit and the time of
the run:

- **One per [Stage](../../GLOSSARY.md#pipeline)**, in the Stage's output folder,
  such as `outputs/test/oa_stage4_outputs/`. It covers the Stage's input file,
  its config files and every file the Stage wrote.
- **One for the whole run**, in a `runs/<UTC time>_pid<process id>/` folder. It
  covers the workbook, the config files, and the data files of Stages 1A to 4.
  `pixi run pipeline` (and the desktop GUI) put this folder under `runs/` in the
  repository; `roap run` puts it under the output folder, or where `--runs-dir`
  says. The run prints the manifest's path at the end, on the line that starts
  `Run bundle`.

## Steps

1. Run the pipeline, or find the folder of an earlier run:

   ```bash
   pixi run pipeline examples/example_data.xlsx outputs/test
   ```

2. Verify one Stage by passing its output folder:

   ```bash
   pixi run verify-bundle outputs/test/oa_stage4_outputs
   ```

   ```text
   Verifying bundle: outputs/test/oa_stage4_outputs
     Pipeline version: 2026.11.1.dev50
     Git commit: 2391e23d487e075c7e6000a1023f11773f0b1a68
     Timestamp: 2026-12-11T19-22-37Z
     17/17 files match
   Bundle OK
   ```

   The exit code is 0 when every file matches.

3. Verify the whole run by passing its `runs/` folder:

   ```bash
   pixi run verify-bundle runs/<UTC time>_pid<process id>
   ```

   On the example workbook it ends with `23/23 files match` and `Bundle OK`.

4. For a machine-readable report, add `--json`. It prints `valid`, `manifest`,
   `error`, and one entry in `checks` per file with its `kind` (`input`,
   `config` or `output`), `path`, `expected` and `actual` hashes, and `status`:

   ```bash
   pixi run roap verify-bundle --json outputs/test/oa_stage4_outputs
   ```

## What a failure looks like

Every file is checked, and each one that does not match gets a line. Here
`analysis_ready.csv` was edited and `reports/report.md` deleted after the run
(`<repo>` stands for the absolute path of the checkout):

```text
Verifying bundle: outputs/test/oa_stage4_outputs
  Pipeline version: 2026.11.1.dev50
  Git commit: 2391e23d487e075c7e6000a1023f11773f0b1a68
  Timestamp: 2026-12-11T19-22-37Z
  MISMATCH (output): <repo>/outputs/test/oa_stage4_outputs/data/analysis_ready.csv
  MISSING (output): <repo>/outputs/test/oa_stage4_outputs/reports/report.md
  15/17 files match
Bundle FAILED verification
```

The exit code is 1. A file that cannot be read is reported as `UNREADABLE`. The
whole-run bundle of the same run reports the edited `analysis_ready.csv` too,
but not the deleted report, which it does not cover.

## What goes wrong most often

- **The wrong folder.** The folder must hold `run_bundle_manifest.json`; the
  output root of a run does not:

  ```text
  Error: Manifest not found: outputs/test/run_bundle_manifest.json
  ```

  Pass a Stage folder under it, or the run's `runs/` folder. The exit code is 1.

- **A moved or copied run.** The manifest records absolute paths, and the check
  reads the files at those paths, not in the folder you pass. After the output
  folder is renamed or moved, its files are reported `MISSING`. A copy is
  checked against the original files, so it passes while they are unchanged even
  if the copy was edited. Verify a run where it was written.
- **An output folder reused after a stopped run.** A run that stops part way
  rewrites the earlier Stages and leaves the later Stages' files from the run
  before. Their bundles then fail on their input, for example
  `MISMATCH (input): <repo>/outputs/test-range/oa_stage3_outputs/data/enhanced.csv`.
  Use a new output folder for each run.
- **A changed config file.** Config files are covered too, so editing a config
  after the run fails the check with `MISMATCH (config)`.

A bundle that verifies shows the files are the ones the run wrote. It does not
show that the results are correct.

## See also

- The [getting started tutorial](../../notebooks/getting_started.ipynb) runs
  every Stage and verifies the bundle.
- [Configure a Stage](configure-a-stage.md).
