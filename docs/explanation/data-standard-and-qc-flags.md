# Data standard and QC flags

ROAP works toward the best-practice data standard of Jiang et al. (2021), _Best
Practice Data Standards for Discrete Chemical Oceanographic Observations_,
Frontiers in Marine Science 8:705638
([article](https://www.frontiersin.org/journals/marine-science/articles/10.3389/fmars.2021.705638/full)).
ADR-0009 (see the [ADR index](adr-index.md)) makes it the default standard. The
standard covers three things: column headers (its Table 1), a numeric QC flag
scale (its Table 2) and `-999` for a missing value. This page explains how much
of each ROAP follows, where it deviates, and how a Stage 4 verdict relates to
the flags.

## Column names: ROAP keeps its own

ROAP's canonical columns, which Stage 1A creates and every later
[Stage](../../GLOSSARY.md#pipeline) works with, keep ROAP's own names, such as
`ta_umol_kg` or `ph_observed`, rather than the Table 1 headers. The name matters
less than the quantity: several ROAP columns hold a different quantity from the
nearest Table 1 header, which no renaming would fix.
[`docs/schema-deviations.md`](https://github.com/uw-ssec/roap/blob/main/docs/schema-deviations.md)
classifies every canonical column as compatible, conditional, a deviation or
ROAP-only, and `tests/test_frontiers_schema_audit.py` fails when a canonical
column is missing from it. The main deviations are:

- oxygen and nutrients in μmol/L where Table 1 uses μmol/kg;
- one `sample_date` column with no time, where Table 1 has UTC year, month, day
  and time;
- `chlorophyll` with no recorded unit or method;
- calculated carbonate values, which have no Table 1 header;
- measured DIC, which currently lands in the calculated DIC column (#114);
- `ta_qc_status` and `ph_qc_status`, which are text statuses, not Table 2 flags.

An archive whose workbooks use Table 1 headers, or any other headers, can map
them onto ROAP's columns with `configs/schema_aliases.yaml`. An alias only
copies a column; it cannot convert a unit or change what a value means.

## Missing values: `-999` only at the edges

- **Reading.** A workbook cell equal to `-999`, as a number or as text such as
  `-999.00`, is read exactly as an empty cell would be.
- **Inside the pipeline.** Every Stage output, `analysis_ready.csv` included,
  keeps missing values as empty cells.
- **Writing the export.** Only `data/analysis_ready_export.csv`, Stage 4's
  QC-flag export, writes `-999`: for every missing number, text and date, so it
  has no empty cell.

## Verdicts and QC flags

ROAP gives two kinds of quality information, at two levels.

**The Stage 4 verdict, per row.** Stage 4 writes a verdict for each row to
`analysis_audit_status` and the reasons to `analysis_audit_reason_codes`. A
[Sample](../../GLOSSARY.md#rows) gets `FAIL` when any FAIL reason applies, else
`REVIEW` when any REVIEW reason applies, else `PASS`.
[CRM](../../GLOSSARY.md#rows) and [Standard](../../GLOSSARY.md#rows) rows get
`CRM_QC` and `STD_QC` instead (see [Row roles](row-roles.md)).

| Verdict | Reason codes                                                                                                                                                                                                                                                          |
| ------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| FAIL    | `missing_key`, `missing_required_analysis`, `stage3_strict_issue`, `strict_dic_species_fail`, `strict_dic_unit_mismatch`, `unknown_solver`, `unknown_input_pair`, `unknown_carbonate_constants`, `unknown_carbonate_ph_scale`, `unknown_carbonate_output_temperature` |
| REVIEW  | `duplicate_complete_key`, `range_flag`, `stage3_issue`, `replicate_conflict_carried`, `strict_dic_unit_missing`, `strict_dic_audit_not_run`, `strict_dic_values_missing`, `dic_robust_issue`, `ph_diag_issue`, `ph_diag_robust_issue`                                 |

The verdict is ROAP's own and not part of the standard. Nothing is removed:
`analysis_ready.csv` keeps every row with its verdict and reasons, and the
analyst decides which verdicts to use. The
[Stage 4 tutorial](../../notebooks/08_stage4.ipynb) shows the verdicts on the
example workbook.

**The QC flag, per value.** The QC-flag export gives each measured and
calculated parameter a `<column>_qc_flag` column on the Table 2 scale:

| Flag | Table 2 meaning                                          | When ROAP writes it                                                                                                      |
| ---- | -------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------ |
| 9    | Missing value                                            | The value is missing. This wins over every other flag.                                                                   |
| 4    | Known bad                                                | A check that makes the row FAIL fired on this parameter.                                                                 |
| 3    | Questionable                                             | A check that makes the row REVIEW fired on this parameter.                                                               |
| 2    | Acceptable                                               | A measured parameter whose column Stage 4's [Range policy](../../GLOSSARY.md#pipeline) checked in this run, with no hit. |
| 1    | Not evaluated                                            | A measured parameter whose column was not range-checked in this run.                                                     |
| 0    | Interpolated (GLODAP also uses it for calculated values) | A calculated parameter with no hit.                                                                                      |

ROAP does not write flag 6 (median of replicates).

### How a verdict maps to a flag

A flag is not copied from the row's verdict. It comes from the same individual
checks that the reason codes summarise, each tied to the parameters it is about
(`roap.qc_flag_export.FLAG_RULES`):

- A Range policy hit, reason code `range_flag`, gives 3 on the column that was
  out of range, and on no other.
- A pH check, for example a mismatch between observed and calculated pH, gives 3
  or 4 on `ph_best` and `ph_co2sys`, depending on whether it makes the row
  REVIEW or FAIL.
- A DIC check gives 3 or 4 on DIC and the carbonate species columns it compares.

Some reasons for a verdict concern the row rather than a value, so they set no
parameter flag (`roap.qc_flag_export.NOT_MAPPED`): a missing key, a duplicate
row, a replicate conflict, missing carbonate provenance and a DIC audit that did
not run. A Sample can therefore be `FAIL` with no parameter flagged 3 or 4. The
verdict and the reason codes stay in the export beside the flags, so nothing is
lost. `tests/test_qc_flags_complete.py` checks that every check behind a verdict
is either mapped to parameters or listed as not mapped.

The export has known limitations, which its module docstring records: measured
DIC is flagged 0 because it lands in the calculated column (#114); with the
Stage 4 carbonate calculation on, Stage 3's consistency flags were computed on
the values the workbook supplied, not on the recomputed ones; and a failed TA
CRM batch or pH Standard check does not change any Sample's flags.

### Why both

The standard's flags describe one value each, which is what an archive needs.
The verdict describes a row, which is what an analyst choosing rows needs, and
it can carry reasons, such as a missing key, that belong to no single value.
Keeping the verdict in `analysis_ready.csv` and adding the flags in a separate
export means neither changes the other.

## The export file

`data/analysis_ready_export.csv` holds Sample rows only, in a fixed column
order: identity and position columns, then each parameter followed by its flag,
then the five carbonate provenance columns (see
[Carbonate chemistry](carbonate-chemistry.md)) and the verdict with its reason
codes. `roap export` turns it into the data sheet of the SDG 14.3.1 Data Portal;
[`docs/sdg1431-export.md`](https://github.com/uw-ssec/roap/blob/main/docs/sdg1431-export.md)
describes that file.
