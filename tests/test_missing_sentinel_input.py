"""A ``-999`` cell in an input workbook is read as missing (issue #16).

The Frontiers 2021 data standard uses ``-999`` as its missing-value sentinel.
At the workbook boundary (``common.read_excel_sheets``) a cell numerically
equal to -999 (the number, or text such as ``-999`` / ``-999.00`` with
surrounding whitespace ignored) must be read exactly as an empty cell would
be, dtype included, and must leave every other column as read.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pandas as pd
import pytest

from roap import qc_ta_ph
from roap.common import _is_missing_sentinel, read_excel_sheets
from roap.stage_config import load_stage_config
from roap.stage_result import write_stage_result_to_memory

REPO_ROOT = Path(__file__).resolve().parent.parent
WORKBOOK = REPO_ROOT / "examples" / "example_data.xlsx"
CRM_VALUES = REPO_ROOT / "configs" / "crm_certified_values.yaml"


def _write(path: Path, df: pd.DataFrame, sheet_name: str = "oa_data") -> Path:
    with pd.ExcelWriter(path, engine="openpyxl") as writer:
        df.to_excel(writer, sheet_name=sheet_name, index=False)
    return path


def _example_with(tmp_path: Path, name: str, ta_cell, sal_cell) -> Path:
    """The example workbook with one Sample row's TA and another's salinity replaced."""
    df = pd.read_excel(WORKBOOK, sheet_name=0)
    samples = df.index[df["crm_or_sample"].astype("string").str.strip().str.lower().eq("sample")]
    df["ta"] = df["ta"].astype(object)
    df["salinity"] = df["salinity"].astype(object)
    df.loc[samples[0], "ta"] = ta_cell
    df.loc[samples[1], "salinity"] = sal_cell
    return _write(tmp_path / f"{name}.xlsx", df)


def _qc_derived(xlsx: Path) -> bytes:
    cfg = load_stage_config("qc")
    cfg.load_crm_values(CRM_VALUES)
    result = qc_ta_ph.run(
        read_excel_sheets(xlsx, 0), cfg, {"WRITE_PLOTS": "no", "WRITE_HTML_TABLE": False}, source="book.xlsx"
    )
    return write_stage_result_to_memory(result)["sheet_oa_data/data/derived.csv"]


# =============================================================================
# Reproduction: a -999 Sample row behaves like an empty one through Stage QC
# =============================================================================


def test_sentinel_sample_row_reads_like_an_empty_cell(tmp_path) -> None:
    sentinel = read_excel_sheets(_example_with(tmp_path, "sentinel", -999, -999), 0)["oa_data"]
    empty = read_excel_sheets(_example_with(tmp_path, "empty", None, None), 0)["oa_data"]
    pd.testing.assert_frame_equal(sentinel, empty)


def test_sentinel_sample_row_gives_the_same_qc_output_as_an_empty_cell(tmp_path) -> None:
    sentinel = _qc_derived(_example_with(tmp_path, "sentinel", -999, -999))
    empty = _qc_derived(_example_with(tmp_path, "empty", None, None))
    assert sentinel == empty


# =============================================================================
# Column dtypes match the empty-cell read
# =============================================================================

COLUMNS = {
    "int": [1, -999, 3],
    "float": [1.5, -999.0, 3.5],
    "int_text_sentinel": [1, "-999", 3],
    "float_text_sentinel_spaces": [1.5, " -999.0 ", 3.5],
    "text": ["a", "-999", "b"],
    "text_spaces": ["a", "\t-999 ", "b"],
    "text_float": ["a", "-999.0", "b"],
    "text_number_sentinel": ["a", -999, "b"],
    "datetime": [datetime(2024, 3, 1), -999, datetime(2024, 3, 3)],
    "datetime_text_sentinel": [datetime(2024, 3, 1), "-999", datetime(2024, 3, 3)],
    "bool": [True, -999, False],
    "bool_text_sentinel": [True, "-999", False],
    "mixed": [1, "-999", "x"],
    "text_na_kept": ["NA", -999, "b"],
    2024: [1.5, -999, 2.5],  # a non-text header
}


def _sentinel_and_empty(tmp_path: Path, columns: dict) -> tuple[pd.DataFrame, pd.DataFrame]:
    empty = {name: [v if i != 1 else None for i, v in enumerate(values)] for name, values in columns.items()}
    a = read_excel_sheets(_write(tmp_path / "sentinel.xlsx", pd.DataFrame(columns), "s"), "s")["s"]
    b = read_excel_sheets(_write(tmp_path / "empty.xlsx", pd.DataFrame(empty), "s"), "s")["s"]
    return a, b


@pytest.mark.parametrize("column", list(COLUMNS), ids=str)
def test_sentinel_column_matches_the_empty_cell_read(tmp_path, column) -> None:
    sentinel, empty = _sentinel_and_empty(tmp_path, {column: COLUMNS[column]})
    pd.testing.assert_frame_equal(sentinel, empty)


def test_all_sentinel_column_reads_as_an_all_empty_column(tmp_path) -> None:
    ids = ["a", "b", "c"]
    frame = pd.DataFrame({"id": ids, "x": [-999, "-999", -999.0]})
    blank = pd.DataFrame({"id": ids, "x": [None, None, None]})
    sentinel = read_excel_sheets(_write(tmp_path / "sentinel.xlsx", frame, "s"), "s")["s"]
    empty = read_excel_sheets(_write(tmp_path / "blank.xlsx", blank, "s"), "s")["s"]
    pd.testing.assert_frame_equal(sentinel, empty)


@pytest.mark.parametrize(
    "rows",
    [
        [[1, "a"], [-999, "-999"], [2, "b"]],  # middle row: kept as an empty row
        [[1, "a"], [2, "b"], [-999, " -999.0 "]],  # trailing row: dropped
        [[1, "a"], [2, "b"], [-999, None], [None, "-999"]],  # trailing rows mixing sentinel and empty
        pytest.param(
            [[1, "a"], [2, "b"], [-999, "NA"]],
            marks=pytest.mark.xfail(
                strict=True,
                reason=(
                    "Known divergence: pandas reads the text 'NA' as NaN, so on the one typed read this "
                    "trailing row is all missing and is dropped; with the -999 cell empty pandas keeps it. "
                    "Telling 'NA' from an empty cell needs a second read (fix round 1 ruling: none)."
                ),
            ),
        ),
        [[1, 5], [2, 6], [-999, None]],  # y's only empty cell is in the dropped row
    ],
)
def test_sentinel_only_rows_read_like_empty_rows(tmp_path, rows) -> None:
    blank_rows = [[None if _is_missing_sentinel(v) else v for v in row] for row in rows]
    sentinel = read_excel_sheets(_write(tmp_path / "s.xlsx", pd.DataFrame(rows, columns=["x", "y"]), "s"), "s")
    empty = read_excel_sheets(_write(tmp_path / "e.xlsx", pd.DataFrame(blank_rows, columns=["x", "y"]), "s"), "s")
    pd.testing.assert_frame_equal(sentinel["s"], empty["s"])


def test_every_sheet_is_read_with_the_sentinel_rule(tmp_path) -> None:
    path = tmp_path / "book.xlsx"
    with pd.ExcelWriter(path, engine="openpyxl") as writer:
        pd.DataFrame({"x": [1, -999, 3]}).to_excel(writer, sheet_name="a", index=False)
        pd.DataFrame({"x": ["-999", "b", "c"]}).to_excel(writer, sheet_name="b", index=False)
    sheets = read_excel_sheets(path, "all")
    assert sheets["a"]["x"].isna().tolist() == [False, True, False]
    assert sheets["b"]["x"].isna().tolist() == [True, False, False]


# =============================================================================
# The matching rule: numerically equal to -999
# =============================================================================


@pytest.mark.parametrize(
    "value", [-999, -999.0, "-999", "-999.0", "-999.00", " -999", "-999 ", " -999.00 ", "\t-999.0\n"]
)
def test_sentinel_values(value) -> None:
    assert _is_missing_sentinel(value)


@pytest.mark.parametrize(
    "value",
    [
        -9999, -99, 999, -999.5, -998.9999, "-9999", "-99", "999", "-999.1", "-999a", "-9_99",
        "- 999", "−999", "", "nan", None, float("nan"), True, False, datetime(2024, 3, 1),
    ],
)
def test_values_that_are_not_the_sentinel(value) -> None:
    assert not _is_missing_sentinel(value)


def test_values_near_the_sentinel_are_kept_in_a_workbook(tmp_path) -> None:
    columns = {
        "num": [-9999, -99, -999.5, 999],
        "text": ["-9999", "-99", "- 999", "x"],
        "num_text": [1.0, "-99.9", 2.0, " -999.1 "],
    }
    sheet = read_excel_sheets(_write(tmp_path / "near.xlsx", pd.DataFrame(columns), "s"), "s")["s"]
    assert sheet["num"].tolist() == [-9999, -99, -999.5, 999]
    assert sheet["text"].tolist() == ["-9999", "-99", "- 999", "x"]
    assert sheet["num_text"].tolist() == [1.0, -99.9, 2.0, -999.1]


def test_text_that_parses_to_minus_999_is_the_sentinel_in_a_workbook(tmp_path) -> None:
    columns = {"text": ["a", "-999.00", "b"], "num_text": [1.0, " -999.00 ", 2.0]}
    sentinel, empty = _sentinel_and_empty(tmp_path, columns)
    pd.testing.assert_frame_equal(sentinel, empty)


def test_a_sentinel_does_not_change_an_unrelated_column(tmp_path) -> None:
    """Reviewer case: Excel booleans mixed with numeric 0/1 read as int, sentinel or not."""
    frame = pd.DataFrame({"x": [1.5, -999, 2.5, 3.5], "flags": [False, True, 1, 1]})
    blank = pd.DataFrame({"x": [1.5, None, 2.5, 3.5], "flags": [False, True, 1, 1]})
    sentinel = read_excel_sheets(_write(tmp_path / "s.xlsx", frame, "s"), "s")["s"]
    empty = read_excel_sheets(_write(tmp_path / "e.xlsx", blank, "s"), "s")["s"]
    pd.testing.assert_frame_equal(sentinel, empty)
    plain = pd.read_excel(tmp_path / "e.xlsx", sheet_name="s")
    pd.testing.assert_series_equal(sentinel["flags"], plain["flags"])
