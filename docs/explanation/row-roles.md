# Row roles and CRM and Standard rows

A cruise workbook mixes three kinds of rows: measurements of seawater, and
measurements that check the instruments. ROAP gives every row a
[Row role](../../GLOSSARY.md#rows), one of:

- **[Sample](../../GLOSSARY.md#rows)**: a measurement of environmental seawater;
- **[CRM](../../GLOSSARY.md#rows)**: a measurement of a certified reference
  material, which checks and corrects total alkalinity (TA) against its batch's
  [Certified value](../../GLOSSARY.md#rows);
- **[Standard](../../GLOSSARY.md#rows)**: a measurement of a pH standard, such
  as a TRIS buffer, which checks pH.

This page explains how a row gets its role, what each
[Stage](../../GLOSSARY.md#pipeline) does with CRM and Standard rows, and why
(ADR-0006 and ADR-0012 in the [ADR index](adr-index.md)).

## The Tag prefix decides, once

Stage QC decides each row's role from its [Tag prefix](../../GLOSSARY.md#rows)
and nothing else, before it does anything with the data. The tag is the
`sample_tag` column, unless Stage QC's `SAMPLE_TAG_COL` names another one. A row
whose tag starts with the CRM prefix is a CRM, one whose tag starts with the
Standard prefix is a Standard, and every other row is a Sample, including a row
with a blank or missing tag.

| Row role | Default Tag prefix | Example tag |
| -------- | ------------------ | ----------- |
| CRM      | `RM`               | `RM213_01`  |
| Standard | `TRIS`             | `TRIS_A`    |
| Sample   | anything else      | `S001`      |

The comparison ignores case and surrounding whitespace. The prefixes are set in
the Stage QC config as `ROW_ROLE_PREFIXES`, for example
`{CRM: RM, STANDARD: tris}`; a role left out keeps its default. Neither prefix
may be empty, and neither may start with the other, because then some tags would
match both roles.

Stage QC saves the role in a `row_role` column, as `SAMPLE`, `CRM` or
`STANDARD`, and counts the rows of each role in its manifest, with the number of
Sample rows that have no tag. Every later Stage reads the `row_role` column
through `roap.row_roles` (`is_sample`, `is_crm`, `is_standard`) and never
decides a role again. An input without a `row_role` column stops Stages 1A to 3
with a message to rerun Stage QC. Stage 4 falls back to the older
`row_classification` column for inputs written before `row_role` existed.

### `sample_type` is checked, not used

A workbook may also have a `sample_type` column that says `crm`, `std` or
`sample`. It never decides a role, but Stage QC checks it against the Tag
prefix. A row whose `sample_type` says `crm` or `std` while its Tag prefix gives
another role stops the run before any correction, with an error that lists each
such row, its tag and its `sample_type`. `roap validate` reports the same rows
as errors before a run. The opposite case is allowed: a row with a CRM or
Standard Tag prefix whose `sample_type` says `sample` takes its role from the
Tag. Other `sample_type` values, and blanks, are not checked.

### Why the Tag prefix only

A role decided in one place, from one column, is a role every Stage agrees on.
If each Stage derived roles itself, from `sample_type`, from QC flags or from
the tag, two Stages could treat the same row differently. With a single rule
there is nothing to reconcile: if `sample_type` disagrees with the Tag, that is
a mistake in the workbook to fix, not a choice the code makes quietly. The check
exists because the quiet outcome would be the worst one: a CRM row whose tag
lacks the prefix would otherwise become a Sample and enter the seawater results.

## What each Stage does with CRM and Standard rows

CRM and Standard rows go through every Stage and reach the final output. What
changes is which checks and statistics they take part in.

| Stage | CRM and Standard rows                                                                                                                                                                                                                                                                                                                                                                                                                                                                |
| ----- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| QC    | Used. The TA of the CRM rows is compared with the Certified value of the CRM batch (`CRM_BATCH`, values from `configs/crm_certified_values.yaml`) to decide the TA correction (`NO_ADJUST`, `ADJUST`, `FAIL` or `INSUFFICIENT_DATA`), which is applied to Samples only, or with `CORRECT_CRM_TOO` set to every row that is not a CRM. The pH of the Standard rows is compared with the buffer's expected pH (`PH_BUFFER`); Sample pH is corrected only with `PHSTD_CORRECT_SAMPLES`. |
| 1A    | Not compared in the duplicate check, and never flagged as a duplicate or as having an incomplete duplicate key. The [Range policy](../../GLOSSARY.md#pipeline) flags every row.                                                                                                                                                                                                                                                                                                      |
| 1B    | Kept in `analysis_ready_samples.csv` despite its name. The checks for missing core chemistry and pressure apply to Samples only. A deprecated `row_classification` column (`SAMPLE`, `CRM`, `STD`) is still written, for one release.                                                                                                                                                                                                                                                |
| 2     | Left out of duplicate groups, replicate groups, their means and standard deviations, and the replicate conflict flags. A CRM or Standard row that shares a Sample group's keys gets no group.                                                                                                                                                                                                                                                                                        |
| 3     | The row-wise carbonate checks run on every row, but only Samples form the population for the robust (median absolute deviation) outlier checks and the per-group QC counts.                                                                                                                                                                                                                                                                                                          |
| 4     | Left out of the duplicate check. The verdict in `analysis_audit_status` is `CRM_QC` for a CRM and `STD_QC` for a Standard, whatever its flags; reason codes may still be written on these rows but do not change their verdict. Samples get `PASS`, `REVIEW` or `FAIL`.                                                                                                                                                                                                              |

In the outputs of Stage 4:

- `data/analysis_ready.csv` holds every row, with its verdict;
- `data/analysis_ready_export.csv`, the QC-flag export (see
  [Data standard and QC flags](data-standard-and-qc-flags.md)), holds Sample
  rows only, and so does the SDG 14.3.1 data sheet `roap export` writes from it.

The example workbook `examples/example_data.xlsx` has 20 Samples, 4 CRM rows and
3 Standard rows, so Stage 4 gives 4 `CRM_QC` and 3 `STD_QC` verdicts besides the
20 Sample verdicts.

The Stage 4 carbonate calculation does not look at the Row role either: it
computes every row that has the inputs it needs (see
[Carbonate chemistry](carbonate-chemistry.md)).

## Why CRM and Standard rows stay out of Sample statistics

ADR-0012 keeps CRM and Standard rows out of every grouping and statistic meant
for seawater. Their values are certified or fixed, not drawn from the ocean.
Grouping them with Samples would mix CRM and Standard measurements into
replicate means and standard deviations, raise false duplicate flags where a CRM
shares a Sample's keys, and move the baseline of the outlier checks. Accuracy
comes from the CRMs and precision from duplicate seawater Samples, and Stage QC
already handles the CRMs and Standards on their own, including a CRM
repeatability table (`qc/crm_repeatability.csv`).

The Frontiers 2021 data standard defines replicates per Niskin bottle and says
nothing about reference rows, so this is ROAP's own decision, not a rule from
the standard. The ADR is marked provisional until the domain experts confirm it.
ROAP has no role for laboratory blanks; one would be added when a real workbook
shows that blanks need it.
