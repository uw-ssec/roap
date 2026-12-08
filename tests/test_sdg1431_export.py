"""The SDG 14.3.1 data sheet built from the Stage 4 QC-flag export (#20)."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import openpyxl
import pandas as pd
import pytest

from roap import sdg1431_export as sdg

REPO_ROOT = Path(__file__).resolve().parent.parent
GOLDEN_EXPORT = (
    REPO_ROOT
    / "tests"
    / "golden"
    / "example_data"
    / "oa_stage4_outputs"
    / "data"
    / "analysis_ready_export.csv"
)

SHEET_COLUMNS = [
    "MOORING_NAME",
    "LATITUDE",
    "LONGITUDE",
    "DATE_UTC",
    "TIME_UTC",
    "DEPTH_SAMPLING",
    "CTDTMP",
    "CTDTMP FLAG",
    "CTDSAL",
    "CTDSAL FLAG",
    "ALKALI",
    "ALKALI FLAG",
    "PH_TOT",
    "PH_TOT FLAG",
    "PH_TMP",
]
UNITS_ROW = [
    None,
    "decimal degrees",
    "decimal degrees",
    None,
    None,
    "meters",
    "decimal C",
    None,
    "PSU",
    None,
    "umol/kg",
    None,
    "total scale",
    None,
    "decimal C",
]
NUMERIC_COLUMNS = [
    "LATITUDE",
    "LONGITUDE",
    "DEPTH_SAMPLING",
    "CTDTMP",
    "CTDSAL",
    "ALKALI",
    "PH_TOT",
    "PH_TMP",
]
FLAG_COLUMNS = ["CTDTMP FLAG", "CTDSAL FLAG", "ALKALI FLAG", "PH_TOT FLAG"]


@pytest.fixture(scope="module")
def golden() -> pd.DataFrame:
    return pd.read_csv(GOLDEN_EXPORT)


@pytest.fixture(scope="module")
def golden_sheet(golden) -> pd.DataFrame:
    return sdg.build_sdg1431_sheet(golden)


def _row(**overrides) -> dict:
    """One QC-flag export row with every column the sheet needs."""
    row = {
        "cruise_id": "CRUISE-1",
        "sample_date": "2024-03-01T00:00:00Z",
        "latitude_deg": 5.5,
        "longitude_deg": 0.5,
        "depth_m": 2.0,
        "temperature_insitu_c": 24.0,
        "temperature_insitu_c_qc_flag": 2,
        "salinity": 34.0,
        "salinity_qc_flag": 2,
        "ta_best_umolkg": 2250.0,
        "ta_best_umolkg_qc_flag": 2,
        "ta_best_source": "ta_corrected_umolkg",
        "ph_best": 8.0,
        "ph_best_qc_flag": 2,
        "ph_best_source": "ph_after_phstd_qc",
        "ph_best_scale_norm": "total",
        "temperature_measurement_c": 25.0,
    }
    row.update(overrides)
    return row


def _frame(*rows: dict) -> pd.DataFrame:
    return pd.DataFrame(list(rows))


# =============================================================================
# The sheet frame
# =============================================================================


def test_columns_are_the_portal_template_subset_in_order(golden_sheet):
    assert list(golden_sheet.columns) == SHEET_COLUMNS


def test_units_constant_matches_row_two():
    assert [sdg.UNITS.get(col) for col in SHEET_COLUMNS] == UNITS_ROW


def test_no_calculated_parameter_is_exported(golden_sheet):
    for name in golden_sheet.columns:
        lower = name.lower()
        for word in ("dic", "pco2", "omega", "co2sys", "co3", "revelle"):
            assert word not in lower, name
    assert "ph_co2sys" not in sdg.COLUMN_MAP.values()
    assert "dic_best_umol_kg" not in sdg.COLUMN_MAP.values()


def test_golden_row_count_and_no_sentinel(golden, golden_sheet):
    assert len(golden_sheet) == len(golden) == 20
    for col in golden_sheet.columns:
        for value in golden_sheet[col]:
            assert not (isinstance(value, (int, float)) and value == -999), col
            assert value != "-999", col


def test_golden_spot_values(golden_sheet):
    first = golden_sheet.iloc[0]  # record_id S001
    assert first["MOORING_NAME"] == "VISS-EX-2024"
    assert first["LATITUDE"] == pytest.approx(5.548704057043798)
    assert first["LONGITUDE"] == pytest.approx(0.5529323495133089)
    assert first["DATE_UTC"] == dt.date(2024, 3, 1)
    assert first["DEPTH_SAMPLING"] == 2.0
    assert first["CTDTMP"] == 24.41
    assert first["CTDTMP FLAG"] == 2
    assert first["CTDSAL"] == 33.08
    assert first["ALKALI"] == 2254.38
    assert first["ALKALI FLAG"] == 2
    assert first["PH_TOT"] == 8.03
    assert first["PH_TOT FLAG"] == 2
    assert first["PH_TMP"] == 24.35

    s005 = golden_sheet.iloc[4]  # record_id S005: salinity 50.00 out of range
    assert s005["CTDSAL"] == 50.0
    assert s005["CTDSAL FLAG"] == 3

    s020 = golden_sheet.iloc[19]  # record_id S020
    assert s020["DATE_UTC"] == dt.date(2024, 3, 20)
    assert s020["ALKALI"] == 2279.7
    assert s020["PH_TOT"] == 8.071


def test_golden_all_midnight_dates_give_blank_times(golden_sheet):
    assert golden_sheet["TIME_UTC"].isna().all()


def test_sentinel_values_become_blank_and_keep_flag_nine(golden):
    export = golden.head(2).copy()
    export["cruise_id"] = export["cruise_id"].astype(object)
    export.loc[0, "cruise_id"] = "-999"
    export.loc[0, "sample_date"] = "-999"
    export.loc[0, "latitude_deg"] = -999
    export.loc[0, "salinity"] = -999
    export.loc[0, "salinity_qc_flag"] = 9
    export.loc[0, "temperature_measurement_c"] = -999
    sheet = sdg.build_sdg1431_sheet(export)
    first = sheet.iloc[0]
    assert pd.isna(first["MOORING_NAME"])
    assert pd.isna(first["DATE_UTC"])
    assert pd.isna(first["TIME_UTC"])
    assert pd.isna(first["LATITUDE"])
    assert pd.isna(first["CTDSAL"])
    assert first["CTDSAL FLAG"] == 9
    assert pd.isna(first["PH_TMP"])
    # The second row is untouched.
    assert sheet.iloc[1]["CTDSAL"] == 34.68
    assert sheet.iloc[1]["MOORING_NAME"] == "VISS-EX-2024"


def test_ta_from_a_measured_source_is_kept():
    sheet = sdg.build_sdg1431_sheet(
        _frame(_row(ta_best_source="ta_umol_kg", ta_best_umolkg=2300.5))
    )
    assert sheet.iloc[0]["ALKALI"] == 2300.5
    assert sheet.iloc[0]["ALKALI FLAG"] == 2


@pytest.mark.parametrize("source", ["ta_best_umolkg", "ta_calculated", "-999"])
def test_ta_from_a_non_measured_source_is_blank_with_flag_nine(source):
    sheet = sdg.build_sdg1431_sheet(_frame(_row(ta_best_source=source, ta_best_umolkg=2300.5)))
    assert pd.isna(sheet.iloc[0]["ALKALI"])
    assert sheet.iloc[0]["ALKALI FLAG"] == 9


def test_ph_from_a_measured_source_is_kept():
    sheet = sdg.build_sdg1431_sheet(_frame(_row(ph_best_source="ph_observed", ph_best=7.95)))
    assert sheet.iloc[0]["PH_TOT"] == 7.95
    assert sheet.iloc[0]["PH_TOT FLAG"] == 2


@pytest.mark.parametrize("source", ["ph_best", "ph_calculated", "-999"])
def test_ph_from_a_non_measured_source_is_blank_with_flag_nine(source):
    sheet = sdg.build_sdg1431_sheet(_frame(_row(ph_best_source=source, ph_best=7.95)))
    assert pd.isna(sheet.iloc[0]["PH_TOT"])
    assert sheet.iloc[0]["PH_TOT FLAG"] == 9


def test_measured_source_sets_are_pinned():
    assert sdg.MEASURED_TA_SOURCES == frozenset({
        "ta_corrected_umolkg",
        "ta_corrected",
        "ta_umol_kg",
        "ta_umolkg",
        "ta",
        "TA",
    })
    assert sdg.MEASURED_PH_SOURCES == frozenset({
        "ph_after_phstd_qc",
        "ph_corrected_from_phstd",
        "pH_corrected_from_std",
        "ph_observed",
        "pH_lab",
        "ph_lab",
        "pH",
        "ph",
    })


def test_ph_on_another_scale_raises_with_counts():
    export = _frame(
        _row(ph_best_scale_norm="free"),
        _row(ph_best_scale_norm="free"),
        _row(ph_best_scale_norm="nbs"),
        _row(ph_best_scale_norm="total"),
    )
    with pytest.raises(ValueError) as info:
        sdg.build_sdg1431_sheet(export)
    message = str(info.value)
    assert "3 rows" in message
    assert "free: 2" in message
    assert "nbs: 1" in message


def test_ph_with_unknown_scale_raises():
    with pytest.raises(ValueError, match="missing: 1"):
        sdg.build_sdg1431_sheet(_frame(_row(ph_best_scale_norm="-999")))


def test_row_without_ph_on_another_scale_does_not_raise():
    export = _frame(
        _row(ph_best=-999, ph_best_qc_flag=9, ph_best_source="-999", ph_best_scale_norm="nbs"),
        _row(ph_best=7.9, ph_best_source="ph_calculated", ph_best_scale_norm="seawater"),
        _row(),
    )
    sheet = sdg.build_sdg1431_sheet(export)
    assert pd.isna(sheet.iloc[0]["PH_TOT"])
    assert sheet.iloc[0]["PH_TOT FLAG"] == 9
    assert pd.isna(sheet.iloc[1]["PH_TOT"])
    assert sheet.iloc[1]["PH_TOT FLAG"] == 9
    assert sheet.iloc[2]["PH_TOT"] == 8.0


def test_missing_input_columns_are_named():
    export = _frame(_row()).drop(columns=["salinity", "ph_best_scale_norm"])
    with pytest.raises(ValueError) as info:
        sdg.build_sdg1431_sheet(export)
    assert "salinity" in str(info.value)
    assert "ph_best_scale_norm" in str(info.value)


def test_real_times_are_kept_including_midnight():
    export = _frame(
        _row(sample_date="2024-03-01T13:45:10Z"),
        _row(sample_date="2024-03-02T00:00:00Z"),
        _row(sample_date="-999"),
    )
    sheet = sdg.build_sdg1431_sheet(export)
    assert list(sheet["DATE_UTC"][:2]) == [dt.date(2024, 3, 1), dt.date(2024, 3, 2)]
    assert sheet.iloc[0]["TIME_UTC"] == dt.time(13, 45, 10)
    assert sheet.iloc[1]["TIME_UTC"] == dt.time(0, 0, 0)
    assert pd.isna(sheet.iloc[2]["DATE_UTC"])
    assert pd.isna(sheet.iloc[2]["TIME_UTC"])


def test_all_midnight_times_are_blank():
    export = _frame(
        _row(sample_date="2024-03-01T00:00:00Z"), _row(sample_date="2024-03-02T00:00:00Z")
    )
    sheet = sdg.build_sdg1431_sheet(export)
    assert sheet["TIME_UTC"].isna().all()
    assert list(sheet["DATE_UTC"]) == [dt.date(2024, 3, 1), dt.date(2024, 3, 2)]


def test_input_frame_is_not_changed(golden):
    before = golden.copy()
    sdg.build_sdg1431_sheet(golden)
    pd.testing.assert_frame_equal(golden, before)


# =============================================================================
# The workbook
# =============================================================================


@pytest.fixture
def written(tmp_path, golden):
    export = golden.head(3).copy()
    export.loc[1, "salinity"] = -999
    export.loc[1, "salinity_qc_flag"] = 9
    export.loc[2, "sample_date"] = "2024-03-03T08:30:00Z"
    path = tmp_path / "sdg.xlsx"
    sdg.write_sdg1431_xlsx(sdg.build_sdg1431_sheet(export), path)
    return openpyxl.load_workbook(path)


def test_workbook_layout(written):
    assert written.sheetnames == ["data"]
    ws = written["data"]
    assert [c.value for c in ws[1]] == SHEET_COLUMNS
    assert [c.value for c in ws[2]] == UNITS_ROW
    assert ws.max_row == 5
    assert ws["A3"].value == "VISS-EX-2024"
    assert ws["G3"].value == 24.41


def test_workbook_cell_types(written):
    ws = written["data"]
    col = {name: idx + 1 for idx, name in enumerate(SHEET_COLUMNS)}
    for r in range(3, ws.max_row + 1):
        date_cell = ws.cell(r, col["DATE_UTC"])
        assert isinstance(date_cell.value, (dt.datetime, dt.date))
        assert date_cell.number_format == "yyyy-mm-dd"
        time_cell = ws.cell(r, col["TIME_UTC"])
        assert time_cell.value is None or isinstance(time_cell.value, dt.time)
        for name in NUMERIC_COLUMNS:
            value = ws.cell(r, col[name]).value
            assert value is None or (
                isinstance(value, (int, float)) and not isinstance(value, bool)
            ), (r, name)
        for name in FLAG_COLUMNS:
            value = ws.cell(r, col[name]).value
            assert isinstance(value, int) and not isinstance(value, bool), (r, name)
    # Row 4 is S002 with salinity blanked; row 5 carries a real time.
    assert ws.cell(4, col["CTDSAL"]).value is None
    assert ws.cell(4, col["CTDSAL FLAG"]).value == 9
    assert ws.cell(3, col["DATE_UTC"]).value.date() == dt.date(2024, 3, 1)
    assert ws.cell(3, col["TIME_UTC"]).value == dt.time(0, 0, 0)
    assert ws.cell(5, col["TIME_UTC"]).value == dt.time(8, 30, 0)
    assert ws.cell(5, col["TIME_UTC"]).number_format == "hh:mm:ss"


def test_workbook_blank_times_are_empty_cells(tmp_path, golden_sheet):
    path = tmp_path / "sdg.xlsx"
    sdg.write_sdg1431_xlsx(golden_sheet, path)
    ws = openpyxl.load_workbook(path)["data"]
    assert ws.max_row == 22
    assert all(ws.cell(r, 5).value is None for r in range(3, 23))


def test_write_refuses_to_overwrite(tmp_path, golden_sheet):
    path = tmp_path / "sdg.xlsx"
    path.write_bytes(b"existing")
    with pytest.raises(FileExistsError):
        sdg.write_sdg1431_xlsx(golden_sheet, path)
    assert path.read_bytes() == b"existing"
    sdg.write_sdg1431_xlsx(golden_sheet, path, overwrite=True)
    assert openpyxl.load_workbook(path).sheetnames == ["data"]


def test_text_starting_with_equals_is_stored_as_text_not_formula(tmp_path):
    sheet = sdg.build_sdg1431_sheet(_frame(_row(cruise_id="=1+1")))
    path = tmp_path / "sdg.xlsx"
    sdg.write_sdg1431_xlsx(sheet, path)
    cell = openpyxl.load_workbook(path)["data"]["A3"]
    assert cell.value == "=1+1"
    assert cell.data_type == "s"
