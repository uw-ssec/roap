"""Carbonate provenance on Sample rows with derived carbonate values (#16, P2.3).

knowledge/domain/data-standards.md ("Provenance Metadata") requires five
columns on every Sample row that carries derived carbonate values, and says
"Missing -> Stage 4 FAIL". These tests run Stage 4 in process on the golden
Stage 3 output for the example data and check both halves: the columns are
filled on the real output, and a missing value (NaN, empty or whitespace) fails
the row.

"Checked" are the two columns Stage 4 checked first; the other three
("unchecked" in the test names) follow the same rule since #16.
"""

from __future__ import annotations

import importlib.util
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from roap import stage4
from roap.stage_config import load_stage_config

REPO_ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("golden_baseline", REPO_ROOT / "tools" / "golden_baseline.py")
gb = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gb)

STAGE3_OUTPUT = gb.GOLDEN_DIR / "oa_stage3_outputs" / "data" / "enhanced.csv"

CHECKED_PROVENANCE = ["carbonate_solver", "carbon_input_pair_used"]
UNCHECKED_PROVENANCE = ["carbonate_constants", "carbonate_ph_scale", "carbonate_output_temperature"]
PROVENANCE = CHECKED_PROVENANCE + UNCHECKED_PROVENANCE

# Calculated carbonate outputs: Stage 4's own list plus what carbonate_calc writes.
DERIVED = [
    "ph_co2sys",
    "pco2_best_uatm",
    "pco2_calc_uatm",
    "dic_best_umol_kg",
    "dic_calculated_umol_kg",
    "co2aq_calc_umol_kg",
    "hco3_calc_umol_kg",
    "co3_calc_umol_kg",
    "omega_aragonite_calc",
    "omega_calcite_calc",
    "revelle_factor_calc",
]

MISSING_VALUES = [np.nan, "", "   "]
MISSING_IDS = ["nan", "empty", "whitespace"]


def _stage3() -> pd.DataFrame:
    return pd.read_csv(STAGE3_OUTPUT)


def _stage4(df: pd.DataFrame, carbonate_calc: bool = False) -> pd.DataFrame:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        result = stage4.run(df, load_stage_config("stage4"), source="in.csv", carbonate_calc=carbonate_calc)
    return result.data["data/analysis_ready.csv"]


def _derived_sample_rows(out: pd.DataFrame) -> pd.DataFrame:
    derived = [c for c in DERIVED if c in out.columns]
    has_derived = out[derived].apply(pd.to_numeric, errors="coerce").notna().any(axis=1)
    rows = out[(out["row_role"] == "SAMPLE") & has_derived]
    assert not rows.empty, "example data should have Sample rows with derived carbonate values"
    return rows


def _empty_cells(rows: pd.DataFrame, col: str) -> list:
    if col not in rows.columns:
        return list(rows.index)
    text = rows[col].astype("string").str.strip()
    return list(rows.index[text.isna() | text.eq("")])


@pytest.fixture(scope="module")
def default_output() -> pd.DataFrame:
    """Stage 4 on the example data with the default config (no internal calculation)."""
    return _stage4(_stage3())


@pytest.fixture(scope="module")
def calculated_output() -> pd.DataFrame:
    """Stage 4 on the example data with the internal PyCO2SYS calculation on."""
    return _stage4(_stage3(), carbonate_calc=True)


@pytest.fixture(scope="module")
def target_row(default_output: pd.DataFrame):
    """A Sample row with derived values that passes Stage 4 as given."""
    rows = _derived_sample_rows(default_output)
    passing = rows.index[rows["analysis_audit_status"] == "PASS"]
    assert len(passing), "example data should have a passing Sample row"
    return passing[0]


# =============================================================================
# The example-data output carries provenance
# =============================================================================


@pytest.mark.parametrize("col", CHECKED_PROVENANCE)
def test_example_output_has_checked_provenance(default_output: pd.DataFrame, col: str) -> None:
    rows = _derived_sample_rows(default_output)
    assert _empty_cells(rows, col) == []


@pytest.mark.parametrize("col", UNCHECKED_PROVENANCE)
def test_example_output_has_unchecked_provenance(default_output: pd.DataFrame, col: str) -> None:
    rows = _derived_sample_rows(default_output)
    assert _empty_cells(rows, col) == []


@pytest.mark.parametrize("col", PROVENANCE)
def test_calculated_output_has_every_provenance_column(calculated_output: pd.DataFrame, col: str) -> None:
    rows = _derived_sample_rows(calculated_output)
    assert _empty_cells(rows, col) == []


# =============================================================================
# Missing provenance fails the row in Stage 4
# =============================================================================


def _blank(col: str, row, value) -> pd.DataFrame:
    df = _stage3()
    if col not in df.columns:
        df[col] = "present"
    df[col] = df[col].astype(object)
    df.loc[row, col] = value
    return df


@pytest.mark.parametrize("value", MISSING_VALUES, ids=MISSING_IDS)
@pytest.mark.parametrize(
    ("col", "reason"),
    [("carbonate_solver", "unknown_solver"), ("carbon_input_pair_used", "unknown_input_pair")],
)
def test_missing_checked_provenance_fails_the_row(
    default_output: pd.DataFrame, target_row, col: str, reason: str, value
) -> None:
    out = _stage4(_blank(col, target_row, value))

    assert out.loc[target_row, "analysis_audit_status"] == "FAIL"
    assert reason in str(out.loc[target_row, "analysis_audit_reason_fail"]).split(";")
    # Only that row changes: the run carries on.
    others = out.index != target_row
    pd.testing.assert_series_equal(
        out.loc[others, "analysis_audit_status"], default_output.loc[others, "analysis_audit_status"]
    )


@pytest.mark.parametrize("col", CHECKED_PROVENANCE)
def test_absent_checked_provenance_column_fails_every_derived_row(col: str) -> None:
    out = _stage4(_stage3().drop(columns=[col]))
    rows = _derived_sample_rows(out)
    assert (rows["analysis_audit_status"] == "FAIL").all()


@pytest.mark.parametrize("value", MISSING_VALUES, ids=MISSING_IDS)
@pytest.mark.parametrize("col", UNCHECKED_PROVENANCE)
def test_missing_unchecked_provenance_fails_the_row(target_row, col: str, value) -> None:
    out = _stage4(_blank(col, target_row, value))
    assert out.loc[target_row, "analysis_audit_status"] == "FAIL"


# =============================================================================
# The three later columns follow the solver and input pair rule exactly
# =============================================================================

NEW_RULE = [
    ("carbonate_constants", "flag_carbonate_constants_unknown", "unknown_carbonate_constants"),
    ("carbonate_ph_scale", "flag_carbonate_ph_scale_unknown", "unknown_carbonate_ph_scale"),
    (
        "carbonate_output_temperature",
        "flag_carbonate_output_temperature_unknown",
        "unknown_carbonate_output_temperature",
    ),
]


@pytest.mark.parametrize(("col", "flag", "reason"), NEW_RULE)
def test_missing_provenance_sets_audit_flag_named_after_the_column(target_row, col: str, flag: str, reason: str) -> None:
    out = _stage4(_blank(col, target_row, ""))
    audit_flag = f"flag_audit_unknown_{col}"
    assert bool(out.loc[target_row, audit_flag])
    assert not out.loc[out.index != target_row, audit_flag].fillna(False).astype(bool).any()


def test_report_counts_every_provenance_flag(target_row) -> None:
    df = _stage3()
    for col in PROVENANCE:
        df[col] = df[col].astype(object) if col in df.columns else "present"
        df.loc[target_row, col] = ""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        report = stage4.run(df, load_stage_config("stage4"), source="in.csv").reports["reports/report.md"]
    for flag in [
        "flag_solver_unknown",
        "flag_carbon_input_pair_unknown",
        *(flag for _, flag, _ in NEW_RULE),
    ]:
        assert f"| {flag} | 1 |" in report


@pytest.mark.parametrize("value", MISSING_VALUES, ids=MISSING_IDS)
@pytest.mark.parametrize(("col", "flag", "reason"), NEW_RULE)
def test_missing_provenance_sets_flag_and_reason_on_that_row_only(
    default_output: pd.DataFrame, target_row, col: str, flag: str, reason: str, value
) -> None:
    out = _stage4(_blank(col, target_row, value))

    assert bool(out.loc[target_row, flag])
    assert reason in str(out.loc[target_row, "analysis_audit_reason_fail"]).split(";")
    others = out.index != target_row
    assert not out.loc[others, flag].fillna(False).astype(bool).any()
    pd.testing.assert_series_equal(
        out.loc[others, "analysis_audit_status"], default_output.loc[others, "analysis_audit_status"]
    )


@pytest.mark.parametrize(("col", "flag", "reason"), NEW_RULE)
def test_absent_provenance_column_fails_every_derived_row(col: str, flag: str, reason: str) -> None:
    out = _stage4(_stage3().drop(columns=[col]))
    rows = _derived_sample_rows(out)
    assert (rows["analysis_audit_status"] == "FAIL").all()
    assert rows["analysis_audit_reason_fail"].str.split(";").map(lambda codes: reason in codes).all()
    # Rows without derived values are not failed for it.
    underived = out.index.difference(rows.index)
    assert not out.loc[underived, flag].fillna(False).astype(bool).any()


def test_example_provenance_passes_every_new_check(default_output: pd.DataFrame) -> None:
    for _, flag, _ in NEW_RULE:
        assert not default_output[flag].fillna(False).astype(bool).any()


@pytest.mark.parametrize(("col", "flag", "reason"), NEW_RULE)
def test_recomputed_row_is_not_failed_for_provenance_the_calculation_stamps(
    target_row, col: str, flag: str, reason: str
) -> None:
    out = _stage4(_blank(col, target_row, ""), carbonate_calc=True)

    assert str(out.loc[target_row, "carbonate_calc_internal"]).upper() == "TRUE"
    assert str(out.loc[target_row, col]).strip()
    assert not bool(out.loc[target_row, flag])
    assert reason not in str(out.loc[target_row, "analysis_audit_reason_codes"]).split(";")
