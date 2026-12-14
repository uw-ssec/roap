# Pipeline architecture: one engine, three doors

ROAP can be run from the command line, from a desktop GUI and from notebooks.
All three run the same code in the `roap` package under `src/roap/`. This page
explains how that code is laid out, how each way of running it reaches it, and
why it was built that way (ADR-0010 and ADR-0011 in the
[ADR index](adr-index.md)).

## The engine: six Stages and one runner

The pipeline is six [Stages](../../GLOSSARY.md#pipeline), always in the same
order. Each Stage reads the previous Stage's output, adds its own columns, flags
and reports, and writes the input of the next one:

| Stage | Id   | Module          | Reads                      | Main output                                                    | Output folder                |
| ----- | ---- | --------------- | -------------------------- | -------------------------------------------------------------- | ---------------------------- |
| QC    | `02` | `roap.qc_ta_ph` | the sheets of the workbook | `sheet_<name>/data/derived.csv`                                | `oa_prelim_data__qc_outputs` |
| 1A    | `04` | `roap.stage1a`  | Stage QC's `derived.csv`   | `data/staged.csv`                                              | `oa_stage1a_outputs`         |
| 1B    | `05` | `roap.stage1b`  | Stage 1A's `staged.csv`    | `data/analysis_ready_samples.csv`                              | `oa_stage1b_outputs`         |
| 2     | `06` | `roap.stage2`   | Stage 1B's output          | `data/enhanced.csv`                                            | `oa_stage2_outputs`          |
| 3     | `07` | `roap.stage3`   | Stage 2's `enhanced.csv`   | `data/enhanced.csv`                                            | `oa_stage3_outputs`          |
| 4     | `08` | `roap.stage4`   | Stage 3's `enhanced.csv`   | `data/analysis_ready.csv` and `data/analysis_ready_export.csv` | `oa_stage4_outputs`          |

The id is the number of the Stage's notebook. It names the Stage's config file
(`02_ta_ph_qc.yaml` to `08_stage4.yaml`) and is what `--start-from` takes.

Two pieces hold the engine together:

- **A Stage's `run` function.** Each Stage module has one entry point, `run`. It
  takes the Stage's input as a pandas DataFrame (Stage QC takes the workbook's
  sheets) and the Stage's config, and returns a `StageResult`: the output
  tables, reports, figures and manifest entries, each keyed by its path relative
  to the Stage's output folder. `run` reads and writes no file.
  `roap.stage_result.write_stage_result` saves a result under a folder and
  writes that Stage's run bundle (the SHA-256 of its input, configs and
  outputs).
- **The runner.** `roap.pipeline.run_pipeline` is the only code that runs the
  Stages in order. It finds each Stage's config file in the config folder, reads
  each Stage's input from the previous Stage's output folder, calls the Stage's
  `run`, saves the result, and finally writes `run_bundle_manifest.json`, the
  run bundle of the whole run.

A Stage's config comes from `roap.stage_config.load_stage_config`, whichever
door runs it: the Stage's built-in defaults, overridden by its config file when
there is one. The [how-to guides](../how-to/how-to-guides.md) are the place for
configuring a Stage, and the [API reference](/api/index.html) documents
`run_pipeline`, each `run` function and `StageResult`.

## The three doors

```{mermaid}
flowchart TD
    GUI["Desktop GUI: tools/roap_app.py or Alka"] -->|"starts as a child process"| SH["run_pipeline.sh (pixi run pipeline)"]
    SH -->|"python -m roap run"| CLI["roap run"]
    CLI --> RP["roap.pipeline.run_pipeline"]
    GS["notebooks/getting_started.ipynb"] --> RP
    RP -->|"each Stage in order"| RUN["Stage run functions: QC, 1A, 1B, 2, 3, 4"]
    NB["Stage notebooks 02, 04 to 08"] -->|"one Stage each"| RUN
    RUN --> SR["StageResult, saved by write_stage_result"]
```

**Command line.** `roap run` calls `run_pipeline` in its own process.
`run_pipeline.sh`, which `pixi run pipeline` starts, checks its arguments and
then runs `python -m roap run` with them. The only notebooks it still runs
itself are the optional viewer and review notebooks 01 and 03, through
Papermill, when you pass `--include-viewer` or `--include-review`. The two
differ in one default: `roap run` writes the run bundle under
`<output folder>/runs/`, while `run_pipeline.sh` passes `--runs-dir` pointing at
the `runs/` folder of the repository checkout.

**Desktop GUI.** There are two GUIs, the launcher `tools/roap_app.py` and Alka
(`roap.alka`). Neither holds any Stage logic. Each builds a `run_pipeline.sh`
command from the options you choose, starts it as a child process and shows its
output, then summarises the verdicts from the Stage 4 output. Alka can first
write `configs/08_stage4.yaml` to switch on the carbonate calculation (see
[Carbonate chemistry](carbonate-chemistry.md)) and then passes
`--config-dir configs`.

**Notebooks.** `getting_started.ipynb` calls `run_pipeline` for a whole run. The
Stage notebooks (`02_ta_ph_qc.ipynb` and `04_stage1a.ipynb` to
`08_stage4.ipynb`) each run one Stage: they load the Stage's config, call its
`run`, save the result with `write_stage_result`, and add views a person reads,
such as tables and figures. They do not chain Stages. A Stage notebook left
without an `INPUT_CSV` first runs `run_pipeline` on the example workbook to get
the previous Stage's output. The [tutorials](../tutorials/tutorials.md) are
these notebooks, run on the example workbook.

## Why it is built this way

**One engine (ADR-0010).** The result of a run should depend on the workbook and
the configs, not on which door was used. So all three doors call the same Stage
code in `src/roap/`, and none of them carries its own copy of a check or a
default.

**Notebooks are thin doors (ADR-0011).** Earlier, the notebooks were the engine
in practice: a run executed each Stage notebook through Papermill, and the Stage
order, the merging of configs and the file names were written out in each
notebook. That made "one engine" untrue, let the order in which configs were
applied differ from door to door, and meant a test of one Stage had to execute a
notebook in a separate process. ADR-0011 moved that orchestration into
`run_pipeline` and gave each Stage a `run` function that does no disk IO. A test
can now call a Stage's `run` on a DataFrame and inspect its `StageResult` in
memory, and the Stage order is written down in one place.

Two other options were rejected. Keeping Papermill as the orchestrator, with
`run` called inside each notebook, would have kept Jupyter as a hidden part of
every run. Dropping the notebooks would have lost the per-Stage view that helps
a person understand and check one Stage.

## What follows from it

- A Stage notebook and a full run give the same Stage data for the same input,
  config file and schema alias file, because both call the same `run`. A full
  run picks these files up from its config folder; a Stage notebook uses none
  unless you set its `CONFIG_PATH` and, where the Stage reads aliases, its
  `SCHEMA_ALIASES_CONFIG` parameter.
- The GUIs add nothing to a run except the config file Alka may write, so a GUI
  run and a `run_pipeline.sh` run with the same options and config folder are
  the same run.
- A notebook that runs one Stage on its own reads the previous Stage's output
  from disk. Nothing checks that this output came from the same workbook and
  configs; the run bundle of each Stage records which files it read.
