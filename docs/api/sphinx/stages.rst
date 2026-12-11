Stages
======

Each Stage's ``run`` takes the previous Stage's dataset and its own config and
returns a :class:`~roap.stage_result.StageResult`. The other functions in the
Stage modules are the parts ``run`` is built from and are not part of this
reference.

Stage QC
--------

.. automodule:: roap.qc_ta_ph

.. autofunction:: roap.qc_ta_ph.run

Stage 1A
--------

.. automodule:: roap.stage1a

.. autofunction:: roap.stage1a.run

Stage 1B
--------

.. automodule:: roap.stage1b

.. autofunction:: roap.stage1b.run

Stage 2
-------

.. automodule:: roap.stage2

.. autofunction:: roap.stage2.run

Stage 3
-------

.. automodule:: roap.stage3

.. autofunction:: roap.stage3.run

Stage 4
-------

.. automodule:: roap.stage4

.. autofunction:: roap.stage4.run
