---
type: Fact
title: Open Questions for Engineering
description:
  "10 engineering questions: queryable layer scope (resolved: NetCDF, ADR-0001),
  PyCO2SYS version, real dataset access, GPG signing, PyPI publishing,
  cross-platform vs export, wider codebase, data volume, ADR-0012 domain
  confirmation, laboratory blanks"
tags:
  [open-questions, adr, pyco2sys, dataset, gpg, pypi, sequencing, performance]
generated: { by: agent/cli, at: "2026-10-02T00:44:29Z" }
status: stable
---

# Open Questions for Engineering

## 1. Queryable Layer Scope (ADR-0001) - RESOLVED

**Question**: DuckDB (Option A) vs File-based manifest (Option B)?

- Option A: `oa-pipeline ingest RUN_DIR` → DB; SQL query interface
- Option B: `archive/<cruise>/analysis_ready.csv` + `manifest.csv`;
  pandas/duckdb on files **Decider**: Lead + Prof. Adjei **Criteria**: Team
  capacity, Nadia's timeline, Fatou's reuse needs, maintenance burden
  **Blocks**: P3 export design (GOA-ON structure differs fundamentally)

**Decision**: Neither. Option C, NetCDF export (GOA-ON template, CF
conventions), was accepted on 2026-10-09, and neither DuckDB nor a plain
CSV/manifest will be supported. Amended 2026-12-08 (Don Setiawan): no GOA-ON
NetCDF template for discrete data exists, so `roap export` writes the SDG 14.3.1
Data Portal's Excel data sheet, where GOA-ON asks for discrete data to go; the
NetCDF export stays open as #147, and the lab's confirmation is open in #20. See
ADR-0001 in [ADRs](../decisions/adrs.md) and
[Engineering Decisions §1](../decisions/engineering-decisions.md). P3 export
design is unblocked.

## 2. PyCO2SYS Version

**Question**: v1 stable vs v2 beta?

- v1: Stable, known behavior
- v2: Faster, improved usability, but beta **Need**: Confirm default constants
  (opt_k_carbonic=10, opt_pH_scale=1) with Prof. Mahu's group

## 3. Real Dataset Access - RESOLVED

**Question**: April 2026 dataset location and access protocol for manual
regression?

- 38 samples → expected 22 PASS, 16 REVIEW, 0 FAIL
- Unpublished - not in CI
- Required before every release **Need**: Document exact process in
  docs/manual-regression.md

**Resolved 2026-12-08**: `docs/manual-regression.md` and
`pixi run manual-regression` (#139, #140). The check matched on `main` at
`679688f`. See [Requested Dataset](../prototype/requested-dataset.md).

## 4. GPG Signing

**Question**: Sign release tags with GPG?

- Requires key setup
- Adds trust to releases

## 5. PyPI Publishing

**Question**: Automated via GitHub Actions or manual?

- Need org/account ready
- Part of release checklist (RELEASE.md)

## 6. Cross-Platform vs Export Sequencing

**Question**: Two capabilities software lacks entirely (US-19, US-20). Which
first? **Decision**: Cross-platform CI first (P0), then GOA-ON export (P3 after
P4) - per ADR-0002

## 7. Wider Codebase Context

**Question**: This pipeline is 1 of 4 related codebases (CTD/nitrate, CTD-bottle
matching, predictive modelling, orchestration). Does wider setting affect
sequencing? **Status**: Stories kept to OA pipeline alone for now.

## 8. Data Volume / Performance

**Question**: Typical cruise <100 bottles. Full archive small. Is
performance/scale engineering needed? **Status**: Likely not for v1.0.0.

## 9. Domain Confirmation of ADR-0012 (Samples-only statistics)

**Question**: Do Maurice / Prof. Mahu agree with provisional ADR-0012?

- CRM and Standard rows are kept out of duplicate, replicate, precision and
  QC-summary statistics, and out of the Stage 3 robust (MAD) outlier population.
- Stage 4 stops when a requested carbonate calculation fails.
- Should CRM repeatability (SD per batch/session) be reported separately (#105)?

**Status**: Don accepted it provisionally on 2026-11-30 so P1.5 could close (PR
#98). If they disagree, amend ADR-0012 in [ADRs](../decisions/adrs.md).

## 10. Laboratory Blanks

**Question**: Do laboratory blanks appear in real cruise workbooks, and with
what Tag prefix? **Status**: Deferred on 2026-11-30 (#45 closed, no Blank Row
role). Until it is answered, a blank with an unrecognised prefix is silently
treated as a Sample and enters Sample statistics. See
[Do laboratory blanks need a Row role?](../domain/blank-row-role-question.md).

## 11. Lab Confirmation of the SDG 14.3.1 Export

**Question**: Does the lab agree with how `roap export` builds the SDG 14.3.1
data sheet and metadata values?

- Six questions to the lab are open in
  [#20](https://github.com/uw-ssec/roap/issues/20), among them whether a REVIEW
  or FAIL row should be marked or left out of a submission.
- No file has been uploaded to the portal. One draft upload by the lab is the
  remaining requirement of #20.
- A suggested answer to each question, with the published guidance behind it,
  was posted on 2026-12-10
  ([comment](https://github.com/uw-ssec/roap/issues/20#issuecomment-7597612162)).
  Questions 4 (calculated values) and 5 (missing values) need no decision unless
  the lab disagrees. See
  [submission guidance](../domain/sdg1431-submission-guidance.md).
- The same comment asks the lab two more things: where the measurement
  uncertainty for the metadata sheet comes from (the portal requires it), and
  which method the pH values come from (glass-electrode pH is not shown in the
  indicator products).

**Status**: Open since 2026-12-08. The choices made so far are in
[export design](../decisions/sdg1431-export-design.md).

## 12. CRM Tag That Names Another Batch

**Question**: Should a run stop when a CRM Tag names another batch than the
configured `CRM_BATCH` (for example `RM220_1` with batch 213)?

**Status**: Open ([#146](https://github.com/uw-ssec/roap/issues/146)). Today the
run completes and applies the configured batch; `roap validate` warns. See
[validation rules](../decisions/preflight-validation-rules.md).

## 13. Should the Quickstart Run With configs/?

**Question**: The README quickstart runs without `--config-dir`, so it uses the
built-in defaults and not the files in `configs/`. Should it pass
`--config-dir configs`?

**Resolved 2026-12-09**: No. The quickstart command stays as it is. The README
now says that it runs with the built-in defaults, and shows a second command
with `--config-dir configs` below it
([#151](https://github.com/uw-ssec/roap/issues/151), #155). Whether a run should
read `configs/` when the option is absent was not part of #151 and is not
decided. See [run configuration](run-configuration.md).
