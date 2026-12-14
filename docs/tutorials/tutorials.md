# Tutorials

The tutorials are the notebooks in `notebooks/`. The documentation build runs
each one on the synthetic example workbook, `examples/example_data.xlsx`, so
every table, verdict and figure on these pages is what the code produces today.
You can run the same notebooks yourself: start JupyterLab with
`pixi run jupyter lab notebooks/`, then open one and run all cells.

- [Getting started](../../notebooks/getting_started.ipynb): install ROAP, run
  every Stage on the example workbook, read `analysis_ready.csv` and check the
  run bundle with `roap verify-bundle`.

One tutorial per Stage, in pipeline order. Each shows what the Stage does, its
config, its outputs and how to read its report and figures:

- [Stage QC](../../notebooks/02_ta_ph_qc.ipynb): TA CRM QC and pH Standard QC
- [Stage 1A](../../notebooks/04_stage1a.ipynb): canonical schema and presence
  flags
- [Stage 1B](../../notebooks/05_stage1b.ipynb): best-source analysis fields
- [Stage 2](../../notebooks/06_stage2.ipynb): replicate harmonisation and
  duplicate checks
- [Stage 3](../../notebooks/07_stage3.ipynb): carbonate-system integrity checks
- [Stage 4](../../notebooks/08_stage4.ipynb): analysis audit and PASS / REVIEW /
  FAIL verdicts

Each Stage tutorial runs on its own. Left with no `INPUT_CSV`, Stages 1A to 4
first run the whole pipeline on the example workbook and read the previous
Stage's output from that run; set `INPUT_CSV` and `OUT_DIR` to run a Stage on
your own data.

- [Results and plotting](../../notebooks/oa_figures.ipynb): time series, depth
  profiles, box plots, cross-plots and a station map of the Samples in a
  workbook or an `analysis_ready.csv`, drawn here from the example workbook,
  which has one cruise, one transect and one month, so some figures show little.

## Not on the site

- **The extended figures notebook.** `notebooks/oa_figures_extended.ipynb` is a
  working notebook for a finished run with several transects and months. It
  reads that run's `analysis_ready.csv`, so it is not built here.
- **Notebooks 01 and 03.** `01_excel_viewer.ipynb` previews a workbook and
  `03_qc_output_review.ipynb` browses Stage QC's output files. They are optional
  helpers for looking at files, not Stages, so they are left out; 03 also reads
  what notebook 02 wrote, so it cannot run on its own.
