# API reference

The [API reference](/api/index.html) documents the Python interface of the
`roap` package under `src/roap/`, rendered from its docstrings:

- `roap.pipeline.run_pipeline`, which runs Stage QC and Stages 1A to 4;
- each Stage's `run` function and the `StageResult` it returns;
- the `roap.row_roles` and `roap.stage_config` modules;
- the `roap` command line, as `roap --help` and each command's `--help` print
  it.

It is a separate Sphinx site, built with this book by `pixi run docs-build`.
