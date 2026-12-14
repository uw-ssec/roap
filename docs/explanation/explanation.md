# Explanation

These pages explain how ROAP works and why it was built that way. They are for
reading when you want to understand a part of the pipeline, not for following
step by step: the [how-to guides](../how-to/how-to-guides.md) give the steps,
and the [API reference](/api/index.html) lists the functions.

- [Pipeline architecture](pipeline-architecture.md): the six
  [Stages](../../GLOSSARY.md#pipeline), the `run_pipeline` runner, and how the
  command line, the desktop GUI and the notebooks all reach the same engine.
- [Row roles](row-roles.md): how each row becomes a
  [Sample](../../GLOSSARY.md#rows), a [CRM](../../GLOSSARY.md#rows) or a
  [Standard](../../GLOSSARY.md#rows) from its
  [Tag prefix](../../GLOSSARY.md#rows), and what each Stage does with CRM and
  Standard rows.
- [Data standard and QC flags](data-standard-and-qc-flags.md): what ROAP takes
  from the Frontiers 2021 data standard, where it deviates, and how a Stage 4
  verdict relates to the 0 to 9 QC flags.
- [Carbonate chemistry](carbonate-chemistry.md): when Stage 4 calculates the
  carbonate system with PyCO2SYS, with which constants and options, and what it
  records about the calculation.
- [Architecture decision records](adr-index.md): every ADR with its status and
  where it stands in the code.

The [Glossary](../../GLOSSARY.md) defines the terms these pages use, such as
[Stage](../../GLOSSARY.md#pipeline), [Row role](../../GLOSSARY.md#rows) and
[Range policy](../../GLOSSARY.md#pipeline).
