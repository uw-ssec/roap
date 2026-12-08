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

2. Write the data sheet from that run, and the metadata values that go with it:

   ```bash
   pixi run roap export my_output --out my_output/sdg1431_data.xlsx \
     --metadata-values my_output/sdg1431_metadata_values.csv
   ```

   The command reads
   `my_output/oa_stage4_outputs/data/analysis_ready_export.csv`. It runs no
   Stage. It won't replace an existing file unless you add `--overwrite`, and it
   checks both output files before it writes either. `--metadata-values` is
   optional; it writes the CSV file described in
   [Filling in the metadata sheet](#filling-in-the-metadata-sheet), after the
   data sheet, and refuses to write it over the QC-flag export it reads. If that
   second write fails, the command stops with an error, but the data sheet it
   has already written stays.

3. Read the summary the command prints. It gives the number of rows, the Stage 4
   verdicts (PASS, REVIEW, FAIL) of those rows, how many TA (`ALKALI`) and pH
   (`PH_TOT`) values were written and, with `--metadata-values`, how many
   metadata values.

4. Fill in the portal's metadata sheet from the IOC
   [metadata template](https://oceanexpert.org/downloadFile/44740). Follow the
   [metadata instructions](https://oceanexpert.org/downloadFile/44351). Paste in
   the values from step 2, then fill in the rest by hand. ROAP doesn't write or
   change the template.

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
  sheet that the flags follow this scheme; the `--metadata-values` file has the
  text for each variable's "Data quality flag scheme" row.

## Filling in the metadata sheet

The IOC metadata template is an Excel sheet of numbered rows, with the columns
"Number", "Metadata element name" and "Your input". Most rows are about people,
instruments and methods, which only your lab knows. Some rows describe the data
sheet itself, and `--metadata-values` writes those to a CSV file (UTF-8) with
three columns:

- `number`: the template's row number ("Number").
- `element`: the template's "Metadata element name" for that row, so you can
  check you are on the right row.
- `value`: the text to paste into "Your input" on that row.

The file holds only the rows ROAP can fill from the run:

| Rows       | What                                                                                                         |
| ---------- | ------------------------------------------------------------------------------------------------------------ |
| 41, 42     | First and last day of measurement (`DATE_UTC`), as YYYY-MM-DD                                                |
| 43, 44     | Site longitude and latitude, when every row has the same position                                            |
| 45 to 48   | Easternmost and westernmost longitude, northernmost and southernmost latitude, when positions differ         |
| 59         | Cruise ID: the distinct `MOORING_NAME` values, joined with `; `                                              |
| 64, 65     | Depth: column `DEPTH_SAMPLING`, unit `m`                                                                     |
| 86 to 96   | TA: column `ALKALI`, unit, measured, flag column and flag scheme                                             |
| 112 to 122 | pH: column `PH_TOT`, total scale, flag column, flag scheme, and the temperature of measurement from `PH_TMP` |
| 201 to 209 | Temperature: column `CTDTMP`, unit, flag column and flag scheme                                              |
| 214 to 222 | Salinity: column `CTDSAL`, unit, flag column and flag scheme                                                 |
| 227 to 230 | Var1: column `PH_TMP`, its full name and unit                                                                |

A row is left out when the run has nothing for it: for example, the TA rows when
no row has a TA value. Numbers are rounded to 6 decimal places. The flag scheme
text describes ROAP's flags (see
[Rules the file follows](#rules-the-file-follows)).

Open the template, find each `number` in its "Number" column and paste the
`value` into "Your input". Everything else in the template is for your lab to
fill in. The values file doesn't replace the template: the portal wants the
template, filled in.

- `PH_TMP` is not in the portal's data template. The values file describes it in
  the template's "Var1" block for an additional variable: abbreviation `PH_TMP`,
  the temperature at which pH was measured, in decimal C.
- `MOORING_NAME` holds your cruise ID.
- `CTDTMP` and `CTDSAL` are the template's names. They are used whatever
  instrument measured temperature and salinity, so name your instrument in the
  metadata sheet.
- **Check rows 45 and 46 when you paste.** In the IOC template, row 45 is
  labelled easternmost and row 46 westernmost, but the template's help text for
  the same two entries (12.3 and 12.4) describes them the other way round. The
  values file follows the row labels: the largest longitude goes in row 45.
- A transect that crosses the antimeridian (longitude 180) gets the wrong
  easternmost and westernmost longitudes, because they are a plain largest and
  smallest value.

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

- The metadata sheet. ROAP writes the values it knows (`--metadata-values`); you
  paste them into the IOC template and fill in the rest by hand (step 4).
- A NetCDF file. That is tracked in
  [#147](https://github.com/uw-ssec/roap/issues/147).
