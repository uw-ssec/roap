ROAP API reference
==================

The Python interface of ROAP, the Reproducible Ocean Acidification Pipeline,
rendered from the docstrings in ``src/roap``: the pipeline runner, each Stage's
``run`` function and the ``StageResult`` it returns, the Row role and Stage
config modules, and the ``roap`` command line.

Back to the `ROAP documentation <../index.html>`_. The
`Glossary <../glossary/index.html>`_ defines the terms the docstrings use, such
as Stage, Row role, Sample, CRM, Standard and Range policy.

.. toctree::
   :maxdepth: 2

   pipeline
   stages
   stage_result
   row_roles
   stage_config
   cli

Overview
--------

.. autosummary::

   roap.pipeline.run_pipeline
   roap.qc_ta_ph.run
   roap.stage1a.run
   roap.stage1b.run
   roap.stage2.run
   roap.stage3.run
   roap.stage4.run
   roap.stage_result.StageResult
   roap.stage_result.write_stage_result
   roap.row_roles.RowRole
   roap.row_roles.assign_row_roles
   roap.stage_config.StageConfig
   roap.stage_config.load_stage_config
