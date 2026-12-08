"""GROUP_BY named like a corrections-table column stops Stage QC (#127).

``build_corrections_table`` writes the group column next to its own columns,
so a group column with one of their names cannot be kept apart from them.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from roap import qc_ta_ph
from roap.common import CORRECTIONS_TABLE_COLUMNS, build_corrections_table, read_excel_sheets
from roap.stage_config import load_stage_config

REPO_ROOT = Path(__file__).resolve().parent.parent
WORKBOOK = REPO_ROOT / "examples" / "example_data.xlsx"
CRM_VALUES = REPO_ROOT / "configs" / "crm_certified_values.yaml"

RESERVED = ["n", "correction", "sd", "group_has_min_n", "overall_n", "overall_correction", "overall_sd"]


def _run_grouped_by(column: str, **params) -> dict:
    """Stage QC on the example data with an extra ``column`` used as GROUP_BY."""
    cfg = load_stage_config("qc")
    cfg.load_crm_values(CRM_VALUES)
    sheets = read_excel_sheets(WORKBOOK, 0)
    df = sheets["oa_data"].copy()
    df[column] = ["d1" if i % 2 else "d2" for i in range(len(df))]
    sheets["oa_data"] = df
    return qc_ta_ph.run(sheets, cfg, {"WRITE_PLOTS": False, "GROUP_BY": column, **params}).tables


def _assert_reserved_message(message: str, name: str) -> None:
    assert "\n" not in message
    assert f"GROUP_BY '{name}'" in message
    assert ", ".join(RESERVED) in message
    assert "rename" in message.lower()


@pytest.mark.parametrize("name", RESERVED)
def test_ta_correction_stops_on_a_reserved_group_column(name: str) -> None:
    with pytest.raises(ValueError) as exc:
        _run_grouped_by(name)
    _assert_reserved_message(str(exc.value), name)


@pytest.mark.parametrize("name", RESERVED)
def test_ph_standard_correction_stops_on_a_reserved_group_column(name: str) -> None:
    # With the TA correction off, the pH-standard correction is the first to group.
    with pytest.raises(ValueError) as exc:
        _run_grouped_by(name, CRM_CORRECT_TA=False)
    _assert_reserved_message(str(exc.value), name)


def test_reserved_names_are_the_grouped_table_columns() -> None:
    df = pd.DataFrame(
        {"g": ["a", "a", "b"], "diff": [1.0, 2.0, 3.0], "diff_is_outlier": [False, False, False]}
    )
    table = build_corrections_table(df, group_by="g", diff_col="diff", min_n=2)
    assert table.columns.tolist() == ["g", *CORRECTIONS_TABLE_COLUMNS]


def test_reserved_name_that_is_not_a_column_is_still_ignored() -> None:
    df = pd.DataFrame({"diff": [1.0, 2.0, 3.0], "diff_is_outlier": [False, False, False]})
    table = build_corrections_table(df, group_by="n", diff_col="diff", min_n=2)
    assert table.columns.tolist() == ["overall_n", "overall_correction", "overall_sd"]
    assert table["overall_n"].tolist() == [3]


@pytest.mark.parametrize("name", ["session", "mean"])
def test_non_reserved_group_column_keeps_its_corrections(name: str) -> None:
    # Values are those main gave before #127, for any non-reserved name.
    tables = _run_grouped_by(name)
    ta = tables["sheet_oa_data/qc/ta_corrections.csv"]
    assert ta.columns.tolist() == [
        name, "ta_corr_n", "ta_corr_value", "ta_corr_sd", "ta_corr_group_has_min_n",
        "overall_n", "overall_correction", "overall_sd", "ta_corr_se",
    ]
    assert ta[name].tolist() == ["d1", "d2"]
    assert ta["ta_corr_n"].tolist() == [2, 2]
    assert ta["ta_corr_value"].tolist() == pytest.approx([0.36, -2.59])
    assert ta["overall_correction"].tolist() == pytest.approx([-1.115, -1.115])

    ph = tables["sheet_oa_data/qc/phstd_corrections_tris.csv"]
    assert ph[name].tolist() == ["d1", "d2"]
    assert ph["phstd_corr_n"].tolist() == [1, 2]
    assert pd.isna(ph["phstd_corr_value"].iloc[0])
    assert ph["phstd_corr_value"].iloc[1] == pytest.approx(0.019)
