---
type: Fact
title: Requested Dataset (April 2026)
description:
  "38 samples, expected 22 PASS/16 REVIEW/0 FAIL, manual regression gate before
  every release, unpublished (not in CI), shared folder access"
tags: [requested-dataset, manual-regression, april-2026, real-data]
generated: { by: agent/cli, at: "2026-10-02T05:41:08Z" }
status: stable
---

# Requested Dataset

## April 2026 Cruise (P4506)

**Location:** Shared folder (not in repo — unpublished data) **Samples:** 38
**Expected Verdicts:** 22 PASS, 16 REVIEW, 0 FAIL

## Manual Regression Gate

Before every release:

1. Run pipeline on April 2026 dataset from shared folder
2. Verify: 22 PASS, 16 REVIEW, 0 FAIL
3. Document in `docs/manual-regression.md` with steps and expected outputs
4. **Not in CI** (unpublished data) — but required before every release

## Purpose

This is the **only** integration test that matters for real-world validation.
The synthetic example data tests code paths, but the April 2026 dataset
validates the full pipeline against real carbonate chemistry data with known
expected outcomes.

## Access Protocol

Documented in `docs/manual-regression.md` since #139 and #140 (2026-12-08). The
workbook stays outside the repository; `pixi run manual-regression <workbook>`
runs the pipeline with `configs/` and compares the Stage 4 verdicts with the
expected counts. Only the summary JSON it writes may be made public.

## Last run

On 2026-12-08 the check was run on `main` at `679688f`: 22 PASS, 16 REVIEW, 0
FAIL, result MATCH (reported in
[#20](https://github.com/uw-ssec/roap/issues/20#issuecomment-7528850311)).

The expected counts hold for a run with `configs/`; see
[run configuration](../project/run-configuration.md). The `release` skill stops
a release until the check gives `MATCH`, and the summary JSON goes into the
notes of the GitHub release ([#153](https://github.com/uw-ssec/roap/issues/153),
#157).
