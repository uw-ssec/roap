---
type: Decision
title: How roap export builds the SDG 14.3.1 data sheet and metadata values
description:
  "roap export reads the QC-flag export of a finished run and writes the
  portal's data sheet plus a CSV of metadata values; it never rewrites the IOC
  template, and nothing has been uploaded yet."
tags: [export, sdg1431, goa-on, p3, adr-0001]
generated: { by: agent/claude-code, at: "2026-12-09T00:53:20Z" }
status: draft
---

## Scope and status

This note records the design choices behind `roap export`, built for
[#20](https://github.com/uw-ssec/roap/issues/20) in three pull requests: the
engine (#148), the command (#149) and the metadata values (#150). The choice of
target is the amendment of ADR-0001 in
[engineering decision 1](engineering-decisions.md). The user-facing description
is `docs/sdg1431-export.md`; this note holds the reasons and the open points.

The choices below were made by the AI conductor of the P3 work and merged on the
maintainer's approval. The lab has not confirmed any of them: six questions to
the lab are open in #20, and no file has been uploaded to the portal.

## What the portal wants

Found on 2026-12-08 from the portal's own documents (linked in
[Reference Links](../references/links.md)):

- GOA-ON has no file format and no sandbox for discrete (bottle) data. Its own
  portal is an inventory of platforms. Discrete data goes to the IOC-UNESCO SDG
  14.3.1 Data Portal.
- The portal takes two Excel files: a data sheet and a metadata sheet of 240
  numbered rows.
- In the data sheet only the date, time, latitude and longitude columns are
  fixed. Other columns are free when the metadata sheet maps them.
- The portal checks a file only on upload, with an OceanExpert account.

## Decisions for the data sheet

| Decision                                                                                   | Reason                                                                                                                                    |
| ------------------------------------------------------------------------------------------ | ----------------------------------------------------------------------------------------------------------------------------------------- |
| The input is `oa_stage4_outputs/data/analysis_ready_export.csv`, not a new Stage output    | The QC-flag export already has Sample rows only, the 0 to 9 flags and the verdict. No Stage changes, so the golden baseline is untouched. |
| The command runs no Stage                                                                  | The export must carry the verdicts of the run the user would report (see [run configuration](../project/run-configuration.md)).           |
| The CSV is read as text (`dtype=str`, `keep_default_na=False`)                             | A cruise ID such as `007` or `NA` must reach the sheet unchanged.                                                                         |
| Measured values only; a TA or pH value from a non-measured source is blank with flag 9     | The portal asks for measured variables. `MEASURED_TA_SOURCES` and `MEASURED_PH_SOURCES` in `sdg1431_export.py` name the measured sources. |
| `-999` becomes an empty cell                                                               | The portal reads mapped columns as numbers and has no missing-value code.                                                                 |
| A measured pH off the total scale, or with no scale, is an error and no file is written    | The portal takes total-scale pH. Converting is a science decision the export does not make.                                               |
| `TIME_UTC` is blank when every sample time is midnight                                     | Such a workbook had dates only; writing `00:00:00` would claim a time.                                                                    |
| Text cells are written as text, never as formulas                                          | openpyxl turns a string that starts with `=` into a formula. A review found this; a cruise ID could be read as one.                       |
| REVIEW and FAIL rows are included, exit code 0, and the summary prints the verdict counts  | Leaving rows out is the lab's decision. The sheet has no verdict column, so the command says when such rows are present.                  |
| Errors give one `Error:` line, exit 1 and no file; a wrong `--out` suffix is a usage error | Hand runs of the first version showed two tracebacks (output folder missing, 0-byte CSV); both are now one-line errors with tests.        |

## A REVIEW row can carry flag 2

The flags are passed through from the QC-flag export. Some verdict signals set
no parameter flag by design (`NOT_MAPPED` in `src/roap/qc_flag_export.py`), for
example `flag_stage2_replicate_conflict_carried`. The DIC checks flag only the
calculated DIC group, which the sheet does not carry. A row can therefore be
REVIEW or FAIL while its TA and pH show flag 2 in the sheet. Whether such rows
should get flag 3, or be left out, is one of the questions to the lab in #20.
The answer suggested to the lab on 2026-12-10 is to keep every row and set flag
3 on the measured values concerned in these two cases; it is not implemented
(see [submission guidance](../domain/sdg1431-submission-guidance.md)).

## Decisions for the metadata values

| Decision                                                                               | Reason                                                                                                       |
| -------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------ |
| ROAP never writes or changes the IOC metadata template                                 | openpyxl drops the template's data-validation rules when it loads the file, so rewriting it would damage it. |
| `--metadata-values FILE.csv` writes `number`, `element`, `value` for the user to paste | The row number and the element name let the user check the row before pasting.                               |
| Only rows the run can fill are written (up to 32 of 240, `METADATA_ELEMENTS`)          | The rest is about people, instruments and methods, which only the lab knows.                                 |
| A row is left out when the run has nothing for it                                      | An empty value would look like an answer.                                                                    |
| The pH temperature of measurement (row 122) uses only rows whose pH is exported        | A review found that rows without an exported pH widened the stated range.                                    |
| Row 130, the temperature at which pH is reported, is not filled                        | The pipeline does not convert pH, so this is the lab's fact.                                                 |
| Both output paths are checked before either file is written                            | A refused run leaves no new file.                                                                            |
| A `--metadata-values` path that is the QC-flag export the command reads is refused     | A review found that `--overwrite` could otherwise replace the run's own export.                              |

## Known uncertainties

- **Rows 45 and 46.** The template labels row 45 easternmost and row 46
  westernmost. Its help text for the same entries (12.3, 12.4) describes them
  the other way round. The values follow the row labels.
- **Row 64.** The template's element name has a trailing space; the code trims
  it.
- **Depth unit.** The values file says `m` (the template's list offers `cm` and
  `m`); row 2 of the data sheet says `meters`, as the data template does.
- **Flag scheme.** The "flag scheme" rows hold one sentence describing ROAP's
  flags after Jiang et al. (2021) Table 2 (`FLAG_SCHEME_TEXT`). The template
  points to named flag sets; whether the portal wants one of those is not known.
  The named sets are the ODV list of quality flag sets, and GOA-ON's 2024
  invitation asks for a "data quality flag (e.g., WOCE flags)" (found
  2026-12-10, see
  [submission guidance](../domain/sdg1431-submission-guidance.md)). See
  [Data Standards](../domain/data-standards.md) for the flag scale.
- **Uncertainty rows.** The portal requires an estimate of measurement
  uncertainty in the metadata. The values file fills none of the uncertainty
  rows; the lab has to.
- **Antimeridian.** A transect that crosses longitude 180 gets wrong easternmost
  and westernmost values.
- **Line endings.** The values CSV uses the operating system's line ending.

## What would change this note

- The lab's answers to the six questions in #20.
- The portal's report on the first draft upload.
- A decision on the NetCDF export of ADR-0001
  ([#147](https://github.com/uw-ssec/roap/issues/147)).

Source: `src/roap/sdg1431_export.py`, `src/roap/cli.py` (`export`),
`tests/test_sdg1431_export.py`, `tests/test_roap_export_cli.py`,
`docs/sdg1431-export.md`.
