# Run from the desktop GUI

Run the whole pipeline from a window, without typing a pipeline command.

The desktop launcher, `tools/roap_app.py`, runs the same `run_pipeline.sh` as
`pixi run pipeline`, so a run gives the same outputs and the same run bundle.

## Before you start

- A Pixi install of the repository (see the
  [Quickstart](../getting-started/quickstart.md)). The launcher needs the
  repository: it looks for `run_pipeline.sh` and `notebooks/` in the folders
  above it.
- Bash. On macOS and Linux it is there already. On Windows, install Git for
  Windows: the launcher looks for Git Bash first.

## Steps

1. From the repository root, open the window:

   ```bash
   pixi run python tools/roap_app.py
   ```

   A window titled **OA Pipeline Runner** opens. Its **Progress log** starts
   with `Environment looks good.` and the project, bash and Python paths it
   found, or with `Setup checks found issues:` and a list of what is missing.

2. Choose the files. **Input workbook (.xlsx)** is filled in with
   `examples/example_data.xlsx` and **Output folder** with `outputs/gui_run` in
   the repository. Change either with its **Browse…** button.

3. Choose a config folder, if you want one. With **Use config folder:**
   unticked, every [Stage](../../GLOSSARY.md#pipeline) uses its built-in
   defaults. Tick it to pass a folder as `--config-dir`; it is filled in with
   the repository's `configs/` folder, and **Browse…** picks another (see
   [Configure a Stage](configure-a-stage.md)).

4. Set the **Options**, if needed:

   - **Sheet index:** the zero-based sheet to read, `0` by default.
   - **Skip Parquet (CSV only)**, **Include viewer (NB 01)** and **Include
     review (NB 03)**: the `--no-parquet`, `--include-viewer` and
     `--include-review` options of `run_pipeline.sh`.
   - **Dry run (show steps, write nothing):** prints the command the run would
     use, and runs nothing.

5. Click **Run pipeline**. The status line reads
   `Running… this can take a minute or two.`, and the **Progress log** shows the
   command and every line the run prints.

6. Read the result. When the run ends, the log shows `[exit code 0]` and a count
   of the verdicts in `analysis_ready.csv`. On the example workbook:

   ```text
   Final verdicts (27 sample rows) -> CRM_QC: 4, FAIL: 3, PASS: 16, REVIEW: 1, STD_QC: 3
   ```

   The count covers every row, [CRM](../../GLOSSARY.md#rows) and
   [Standard](../../GLOSSARY.md#rows) rows included, although the line says
   `sample rows`. The status line reads `Done.`, or
   `Finished with errors — see log.` when the run stopped. Click **Open output
   folder** to see the files.

7. Check the run bundle, as in [Verify a run bundle](verify-a-run-bundle.md).
   The launcher's whole-run bundle is under `runs/` in the repository; the log
   gives its path on the `Run bundle` line.

## What goes wrong most often

- **You stopped a run.** **Cancel** stops the run and everything it started, and
  the status line then says the outputs in that folder are incomplete and must
  not be used. **Quit** during a run asks first, then does the same. Run again
  into a new output folder.
- **A config error.** The window does not check configs before the run; the run
  stops at the Stage with the bad file and the log shows the error. Run
  `pixi run validate` on the workbook with the same config folder first (see
  [Use your own cruise workbook](use-your-own-workbook.md)).
- **The window does not open, or the log lists setup problems.** Run
  `pixi install` in the repository root, then start it again with
  `pixi run python tools/roap_app.py`. It needs the Tkinter that Pixi installs,
  `roap` importable by that Python, and a Jupyter `python3` kernel.
- **Windows.** Install Git for Windows, so the launcher finds Git Bash rather
  than the WSL `bash.exe`.

## The other window: Alka

The repository has a second window, Alka, under `src/roap/alka/`, started with
`pixi run python -m roap.alka.app`. It adds a **Validate only** button, which
runs the same checks as `roap validate`, a **Compute carbonate chemistry
internally (recommended)** checkbox, and a results panel with the verdict counts
and duplicate precision. Its **Open figures notebook** button opens a plotting
notebook that needs `seaborn`, which the Pixi environment does not install.

Alka has no config folder field: it runs with the repository's `configs/`
folder. Before a run, when `configs/08_stage4.yaml` does not already match the
carbonate checkbox, Alka rewrites that file with `carbonate_calc.enabled` set to
match, dropping the file's comments. The box is unticked when Alka opens, so a
first run turns the carbonate calculation in the checked-in file off. The README
presents `tools/roap_app.py` as the desktop GUI; use Alka only if you want those
features and that behaviour.

## See also

- The [Quickstart](../getting-started/quickstart.md) runs the same pipeline from
  the command line.
- [Verify a run bundle](verify-a-run-bundle.md).
