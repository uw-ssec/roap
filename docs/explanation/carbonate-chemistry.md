# Carbonate chemistry

Two measured parameters, together with salinity, temperature and pressure,
determine the rest of the seawater carbonate system: dissolved inorganic carbon
(DIC), pCO2, the carbonate species, the saturation states of aragonite and
calcite, and the Revelle factor. ROAP can calculate these from the total
alkalinity (TA) and pH of each row with PyCO2SYS, in Stage 4, the last
[Stage](../../GLOSSARY.md#pipeline) of the pipeline. This page explains when it
does, with which constants and options, and what it records about the
calculation.

## When the calculation runs

The calculation is **off by default**. Stage 4's built-in config has no
`carbonate_calc` block, and Stage 4 runs the calculation only when its config
sets `carbonate_calc.enabled: true`, or when a caller passes
`carbonate_calc=True` to `roap.stage4.run`. The checked-in
`configs/08_stage4.yaml` sets it, so a run with `--config-dir configs` computes
the carbonate system and a run without a config folder does not. Alka writes the
same setting into `configs/08_stage4.yaml` when you tick its option to compute
carbonate chemistry.

When the calculation is off, Stage 4 audits whatever calculated values the
workbook brings, such as `omega_aragonite_calc` or `pco2_calc_uatm`, and ROAP
calculates nothing.

When it is on:

- It needs the TA that Stage QC corrected against the
  [CRMs](../../GLOSSARY.md#rows). Unless the input has that
  `ta_corrected_umolkg` column, it computes nothing, notes why in the Stage 4
  manifest, and leaves the chemistry already in the data untouched
  (`require_corrected_ta`, true by default).
- It computes every row that has TA, pH, salinity, the measurement temperature
  and the in-situ temperature, and skips the others. It does not look at the
  [Row role](../../GLOSSARY.md#rows).
- It runs before Stage 4's [Range policy](../../GLOSSARY.md#pipeline) checks and
  DIC audit, so those check the values just calculated.
- If it fails, for example because a required column is missing, Stage 4 stops
  with an error instead of writing an `analysis_ready.csv` without the chemistry
  that was asked for (ADR-0012).

## Inputs and conditions

pH is measured in the laboratory, at the measurement temperature and close to
atmospheric pressure, but the saturation states that matter are those the
organisms meet, at in-situ temperature and pressure. ROAP therefore gives
PyCO2SYS two sets of conditions:

| Quantity    | Input conditions                                      | Output conditions                                                         |
| ----------- | ----------------------------------------------------- | ------------------------------------------------------------------------- |
| Temperature | measurement temperature (`temperature_measurement_c`) | in-situ temperature (`temperature_insitu_c`)                              |
| Pressure    | 0 dbar                                                | in-situ pressure (`pressure_insitu_dbar` or `pressure_dbar`), else 0 dbar |

The first parameter is the CRM-corrected TA, the second the best pH (`ph_best`),
and salinity comes from `salinity`. Silicate and phosphate enter the alkalinity
budget when the input has a column the calculation looks for (`sio3_umol_kg`,
`sio3` or `sio3_uM/L`, and `po4_umol_kg`, `po4` or `po4_uM/L`); their values are
divided by an approximate seawater density, as for a value per litre. Without
such columns both are 0, as when they are left blank in CO2SYS for Excel.

The calculation writes DIC, pCO2 (`pco2_calc_uatm`), the species
(`co2aq_calc_umol_kg`, `hco3_calc_umol_kg`, `co3_calc_umol_kg`), the saturation
states (`omega_aragonite_calc`, `omega_calcite_calc`) and the Revelle factor
(`revelle_factor_calc`) at the output conditions, and the calculated pH at
in-situ temperature to `ph_co2sys`. It also replaces `dic_best_umol_kg` and
`pco2_best_uatm` with the calculated values, so that the DIC audit compares the
new species with the new DIC rather than with an older value.

### Known limitations

- Stage 1A maps an in-situ pressure column to `pressure_output_dbar`, and
  nutrients to columns such as `silicate_umol_l`, which are not among the names
  the calculation looks for. Unless the input also carries one of the names
  above, a run through the pipeline calculates at 0 dbar and with nutrients
  at 0. On the example workbook the Stage 4 manifest notes both.
- The guard that warns when too many CRMs of a batch exceed the TA rejection
  level (`rm_reject_fraction_warn`) needs a `ta_exceeds_sop_reject` column in
  Stage 4's input. Stage QC writes that column to its CRM QC table, not to the
  data that reaches Stage 4, so on a pipeline run the guard has nothing to
  check.

## The PyCO2SYS options

Every option is passed explicitly, never left to PyCO2SYS's defaults, so that a
change of default in a new PyCO2SYS version cannot change the results without
anyone noticing. The values are in
`roap.carbonate_calc.CARBONATE_CALC_DEFAULTS`; the meanings below were checked
against the option dispatch of the installed PyCO2SYS (1.8.3.4 when this page
was written). Pixi installs a PyCO2SYS 1.x (`>=1.8,<2.0`).

| Option             | Value | Meaning                                                                 |
| ------------------ | ----- | ----------------------------------------------------------------------- |
| `par1_type`        | 1     | the first parameter is total alkalinity                                 |
| `par2_type`        | 3     | the second parameter is pH                                              |
| `opt_k_carbonic`   | 10    | carbonic acid constants K1 and K2 of Lueker, Dickson and Keeling (2000) |
| `opt_k_bisulfate`  | 1     | bisulfate constant (KSO4) of Dickson (1990)                             |
| `opt_total_borate` | 2     | total borate from salinity after Lee et al. (2010)                      |
| `opt_k_fluoride`   | 2     | hydrogen fluoride constant (KF) of Perez and Fraga (1987)               |
| `opt_pH_scale`     | 1     | pH on the Total scale                                                   |

These settings were chosen to reproduce the CO2SYS for Excel configuration the
calculation replaces. `tests/test_carbonate_calc.py` checks that, run on
uncorrected TA, they reproduce a reference CO2SYS for Excel result for one row
(aragonite saturation within 0.005, DIC within 1 μmol/kg), and that the settings
stay pinned. The options can be overridden in the `carbonate_calc` block of the
Stage 4 config, but the module's comment asks for the calculation to be
validated again against CO2SYS for Excel before any of them changes.

## Provenance columns

Two laboratories with the same TA and pH can report different saturation states
if they chose different constants, a different pH scale or different output
conditions. So every row the calculation computes records how:

| Column                         | Value written by the calculation                          |
| ------------------------------ | --------------------------------------------------------- |
| `carbonate_solver`             | `PyCO2SYS_` and the installed version                     |
| `carbon_input_pair_used`       | `TA_pH`                                                   |
| `carbonate_constants`          | `Lueker2000;KSO4_Dickson1990;B_Lee2010;KF_PerezFraga1987` |
| `carbonate_ph_scale`           | `total`                                                   |
| `carbonate_output_temperature` | `in_situ`                                                 |

The constants and pH scale are named from the options actually passed. An option
value without a checked name is written as `option=value` (for example
`opt_k_carbonic=14`), so the record never claims a setting that was not used.
The calculation also sets `carbonate_calc_internal` to true and records the TA
column it used in `carbonate_calc_ta_source`.

Stage 4 requires these five columns on every row that has calculated carbonate
values, whoever calculated them. A row with a calculated value and an empty or
absent provenance column is `FAIL`, with the reason code `unknown_solver`,
`unknown_input_pair`, `unknown_carbonate_constants`,
`unknown_carbonate_ph_scale` or `unknown_carbonate_output_temperature`. A
workbook whose chemistry was calculated elsewhere must therefore carry the five
columns itself. `tools/stamp_carbonate_provenance.py` adds them to a copy of a
workbook, but its values are fixed and describe one particular external CO2SYS
for Excel calculation, so they are only true for chemistry calculated that way.

The QC-flag export carries the five columns beside the flags (see
[Data standard and QC flags](data-standard-and-qc-flags.md)), and gives the
calculated parameters flag 0 unless a check fired on them.
