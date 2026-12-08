# Export for the SDG 14.3.1 Data Portal

`roap export` writes your Samples as an Excel data sheet for IOC-UNESCO's
[SDG 14.3.1 Data Portal](https://oa.iode.org). This page explains what the file
is for, how to make it, and what it does and doesn't contain. It is part of
[#20](https://github.com/uw-ssec/roap/issues/20).

## Why this file

GOA-ON has no file format for discrete (bottle) data. It asks its members to
submit discrete data to the SDG 14.3.1 Data Portal instead. The portal takes an
Excel data sheet built from its template, plus a metadata sheet. `roap export`
writes the data sheet.

## Steps

1. Run the pipeline on your workbook:

   ```bash
   pixi run roap run my_data.xlsx my_output
   ```

   The export carries whatever this run decided, so export from the run you
   would report: give `roap run` the same `--config-dir` you use for your real
   runs. Without it, each Stage uses its built-in default settings, which can
   give different Stage 4 verdicts for the same workbook.

2. Write the data sheet from that run:

   ```bash
   pixi run roap export my_output --out my_output/sdg1431_data.xlsx
   ```

   The command reads
   `my_output/oa_stage4_outputs/data/analysis_ready_export.csv`. It runs no
   Stage. It won't replace an existing file unless you add `--overwrite`.

3. Read the summary the command prints. It gives the number of rows, the Stage 4
   verdicts (PASS, REVIEW, FAIL) of those rows, and how many TA (`ALKALI`) and
   pH (`PH_TOT`) values were written.

4. Fill in the portal's metadata sheet by hand, from the IOC
   [metadata template](https://oceanexpert.org/downloadFile/44740). Follow the
   [metadata instructions](https://oceanexpert.org/downloadFile/44351). ROAP
   doesn't write this sheet.

5. Sign in to the portal with an [OceanExpert](https://oceanexpert.org) account.
   Upload the two sheets as a draft. Check the portal's report on your upload
   before you publish.

The portal's own documents:

- [Data template](https://oceanexpert.org/downloadFile/44711)
- [Metadata template](https://oceanexpert.org/downloadFile/44740)
- [Metadata instructions](https://oceanexpert.org/downloadFile/44351)
- [Methodology](https://oceanexpert.org/downloadFile/44514)

## What is in the file

One worksheet, `data`. Row 1 holds the column names, row 2 the units, and the
data starts in row 3. There is one row per Sample row of the run, in the same
order. The columns are a subset of the portal template's, in this order:

| Column           | Taken from (`analysis_ready_export.csv`) | Unit (row 2)    |
| ---------------- | ---------------------------------------- | --------------- |
| `MOORING_NAME`   | `cruise_id`                              |                 |
| `LATITUDE`       | `latitude_deg`                           | decimal degrees |
| `LONGITUDE`      | `longitude_deg`                          | decimal degrees |
| `DATE_UTC`       | `sample_date`                            |                 |
| `TIME_UTC`       | `sample_date`                            |                 |
| `DEPTH_SAMPLING` | `depth_m`                                | meters          |
| `CTDTMP`         | `temperature_insitu_c`                   | decimal C       |
| `CTDTMP FLAG`    | `temperature_insitu_c_qc_flag`           |                 |
| `CTDSAL`         | `salinity`                               | PSU             |
| `CTDSAL FLAG`    | `salinity_qc_flag`                       |                 |
| `ALKALI`         | `ta_best_umolkg`                         | umol/kg         |
| `ALKALI FLAG`    | `ta_best_umolkg_qc_flag`                 |                 |
| `PH_TOT`         | `ph_best`                                | total scale     |
| `PH_TOT FLAG`    | `ph_best_qc_flag`                        |                 |
| `PH_TMP`         | `temperature_measurement_c`              | decimal C       |

The table comes from `COLUMN_MAP` and `UNITS` in `src/roap/sdg1431_export.py`.

## Rules the file follows

- **Measured values only.** No calculated parameter is exported. A TA or pH
  value that did not come from a measured column is left blank and flagged 9, so
  `ALKALI` and `PH_TOT` can have fewer values than there are rows. The command's
  summary tells you how many were written.
- **Total-scale pH only.** The portal takes pH on the total scale. If a measured
  pH is on another scale, the command stops with an error and writes no file.
- **Blank cells for missing values.** The portal has no missing-value code, so
  every `-999` in the run's output becomes an empty cell.
- **`TIME_UTC` is blank when the workbook has dates only.** If every sample date
  is at midnight, the run had no times, and the whole column is left blank.
- **Dates and times are taken as UTC.** `DATE_UTC` and `TIME_UTC` come from
  `sample_date`, which the pipeline labels as UTC. The workbook records no time
  zone, so check that your sample dates and times really are UTC.
- **Flags are ROAP's own.** The `FLAG` columns hold ROAP's 0 to 9 quality flags,
  after Jiang et al. (2021) Table 2, passed through unchanged. In this file a
  flag is 1 (not evaluated), 2 (range check ran), 3 (a REVIEW check fired on
  this value), 4 (a FAIL check fired on this value) or 9 (missing, or a TA or pH
  value left blank because it was not a measured value). Say in the metadata
  sheet that the flags follow this scheme.

## Filling in the metadata sheet

The IOC metadata template has a row "Variable abbreviation in data files" for
Depth, TA, pH, Temperature and Salinity. Enter the column names of this file
there:

| Variable    | Abbreviation     |
| ----------- | ---------------- |
| Depth       | `DEPTH_SAMPLING` |
| TA          | `ALKALI`         |
| pH          | `PH_TOT`         |
| Temperature | `CTDTMP`         |
| Salinity    | `CTDSAL`         |

- `PH_TMP` is not in the portal's data template. Describe it in the template's
  "Var1" block for an additional variable: abbreviation `PH_TMP`, the
  temperature at which pH was measured, in decimal C.
- `MOORING_NAME` holds your cruise ID.
- `CTDTMP` and `CTDSAL` are the template's names. They are used whatever
  instrument measured temperature and salinity, so name your instrument in the
  metadata sheet.

## REVIEW and FAIL rows are included

The file holds every Sample row, whatever its Stage 4 verdict. The sheet has no
verdict column, so you can't see in it which rows are REVIEW or FAIL.

To see them:

- The command's summary gives the PASS, REVIEW and FAIL counts, and says so when
  REVIEW or FAIL rows are included.
- `oa_stage4_outputs/data/analysis_ready_export.csv` has the verdict of each row
  in `analysis_audit_status` and the reasons in `analysis_audit_reason_codes`.

Decide what to do about those rows before you upload. A FAIL check on a value
shows as flag 4 on that value, and a REVIEW check as flag 3. But some checks
change no flag, and some fire on values this file doesn't carry, so a REVIEW or
FAIL row can have no flag 3 or 4 in the sheet. The verdict column is the one to
trust.

## What has not been tested

Nothing has been uploaded to the portal yet. The tests check the file against
the portal's published rules (column names, units, cell types, blank missing
values, total-scale pH). They can't show that the portal accepts the file. The
first draft upload will.

## What is not done

- The metadata sheet. You fill it in by hand (step 4).
- A NetCDF file. That is tracked in
  [#147](https://github.com/uw-ssec/roap/issues/147).
