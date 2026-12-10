---
type: Fact
title: "Data Standards: Frontiers 2021"
description:
  "Clarified column names, unified 0-9 QC flags, -999 missing sentinel,
  provenance metadata, schema versioning"
tags: [data-standard, frontiers2021, qc-flags, provenance, goa-on]
generated: { by: agent/cli, at: "2026-10-02T00:45:31Z" }
status: stable
---

# Project Context: Data Standards

## Frontiers 2021 Best Practice Data Standard

Paper: https://www.frontiersin.org/articles/10.3389/fmars.2021.705638

## Three Key Adoptions for ROAP

### 1. Column Headers - Clarified Names

Replace WOCE Exchange abbreviations with human-readable names (WOCE → Table 1
header → nearest ROAP column). Table 1 oxygen and nutrients are μmol/kg.

- SILCAT → Silicate → silicate_umol_kg (silicate_umol_l is per litre: a
  deviation)
- PHSPHT → Phosphate → phosphate_umol_kg (phosphate_umol_l is per litre: a
  deviation)
- NO2 + NO3 → Nitrate_and_Nitrite → nitrate_nitrite_umol_kg
  (nitrate_nitrite_umol_l is per litre: a deviation)
- NH4 → Ammonium → not carried
- OXYGEN → Oxygen → none; oxygen_umol_l is per litre, a deviation
- CHLORA → Chl_a (μg/kg, HPLC) → chlorophyll, which records no unit: a deviation
- ALKALI → TA → ta_umol_kg
- TCARBN → DIC (measured) → none yet. dic_calculated_umol_kg holds calculated
  DIC, and measured DIC currently lands in it too (#114).
- PH_TOT → pH_T_measured → ph_observed, only when ph_scale_observed is total,
  the method is spectrophotometric, and the value is reported at the measurement
  temperature (TEMP_pH) and 0 dbar applied pressure. Electrode pH is
  `pH_T_measured (electrode)`.

The full column-by-column comparison, including conditional matches, is in
[docs/schema-deviations.md](https://github.com/uw-ssec/roap/blob/main/docs/schema-deviations.md).

ROAP Implementation: schema.py canonical_candidates maps aliases → canonical.
Config-driven override via schema_aliases.yaml.

### 2. QC Flags - Unified 0-9 Scale

| Flag | Meaning                       |
| ---- | ----------------------------- |
| 0    | Interpolated data\*           |
| 1    | Not evaluated/quality unknown |
| 2    | Acceptable                    |
| 3    | Questionable                  |
| 4    | Known bad                     |
| 6    | Median of replicates          |
| 9    | Missing value                 |

\* "GLODAP also uses flag 0 to indicate calculated data." Flag 0 is mainly for
data products and should not be used in submitted data unless interpolated or
calculated values are included. Flags 5, 7 and 8 are not defined. Use only one
numeric flag per QC field: the median of replicates gets 6, not both 2 and 6.
Source: Table 2 of the paper
(https://www.frontiersin.org/journals/marine-science/articles/10.3389/fmars.2021.705638/full#T2).

ROAP: Stage 4's `data/analysis_ready_export.csv` gives each measured and
calculated parameter a \*\_qc_flag: 9 missing, 4 or 3 when a check that leads to
FAIL or REVIEW fired on it, else 2 (range-checked), 1 (not checked) or 0
(calculated). Flag 6 is not produced yet.

### 3. Missing Values - Universal Sentinel

- Numeric: -999
- Text: -999 (or empty string)
- Never: NaN, NA, N/A, null, None, empty string (numeric)

ROAP: Only `data/analysis_ready_export.csv` writes -999, for both numbers and
text; every Stage output, `analysis_ready.csv` included, keeps blanks.

## What the Standard Does Not Cover

Checked against the full text on 2026-11-30. The paper gives no guidance on:

- certified reference materials (CRMs): whether CRM runs belong in the data
  file, or how to report CRM batch, correction or accuracy;
- TRIS or other pH standards, or laboratory blanks;
- how to compute measurement precision (it only notes that CO2SYS and seacarb
  now propagate uncertainty).

For measurements from the same Niskin bottle, the paper recommends reporting the
median: "For replicate measurements from the same Niskin bottle, it is
recommended to report the median value rather than the mean value", with QC flag
6 for that median. It also recommends a unique `Sample_ID` for each data row.
The paper does not say whether CRM or Standard rows may be grouped with samples.

ROAP keeps CRM and Standard rows out of sample grouping and statistics. That is
its own provisional decision, ADR-0012 in [ADRs](../decisions/adrs.md), not a
rule from this paper. Control-material repeatability can still inform
measurement precision: SOP 22 of the
[Guide to Best Practices for Ocean CO2 Measurements](https://www.ioccp.org/images/D4standards/Dickson-2007/Guide_all_in_one.pdf#page=157)
(Dickson, Sabine & Christian 2007) uses repeat measurements of control samples
to monitor stability and standard deviation, and duplicate-sample ranges for
short-term repeatability. That is why a separate CRM repeatability table (#105)
remains useful. Keeping those CRM statistics separate from sample statistics is
the ADR choice. Maurice / Prof. Mahu have not yet confirmed it (see
[Open Questions](../project/open-questions.md) §9).

## Provenance Metadata (Beyond Frontiers)

Required on every sample row with derived carbonate values:

- carbonate_solver (e.g., PyCO2SYS_v2.1)
- carbon_input_pair_used (e.g., TA_pH)
- carbonate_constants (e.g.,
  Lueker2000;KSO4_Dickson;KF_PerezFraga1987;B_Lee2010)
- carbonate_ph_scale (e.g., total)
- carbonate_output_temperature (e.g., in_situ)
- code_version, run_timestamp, input_checksum

Missing → Stage 4 FAIL.

## Schema Versioning

- Outputs carry schema_version (e.g., 2024.1)
- Configs carry compatible_pipeline_version (e.g., >=0.2.0)
- Pipeline refuses to run if config pin incompatible

## GOA-ON Compatibility

Adopting Frontiers 2021 buys GOA-ON data-portal compatibility (P3.3 export
target).

# Related Concepts

- [Reference Links](../references/links.md): Data standards reference external
  links
