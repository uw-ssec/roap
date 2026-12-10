# ROAP

ROAP, the Reproducible Ocean Acidification Pipeline, runs quality control and
processing for discrete ocean acidification carbonate-chemistry data, working
toward the Frontiers in Marine Science (2021) best-practice data standard. It
takes a bench-sheet Excel workbook through TA reference-material and pH-standard
QC, then through staged checks to an analysis-ready table with a PASS / REVIEW /
FAIL verdict per Sample. Every run writes a run bundle you can verify later.

## Three ways to run it

- **Command line:** `pixi run pipeline <workbook> <output folder>` runs Stage QC
  and Stages 1A to 4.
- **Desktop GUI:** `pixi run python tools/roap_app.py` opens a launcher with the
  example workbook filled in.
- **Notebooks:** `pixi run jupyter lab notebooks/` opens the notebooks, which
  run the same Stage logic one Stage at a time.

## Where to start

- [Quickstart](getting-started/quickstart.md): install ROAP with Pixi and run it
  on the example workbook.
- [Glossary](../GLOSSARY.md): the terms these pages use, such as Stage, Row
  role, Range policy, CRM and Standard.
