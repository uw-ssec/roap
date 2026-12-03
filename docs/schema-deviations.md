# Schema deviations from the Frontiers 2021 data standard

This page compares every ROAP canonical column with Table 1 of Jiang et al.
(2021), _Best Practice Data Standards for Discrete Chemical Oceanographic
Observations_, Frontiers in Marine Science 8:705638
([Table 1](https://www.frontiersin.org/journals/marine-science/articles/10.3389/fmars.2021.705638/full#T1)).
It is part of #15.

ROAP keeps its own column names. Nothing on this page renames an engine column.
An archive that uses Table 1 headers (or any other headers) can map them onto
ROAP's columns with `configs/schema_aliases.yaml`. A copy can't convert units or
change what a value means, though, so this page records where a ROAP column and
a Table 1 header are **not** the same quantity.

`tests/test_frontiers_schema_audit.py` keeps this page honest. It fails if a
canonical column in `roap.schema.DEFAULT_CONFIG["canonical_candidates"]` has no
row below, if a row names a header that isn't in Table 1, or if a Table 1 header
appears in neither table.

## Statuses

| Status        | Meaning                                                                                |
| ------------- | -------------------------------------------------------------------------------------- |
| `compatible`  | Same quantity and unit; only the name differs.                                         |
| `conditional` | Same quantity only when the stated condition holds. ROAP doesn't record the condition. |
| `deviation`   | A different quantity, unit or meaning from the nearest Table 1 header.                 |
| `roap-only`   | ROAP bookkeeping with no Table 1 counterpart.                                          |

## Canonical column classification

| ROAP column                 | Status        | Table 1 header                     | Notes                                                                                                                                                                                                                                                                                                                                                                                    |
| --------------------------- | ------------- | ---------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `record_id`                 | `roap-only`   |                                    | ROAP's row key, read from the Sample tag (`sample_tag`). Stage QC uses it to tell CRM, Standard and Sample rows apart.                                                                                                                                                                                                                                                                   |
| `sample_id`                 | `conditional` | `Sample_ID`                        | Table 1 defines `Sample_ID` as Station_ID + Cast_number + Rosette_position (Eq. 1). The text also accepts other unique numbers and recommends one unique `Sample_ID` per data row. ROAP doesn't check uniqueness.                                                                                                                                                                        |
| `cruise_id`                 | `compatible`  | `Cruise_ID`                        |                                                                                                                                                                                                                                                                                                                                                                                          |
| `transect_id`               | `conditional` | `Section_ID`                       | Equivalent only when a ROAP transect is the cruise section or leg.                                                                                                                                                                                                                                                                                                                       |
| `station_id`                | `compatible`  | `Station_ID`                       |                                                                                                                                                                                                                                                                                                                                                                                          |
| `depth_m`                   | `compatible`  | `Depth`                            | Sample depth in metres. Not `Depth_bottom`.                                                                                                                                                                                                                                                                                                                                              |
| `sample_type`               | `roap-only`   |                                    | Sample, CRM or Standard role. The paper gives no guidance on CRM or standard rows.                                                                                                                                                                                                                                                                                                       |
| `collection_mode`           | `roap-only`   |                                    |                                                                                                                                                                                                                                                                                                                                                                                          |
| `replicate_id`              | `roap-only`   |                                    | ROAP keeps replicate rows. The paper reports the median of replicates with QC flag 6.                                                                                                                                                                                                                                                                                                    |
| `sample_date`               | `deviation`   | `Year_UTC`, `Month_UTC`, `Day_UTC` | One date column with no time and no recorded time zone. Table 1 splits the UTC date and adds `Time_UTC`.                                                                                                                                                                                                                                                                                 |
| `latitude_deg`              | `compatible`  | `Latitude`                         | Decimal degrees north.                                                                                                                                                                                                                                                                                                                                                                   |
| `longitude_deg`             | `compatible`  | `Longitude`                        | Decimal degrees east.                                                                                                                                                                                                                                                                                                                                                                    |
| `temperature_measurement_c` | `conditional` | `TEMP_pH`                          | Equivalent when it is the temperature at which pH was measured. ROAP uses the same column for the TA measurement.                                                                                                                                                                                                                                                                        |
| `temperature_insitu_c`      | `conditional` | `CTDTEMP_ITS90`                    | Equivalent only for a CTD in-situ observation on ITS-90. ROAP also uses it as the carbonate output temperature (built-in alias `temperature_output_c`), which may be a chosen or modelled value.                                                                                                                                                                                         |
| `pressure_measurement_dbar` | `roap-only`   |                                    | Pressure at which the sample was measured. Table 1 fixes this at 0 dbar applied pressure for pH and has no column for it.                                                                                                                                                                                                                                                                |
| `pressure_output_dbar`      | `conditional` | `CTDPRES`                          | Equivalent only for CTD pressure at the sample depth. ROAP also uses it as the carbonate output pressure, which may be chosen or modelled.                                                                                                                                                                                                                                               |
| `salinity`                  | `conditional` | `Salinity_PSS78`, `CTDSAL_PSS78`   | Not yet confirmed whether ROAP salinity is bottle salinity (`Salinity_PSS78`) or CTD salinity (`CTDSAL_PSS78`). Open question for the domain experts.                                                                                                                                                                                                                                    |
| `oxygen_umol_l`             | `deviation`   | `Oxygen`                           | μmol/L, not μmol/kg. Converting needs seawater density, which an alias can't do. Table 1 also separates Winkler `Oxygen` from sensor `CTDOXY`.                                                                                                                                                                                                                                           |
| `nitrate_nitrite_umol_l`    | `deviation`   | `Nitrate_and_Nitrite`              | μmol/L, not μmol/kg.                                                                                                                                                                                                                                                                                                                                                                     |
| `phosphate_umol_l`          | `deviation`   | `Phosphate`                        | μmol/L, not μmol/kg.                                                                                                                                                                                                                                                                                                                                                                     |
| `silicate_umol_l`           | `deviation`   | `Silicate`                         | μmol/L, not μmol/kg.                                                                                                                                                                                                                                                                                                                                                                     |
| `nitrate_nitrite_umol_kg`   | `conditional` | `Nitrate_and_Nitrite`              | Its role is `measured_or_converted`. A value converted from μmol/L is calculated, and the paper requires calculated values to be marked as such in the metadata. Not `Nitrate`, which excludes nitrite.                                                                                                                                                                                  |
| `phosphate_umol_kg`         | `conditional` | `Phosphate`                        | As for `nitrate_nitrite_umol_kg`.                                                                                                                                                                                                                                                                                                                                                        |
| `silicate_umol_kg`          | `conditional` | `Silicate`                         | As for `nitrate_nitrite_umol_kg`.                                                                                                                                                                                                                                                                                                                                                        |
| `chlorophyll`               | `deviation`   | `Chl_a`                            | ROAP records no unit or method. `Chl_a` is μg/kg from HPLC.                                                                                                                                                                                                                                                                                                                              |
| `ta_umol_kg`                | `conditional` | `TA`                               | Equivalent when `ta_units` is μmol/kg. After Stage 2 it may hold a CRM-corrected value, depending on source precedence; an existing raw value is kept. Use `ta_best_umolkg` for the correction-preferred TA.                                                                                                                                                                             |
| `ph_observed`               | `conditional` | `pH_T_measured`                    | Equivalent only on the total scale (`ph_scale_observed` = total) **and** by a spectrophotometric method, with the measurement temperature reported as `TEMP_pH` and 0 dbar applied pressure. ROAP doesn't record the method; electrode pH is `pH_T_measured (electrode)`. Other scales use `SWS`, `F` or `NBS` in place of `T`. After Stage 2 it may hold a pH-standard-corrected value. |
| `ph_calculated`             | `deviation`   |                                    | Calculated pH. See [Calculated values](#calculated-values).                                                                                                                                                                                                                                                                                                                              |
| `dic_calculated_umol_kg`    | `deviation`   | `DIC`                              | Calculated DIC, while Table 1 `DIC` is measured. A measured DIC input currently lands here too and is labelled derived. See [Measured DIC](#measured-dic).                                                                                                                                                                                                                               |
| `pco2_calc_uatm`            | `deviation`   | `fCO2_measured`                    | Calculated pCO2. Table 1 reports measured CO2 as fugacity (fCO2), not partial pressure, and has no calculated-CO2 header.                                                                                                                                                                                                                                                                |
| `co2aq_calc_umol_kg`        | `deviation`   |                                    | Calculated. See [Calculated values](#calculated-values).                                                                                                                                                                                                                                                                                                                                 |
| `hco3_calc_umol_kg`         | `deviation`   |                                    | Calculated. See [Calculated values](#calculated-values).                                                                                                                                                                                                                                                                                                                                 |
| `co3_calc_umol_kg`          | `deviation`   | `Carbonate_measured`               | Calculated carbonate ion at in-situ conditions. `Carbonate_measured` is measured at the measurement temperature and 1 atm.                                                                                                                                                                                                                                                               |
| `omega_calcite_calc`        | `deviation`   |                                    | Calculated. See [Calculated values](#calculated-values).                                                                                                                                                                                                                                                                                                                                 |
| `omega_aragonite_calc`      | `deviation`   |                                    | Calculated. See [Calculated values](#calculated-values).                                                                                                                                                                                                                                                                                                                                 |
| `revelle_factor_calc`       | `deviation`   |                                    | Calculated. See [Calculated values](#calculated-values).                                                                                                                                                                                                                                                                                                                                 |
| `comment_ph`                | `roap-only`   |                                    |                                                                                                                                                                                                                                                                                                                                                                                          |
| `ph_scale_observed`         | `roap-only`   |                                    | Table 1 puts the pH scale in the header name (`pH_T_measured`) rather than in a column.                                                                                                                                                                                                                                                                                                  |
| `ph_scale_calculated`       | `roap-only`   |                                    |                                                                                                                                                                                                                                                                                                                                                                                          |
| `ta_units`                  | `roap-only`   |                                    | Table 1 fixes the unit in the header.                                                                                                                                                                                                                                                                                                                                                    |
| `ta_qc_status`              | `deviation`   | `TA_flag`                          | A free-text status, not a Table 2 numeric 0–9 flag.                                                                                                                                                                                                                                                                                                                                      |
| `ph_qc_status`              | `deviation`   | `pH_flag`                          | A free-text status, not a Table 2 numeric 0–9 flag.                                                                                                                                                                                                                                                                                                                                      |
| `phstd_status`              | `roap-only`   |                                    | pH-standard (TRIS) status. The paper gives no guidance on pH standards.                                                                                                                                                                                                                                                                                                                  |

## Table 1 headers ROAP does not carry

ROAP has no column for these Table 1 headers yet. Export work (#16) will decide
which of them ROAP should produce.

| Table 1 header             | Note                                                   |
| -------------------------- | ------------------------------------------------------ |
| `EXPOCODE`                 | Cruise metadata.                                       |
| `Cast_number`              | Sample identity.                                       |
| `Rosette_position`         | Sample identity.                                       |
| `Niskin_ID`                | Sample identity.                                       |
| `Niskin_flag`              | Bottle QC flag.                                        |
| `Time_UTC`                 | Time of bottle closure.                                |
| `Yearday_UTC`              | Derived from the UTC date and time.                    |
| `Depth_bottom`             | Bottom depth at the station.                           |
| `CTDTEMP_flag`             | QC flag.                                               |
| `CTDSAL_flag`              | QC flag.                                               |
| `Salinity_flag`            | QC flag.                                               |
| `CTDOXY`                   | Sensor oxygen.                                         |
| `CTDOXY_flag`              | QC flag.                                               |
| `Oxygen_flag`              | QC flag.                                               |
| `DIC_flag`                 | QC flag.                                               |
| `TEMP_Carbonate`           | Measured carbonate ion is not carried.                 |
| `Carbonate_flag`           | QC flag.                                               |
| `TEMP_fCO2`                | Measured fCO2 is not carried.                          |
| `fCO2_flag`                | QC flag.                                               |
| `Silicate_flag`            | QC flag.                                               |
| `Phosphate_flag`           | QC flag.                                               |
| `Nitrate`                  | Nitrate alone; ROAP carries nitrate plus nitrite only. |
| `Nitrate_flag`             | QC flag.                                               |
| `Nitrite`                  | Nitrite alone.                                         |
| `Nitrite_flag`             | QC flag.                                               |
| `Nitrate_and_Nitrite_flag` | QC flag.                                               |
| `Ammonium`                 | Not carried.                                           |
| `Ammonium_flag`            | QC flag.                                               |
| `Chl_a_flag`               | QC flag.                                               |
| `DOC`                      | Not carried.                                           |
| `DOC_flag`                 | QC flag.                                               |
| `Delta_C13_DIC`            | Isotope; out of ROAP's scope.                          |
| `Delta_C13_DIC_flag`       | QC flag.                                               |
| `Delta_C14_DIC`            | Isotope; out of ROAP's scope.                          |
| `Delta_C14_DIC_error`      | Isotope; out of ROAP's scope.                          |
| `Delta_C14_DIC_flag`       | QC flag.                                               |
| `CFC11`                    | Transient tracer; out of ROAP's scope.                 |
| `CFC11_flag`               | QC flag.                                               |
| `CFC12`                    | Transient tracer; out of ROAP's scope.                 |
| `CFC12_flag`               | QC flag.                                               |
| `CFC113`                   | Transient tracer; out of ROAP's scope.                 |
| `CFC113_flag`              | QC flag.                                               |
| `SF6`                      | Transient tracer; out of ROAP's scope.                 |
| `SF6_flag`                 | QC flag.                                               |
| `N2O`                      | Not carried.                                           |
| `N2O_flag`                 | QC flag.                                               |

## Known gaps

### Calculated values

Table 1 has no headers for calculated carbonate values. The paper's "Tools to
Calculate Certain Properties" section says: "It is recommended that for data
sharing and data publication purposes, calculated values not be included in the
files, or if they are it must be clearly indicated in the metadata that the
quantities listed are calculated values and not measured ones."

ROAP marks its calculated columns with a `_calc` / `_calculated` name, a
`*_role` of `derived`, and the provenance columns `carbonate_solver` and
`carbon_input_pair_used`. Those two provenance columns are filled only when
ROAP's own solver computes the row. Calculated values imported from a workbook
keep the default of null (`schema.py`, `provenance_defaults`), so an imported
value is marked calculated but its method isn't recorded. Export work (#16)
should close that gap.

### Measured DIC

`dic_measured_umol_kg` is a built-in alias of `dic_calculated_umol_kg`, as are
the bare `DIC` and `dic` headers. A measured DIC therefore ends up in the
calculated column, labelled `derived`. On rows the carbonate solver can
recompute, the solver's value then replaces it; only the preserved input column
still has the measured value. #114 tracks the fix.

### Aliases on a resumed run

After Stage 1A, `ta_umol_kg`, `ph_observed` and `dic_calculated_umol_kg` may
hold corrected values, so they aren't compared with an archive alias. On a
resumed run (`--start-from 06` or later), an archive alias that disagrees only
with one of those canonical columns, with no preserved raw column to compare
against, isn't detected. `configs/schema_aliases.yaml` documents the same
limitation.
