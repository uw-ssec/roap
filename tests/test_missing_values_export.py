"""The -999 sentinel in the Stage 4 QC-flag export, and nowhere else (#16)."""

from __future__ import annotations

import io
from pathlib import Path

import pandas as pd
import pytest

from roap import qc_flag_export as qfe
from roap import stage4
from roap.stage_config import load_stage_config
from roap.stage_result import write_stage_result_to_memory

REPO_ROOT = Path(__file__).resolve().parent.parent
STAGE3_GOLDEN = REPO_ROOT / "tests" / "golden" / "example_data" / "oa_stage3_outputs" / "data" / "enhanced.csv"
EXPORT = "data/analysis_ready_export.csv"
DIC_GROUP = ["dic_best_umol_kg", "co2aq_calc_umol_kg", "hco3_calc_umol_kg", "co3_calc_umol_kg"]
UNCHECKED = ["oxygen_umol_l", "nitrate_nitrite_umol_l", "phosphate_umol_l", "silicate_umol_l", "chlorophyll"]


def _text(payload: bytes) -> pd.DataFrame:
    """A CSV as text cells: no type inference and no NA parsing."""
    return pd.read_csv(io.BytesIO(payload), dtype=str, keep_default_na=False, na_filter=False)


@pytest.fixture(scope="module")
def run_files() -> dict[str, bytes]:
    result = stage4.run(pd.read_csv(STAGE3_GOLDEN), load_stage_config("stage4"), source="in.csv")
    return write_stage_result_to_memory(result, parquet=False)


@pytest.fixture(scope="module")
def export_text(run_files) -> pd.DataFrame:
    return _text(run_files[EXPORT])


@pytest.fixture(scope="module")
def export_values(run_files) -> pd.DataFrame:
    return pd.read_csv(io.BytesIO(run_files[EXPORT]))


def _row(export: pd.DataFrame, record_id: str) -> pd.Series:
    rows = export.loc[export["record_id"] == record_id]
    assert len(rows) == 1, record_id
    return rows.iloc[0]


# --- the pure function -------------------------------------------------------


def test_text_and_date_missing_are_the_text_minus_999() -> None:
    df = pd.DataFrame(
        {
            "row_role": ["SAMPLE", "SAMPLE"],
            "sample_id": ["S1", "  "],
            "sample_date": pd.to_datetime(["2024-05-01T03:04:05Z", None], utc=True),
            "ta_best_source": ["ta_corrected_umolkg", pd.NA],
        }
    )
    out = qfe.build_qc_flag_export(df, pd.DataFrame(), pd.DataFrame())
    assert out["sample_id"].tolist() == ["S1", "-999"]
    assert out["sample_date"].tolist() == ["2024-05-01T03:04:05Z", "-999"]
    assert out["ta_best_source"].tolist() == ["ta_corrected_umolkg", "-999"]
    assert out["carbonate_constants"].tolist() == ["-999", "-999"]


def test_only_sample_rows_are_exported() -> None:
    df = pd.DataFrame({"row_role": ["SAMPLE", "CRM", "STANDARD", "SAMPLE"], "sample_id": ["a", "b", "c", "d"]})
    out = qfe.build_qc_flag_export(df, pd.DataFrame(), pd.DataFrame())
    assert out["sample_id"].tolist() == ["a", "d"]


def test_the_input_frame_is_not_changed() -> None:
    df = pd.DataFrame({"row_role": ["SAMPLE"], "salinity": [None], "flag_dic_inconsistent": [True]})
    before = df.copy()
    qfe.build_qc_flag_export(df, pd.DataFrame(), pd.DataFrame())
    pd.testing.assert_frame_equal(df, before)


# --- the Stage 4 run on the example data ------------------------------------


def test_run_writes_the_export_next_to_analysis_ready(run_files) -> None:
    assert EXPORT in run_files and "data/analysis_ready.csv" in run_files


def test_export_has_no_empty_cell(export_text) -> None:
    assert export_text.columns.tolist() == list(qfe.EXPORT_COLUMNS)
    assert not (export_text == "").any().any()


def test_minus_999_if_and_only_if_flag_9(export_values) -> None:
    for param in qfe.MEASURED_PARAMETERS + qfe.CALCULATED_PARAMETERS:
        is_missing = export_values[param] == -999
        is_nine = export_values[f"{param}_qc_flag"] == 9
        assert (is_missing == is_nine).all(), param


def test_missing_numeric_is_written_as_the_number_minus_999(export_text) -> None:
    # Omega is blank on every example row.
    assert set(export_text["omega_aragonite_calc"]) == {"-999"}
    assert set(export_text["omega_aragonite_calc_qc_flag"]) == {"9"}


def test_export_holds_the_sample_rows_only(run_files, export_text) -> None:
    final = _text(run_files["data/analysis_ready.csv"])
    samples = final.loc[final["row_role"] == "SAMPLE", "record_id"].tolist()
    assert export_text["record_id"].tolist() == samples
    assert set(export_text["analysis_audit_status"]) <= {"PASS", "REVIEW", "FAIL"}


def test_analysis_ready_keeps_blanks_and_has_no_minus_999(run_files) -> None:
    final = _text(run_files["data/analysis_ready.csv"])
    assert (final == "").any().any()
    assert not final.isin(["-999", "-999.0"]).any().any()


def test_example_data_flags(export_values, export_text) -> None:
    # S005 has salinity 50, above the Stage 4 maximum of 42.
    assert _row(export_values, "S005")["salinity_qc_flag"] == 3
    # S010 and S015 fail the DIC closure (S015 also has a negative HCO3).
    for record_id in ("S010", "S015"):
        row = _row(export_values, record_id)
        for col in DIC_GROUP:
            assert row[f"{col}_qc_flag"] == 4, (record_id, col)
    # A clean sample: checked parameters 2, unchecked ones 1, calculated 0.
    clean = _row(export_values, "S001")
    assert clean["salinity_qc_flag"] == 2
    assert clean["dic_best_umol_kg_qc_flag"] == 0
    for col in UNCHECKED:
        present = export_values[col] != -999
        assert present.any(), col
        assert (export_values.loc[present, f"{col}_qc_flag"] == 1).all(), col
    # S007 has no sample_id; its row is still exported with the sentinel.
    assert _row(export_text, "S007")["sample_id"] == "-999"
    # A PASS row has no reason codes.
    assert _row(export_text, "S001")["analysis_audit_reason_codes"] == "-999"


def test_run_without_row_role_writes_no_export_and_notes_it() -> None:
    frame = pd.read_csv(STAGE3_GOLDEN)
    with_roles = stage4.run(frame, load_stage_config("stage4"), source="in.csv")
    without = stage4.run(frame.drop(columns="row_role"), load_stage_config("stage4"), source="in.csv")

    assert "data/analysis_ready_export.csv" not in without.data
    assert "No row_role column, so the QC-flag export was not written." in without.manifest["notes"]
    assert set(without.tables) == set(with_roles.tables)
    final = without.data["data/analysis_ready.csv"]
    assert len(final) == len(frame)
    statuses = final["analysis_audit_status"].value_counts().to_dict()
    assert statuses == with_roles.data["data/analysis_ready.csv"]["analysis_audit_status"].value_counts().to_dict()
