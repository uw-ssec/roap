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


# =============================================================================
# The metadata values
# =============================================================================

# The IOC metadata template (v1) rows build_sdg1431_metadata may fill, with the
# template's element names verbatim.
METADATA_ELEMENTS = {
    41: "First day of measurement included in data file (YYYY-MM-DD or YYYY-MM-DDTHH:MM:SS)",
    42: "Last day of measurement included in data file (YYYY-MM-DD or YYYY-MM-DDTHH:MM:SS)",
    43: "Site specific measurement longitude",
    44: "Site specific measurement latitude",
    45: "Transect measurement longitude easternmost",
    46: "Transect measurement longitude westernmost",
    47: "Transect measurement latitude northernmost",
    48: "Transect measurement latitude southernmost",
    59: "Cruise ID",
    64: "Depth: Variable abbreviation in data files",
    65: "Depth: Variable unit",
    86: "TA: Variable abbreviation in data files",
    88: "TA: Variable unit",
    90: "TA: Measured or calculated",
    95: "TA: Abbreviation of data quality flag scheme",
    96: "TA: Data quality flag scheme",
    112: "pH: Variable abbreviation in data files",
    117: "pH: pH scale",
    119: "pH: Abbreviation of data quality flag scheme",
    120: "pH: Data quality flag scheme",
    122: "pH: Temperature of measurement",
    201: "Temperature: Variable abbreviation in data files",
    203: "Temperature: Variable unit",
    208: "Temperature: Abbreviation of data quality flag scheme",
    209: "Temperature: Data quality flag scheme",
    214: "Salinity: Variable abbreviation in data files",
    216: "Salinity: Variable unit",
    221: "Salinity: Abbreviation of data quality flag scheme",
    222: "Salinity: Data quality flag scheme",
    227: "Var1: Variable abbreviation in data files",
    228: "Var1: Full variable name",
    230: "Var1: Variable unit",
}
# Per data-sheet column, the template rows that need a value in that column.
BLOCKS = {
    "DEPTH_SAMPLING": {64, 65},
    "ALKALI": {86, 88, 90, 95, 96},
    "PH_TOT": {112, 117, 119, 120, 122},
    "CTDTMP": {201, 203, 208, 209},
    "CTDSAL": {214, 216, 221, 222},
    "PH_TMP": {122, 227, 228, 230},
}
SOURCE = {
    "DEPTH_SAMPLING": "depth_m",
    "ALKALI": "ta_best_umolkg",
    "PH_TOT": "ph_best",
    "CTDTMP": "temperature_insitu_c",
    "CTDSAL": "salinity",
    "PH_TMP": "temperature_measurement_c",
}


def _metadata(*rows: dict) -> dict[int, str]:
    meta = sdg.build_sdg1431_metadata(sdg.build_sdg1431_sheet(_frame(*rows)))
    return dict(zip(meta["number"], meta["value"], strict=True))


def test_metadata_element_table_is_the_template_subset():
    assert sdg.METADATA_ELEMENTS == METADATA_ELEMENTS


def test_metadata_on_the_golden_run(golden_sheet):
    meta = sdg.build_sdg1431_metadata(golden_sheet)
    assert list(meta.columns) == ["number", "element", "value"]
    assert meta["number"].dtype == "int64"
    assert list(meta["number"]) == sorted(meta["number"])
    assert list(meta["element"]) == [METADATA_ELEMENTS[n] for n in meta["number"]]
    scheme = sdg.FLAG_SCHEME_TEXT
    assert dict(zip(meta["number"], meta["value"], strict=True)) == {
        41: "2024-03-01",
        42: "2024-03-20",
        45: "0.701576",
        46: "0.548977",
        47: "5.703098",
        48: "5.547154",
        59: "VISS-EX-2024",
        64: "DEPTH_SAMPLING",
        65: "m",
        86: "ALKALI",
        88: "umol/kg",
        90: "Measured",
        95: "ALKALI FLAG",
        96: scheme,
        112: "PH_TOT",
        117: "total scale",
        119: "PH_TOT FLAG",
        120: scheme,
        122: "23.86 to 28.68 C (per sample in column PH_TMP)",
        201: "CTDTMP",
        203: "decimal C",
        208: "CTDTMP FLAG",
        209: scheme,
        214: "CTDSAL",
        216: "PSU",
        221: "CTDSAL FLAG",
        222: scheme,
        227: "PH_TMP",
        228: "Temperature at which pH was measured",
        230: "decimal C",
    }


def test_metadata_does_not_change_the_sheet(golden_sheet):
    before = golden_sheet.copy()
    sdg.build_sdg1431_metadata(golden_sheet)
    pd.testing.assert_frame_equal(golden_sheet, before)


def test_flag_scheme_text_is_one_plain_ascii_line():
    text = sdg.FLAG_SCHEME_TEXT
    assert text.isascii()
    assert "\n" not in text
    for flag in ("1 not evaluated", "2 acceptable", "3 questionable", "4 known bad", "9 missing"):
        assert flag in text


def test_one_site_fills_the_site_rows_not_the_transect_rows():
    values = _metadata(
        _row(),
        _row(sample_date="2024-03-02T00:00:00Z", longitude_deg=0.500000001),
        _row(latitude_deg=-999, longitude_deg=-999),
        _row(latitude_deg=-999, longitude_deg=99.0),
    )
    assert values[43] == "0.5"
    assert values[44] == "5.5"
    assert not {45, 46, 47, 48} & set(values)


def test_several_positions_fill_the_transect_rows_not_the_site_rows():
    values = _metadata(
        _row(latitude_deg=-10.25, longitude_deg=170.0),
        _row(latitude_deg=12.0, longitude_deg=-3.5),
        _row(latitude_deg=99.0, longitude_deg=-999),
    )
    assert not {43, 44} & set(values)
    assert (values[45], values[46], values[47], values[48]) == ("170", "-3.5", "12", "-10.25")


def test_no_position_no_date_no_cruise_leaves_those_rows_out():
    values = _metadata(
        _row(latitude_deg=-999, longitude_deg=-999, sample_date="-999", cruise_id="-999")
    )
    assert not {41, 42, 43, 44, 45, 46, 47, 48, 59} & set(values)
    assert values[86] == "ALKALI"


def test_dates_are_the_first_and_last_day():
    values = _metadata(
        _row(sample_date="2024-05-02T23:59:00Z"),
        _row(sample_date="2023-12-31T08:00:00Z"),
        _row(sample_date="-999"),
    )
    assert (values[41], values[42]) == ("2023-12-31", "2024-05-02")


def test_cruise_ids_are_distinct_in_order_of_first_appearance():
    values = _metadata(
        _row(cruise_id="B-2"),
        _row(cruise_id="A-1"),
        _row(cruise_id="-999"),
        _row(cruise_id="B-2"),
        _row(cruise_id="007"),
    )
    assert values[59] == "B-2; A-1; 007"


@pytest.mark.parametrize("column", list(BLOCKS))
def test_a_variable_with_no_value_leaves_its_block_out(column):
    values = _metadata(_row(**{SOURCE[column]: -999}), _row(**{SOURCE[column]: ""}))
    assert not BLOCKS[column] & set(values)
    for other, numbers in BLOCKS.items():
        if other != column:
            assert numbers - BLOCKS[column] <= set(values), other


def test_ph_temperature_single_value():
    values = _metadata(_row(), _row(temperature_measurement_c=25.000000001))
    assert values[122] == "25 C"


def test_ph_temperature_ignores_rows_without_a_ph_value():
    values = _metadata(
        _row(temperature_measurement_c=25.0),
        _row(ph_best=-999, temperature_measurement_c=10.0),
        _row(ph_best_source="ph_calculated", temperature_measurement_c=12.0),
    )
    assert values[122] == "25 C"


def test_ph_temperature_left_out_when_no_ph_row_has_one():
    values = _metadata(
        _row(temperature_measurement_c=-999),
        _row(ph_best_source="ph_calculated", temperature_measurement_c=10.0),
    )
    assert 122 not in values
    assert values[112] == "PH_TOT"
    assert values[227] == "PH_TMP"


def test_ph_temperature_range():
    values = _metadata(_row(temperature_measurement_c=20.5), _row(temperature_measurement_c=25.0))
    assert values[122] == "20.5 to 25 C (per sample in column PH_TMP)"


@pytest.mark.parametrize(
    ("value", "text"),
    [
        (5.500000001, "5.5"),
        (5.4999999999, "5.5"),
        (1234567.0, "1234567"),
        (25.0, "25"),
        (0.0000001, "0"),
        (-0.0000001, "0"),
        (-3.25, "-3.25"),
        (5.547154266433813, "5.547154"),
    ],
)
def test_numbers_are_written_plainly(value, text):
    assert _metadata(_row(longitude_deg=value))[43] == text


def test_only_listed_rows_are_ever_filled(golden_sheet):
    meta = sdg.build_sdg1431_metadata(golden_sheet)
    assert set(meta["number"]) <= set(METADATA_ELEMENTS)
    assert 130 not in set(meta["number"])
