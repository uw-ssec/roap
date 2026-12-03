"""CRM repeatability table of Stage QC (#105).

One row per CRM batch (and TA-correction group, when ``GROUP_BY`` is set) and
measured parameter: n, mean, sample SD and mean offset from the certified
value, on the pre-correction values of the CRM rows the TA correction uses.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import pandas as pd
import pytest

from roap import qc_ta_ph
from roap.common import read_excel_sheets
from roap.qc_ta_ph import (
    CRM_REPEATABILITY_COLUMNS,
    TaSop,
    apply_ta_crm_correction,
    crm_repeatability_table,
)
from roap.stage_config import load_stage_config
from roap.stage_result import MANIFEST_PATH, write_stage_result_to_memory

REPO_ROOT = Path(__file__).resolve().parent.parent
WORKBOOK = REPO_ROOT / "examples" / "example_data.xlsx"
CRM_VALUES = REPO_ROOT / "configs" / "crm_certified_values.yaml"


def _frames(rows: list[tuple]) -> tuple[pd.DataFrame, pd.DataFrame]:
    """A Stage QC frame and its CRM QC table from (tag, role, batch, cert, ta, session, outlier) rows.

    The CRM QC table holds the CRM rows with numeric TA, as
    ``apply_ta_crm_correction`` returns them.
    """
    df = pd.DataFrame(
        rows,
        columns=["sample_tag", "row_role", "crm_batch_used", "ta_certified_umolkg", "ta", "session", "outlier"],
    )
    crm_qc = df.loc[df["row_role"].eq("CRM") & df["ta"].notna()].copy()
    crm_qc["ta_diff_umolkg"] = crm_qc["ta_certified_umolkg"] - crm_qc["ta"]
    crm_qc["ta_diff_umolkg_is_outlier"] = crm_qc["outlier"].astype("boolean")
    return df.drop(columns="outlier"), crm_qc.drop(columns="outlier")


def _two_batch_frames() -> tuple[pd.DataFrame, pd.DataFrame]:
    return _frames(
        [
            # Batch 213 (certified 2203.56): three kept runs, one outlier.
            ("RM213_1", "CRM", "213", 2203.56, 2204.0, "d1", False),
            ("RM213_2", "CRM", "213", 2203.56, 2202.0, "d1", False),
            ("RM213_3", "CRM", "213", 2203.56, 2206.0, "d1", False),
            ("RM213_4", "CRM", "213", 2203.56, 2290.0, "d1", True),
            # Batch 195 (certified 2213.51): two kept runs, one with no TA.
            ("RM195_1", "CRM", "195", 2213.51, 2214.0, "d1", False),
            ("RM195_2", "CRM", "195", 2213.51, 2215.0, "d1", False),
            ("RM195_3", "CRM", "195", 2213.51, None, "d1", False),
            # Samples and Standards never count, whatever their values.
            ("S001", "SAMPLE", "213", 2203.56, 2100.0, "d1", False),
            ("TRIS_1", "STANDARD", "213", 2203.56, 2500.0, "d1", False),
        ]
    )


def _row(table: pd.DataFrame, **keys) -> pd.Series:
    mask = pd.Series(True, index=table.index)
    for col, value in keys.items():
        mask &= table[col].astype(str).eq(str(value))
    assert int(mask.sum()) == 1, f"expected one row for {keys}, got {int(mask.sum())}"
    return table.loc[mask].iloc[0]


def test_two_batches_hand_computed() -> None:
    df, crm_qc = _two_batch_frames()
    table = crm_repeatability_table(df, crm_qc, ta_col="ta")

    assert table.columns.tolist() == CRM_REPEATABILITY_COLUMNS
    assert len(table) == 2
    assert set(table["parameter"]) == {"TA"}

    b213 = _row(table, crm_batch_used="213")
    # 2204, 2202, 2206: mean 2204, deviations 0, -2, 2, SD sqrt(8 / 2) = 2.
    assert b213["n"] == 3
    assert b213["mean"] == pytest.approx(2204.0)
    assert b213["sd"] == pytest.approx(2.0)
    assert b213["certified_value"] == pytest.approx(2203.56)
    assert b213["mean_minus_certified"] == pytest.approx(0.44)
    assert b213["n_excluded"] == 1  # the outlier

    b195 = _row(table, crm_batch_used="195")
    # 2214, 2215: mean 2214.5, SD sqrt(0.5) = 0.7071...
    assert b195["n"] == 2
    assert b195["mean"] == pytest.approx(2214.5)
    assert b195["sd"] == pytest.approx(math.sqrt(0.5))
    assert b195["mean_minus_certified"] == pytest.approx(0.99)
    assert b195["n_excluded"] == 1  # the run without TA


def test_samples_and_standards_never_contribute() -> None:
    df, crm_qc = _two_batch_frames()
    base = crm_repeatability_table(df, crm_qc, ta_col="ta")

    df2 = df.copy()
    df2.loc[df2["row_role"].isin(["SAMPLE", "STANDARD"]), "ta"] = 9999.0
    df2 = pd.concat([df2, df2.loc[df2["row_role"].eq("SAMPLE")]], ignore_index=True)
    assert crm_repeatability_table(df2, crm_qc, ta_col="ta").equals(base)
    assert int(base["n"].sum() + base["n_excluded"].sum()) == 7  # the 7 CRM rows


def test_single_run_group_has_blank_sd() -> None:
    df, crm_qc = _frames([("RM213_1", "CRM", "213", 2203.56, 2204.0, "d1", False)])
    row = crm_repeatability_table(df, crm_qc, ta_col="ta").iloc[0]
    assert row["n"] == 1
    assert row["mean"] == pytest.approx(2204.0)
    assert pd.isna(row["sd"])
    csv = crm_repeatability_table(df, crm_qc, ta_col="ta").to_csv(index=False)
    assert csv.splitlines()[1].split(",")[CRM_REPEATABILITY_COLUMNS.index("sd")] == ""


def test_group_with_only_excluded_runs_is_reported() -> None:
    df, crm_qc = _frames(
        [
            ("RM213_1", "CRM", "213", 2203.56, 2204.0, "d1", False),
            ("RM213_2", "CRM", "213", 2203.56, 2290.0, "d2", True),
        ]
    )
    table = crm_repeatability_table(df, crm_qc, ta_col="ta", group_by="session")
    assert table.columns.tolist() == ["crm_batch_used", "session", *CRM_REPEATABILITY_COLUMNS[1:]]
    d2 = _row(table, session="d2")
    assert d2["n"] == 0 and d2["n_excluded"] == 1
    assert pd.isna(d2["mean"]) and pd.isna(d2["sd"]) and pd.isna(d2["mean_minus_certified"])


def test_no_crm_rows_gives_empty_table_with_columns() -> None:
    df, crm_qc = _frames([("S001", "SAMPLE", "213", 2203.56, 2100.0, "d1", False)])
    table = crm_repeatability_table(df, crm_qc, ta_col="ta")
    assert table.empty
    assert table.columns.tolist() == CRM_REPEATABILITY_COLUMNS


def _correction_frame() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "sample_tag": ["RM213_1", "RM213_2", "RM213_3", "RM213_4", "S001", "S002"],
            "row_role": ["CRM", "CRM", "CRM", "CRM", "SAMPLE", "SAMPLE"],
            "ta": [2204.0, 2202.0, 2210.0, 2212.0, 2100.0, 2101.0],
            "session": ["d1", "d1", "d2", "d2", "d1", "d2"],
        }
    )


def _correct(df: pd.DataFrame, group_by):
    return apply_ta_crm_correction(
        df,
        ta_col="ta",
        sample_tag_col="sample_tag",
        crm_batch="213",
        crm_ta_override=None,
        group_by=group_by,
        require_ta_value_for_crm=True,
        min_crm_n=2,
        mad_k=3.5,
        max_abs_diff=20.0,
        correct_only_samples=True,
        sop=TaSop(no_adjust=2.0, reject=20.0),
    )


def test_groups_match_the_ta_correction_groups() -> None:
    out, crm_qc, corr_table, summary = _correct(_correction_frame(), group_by="session")
    table = crm_repeatability_table(out, crm_qc, ta_col="ta", group_by=summary["group_by"])
    assert table["session"].tolist() == corr_table["session"].tolist() == ["d1", "d2"]
    assert table["n"].tolist() == corr_table["ta_corr_n"].tolist()
    # The correction is certified minus measured, so it is minus the offset.
    assert (-table["mean_minus_certified"]).tolist() == pytest.approx(corr_table["ta_corr_value"].tolist())
    assert table["mean"].tolist() == pytest.approx([2203.0, 2211.0])


def test_no_group_by_gives_one_row_per_batch_of_measured_values() -> None:
    out, crm_qc, _, summary = _correct(_correction_frame(), group_by=None)
    table = crm_repeatability_table(out, crm_qc, ta_col="ta", group_by=summary["group_by"])
    assert table.columns.tolist() == CRM_REPEATABILITY_COLUMNS
    assert len(table) == 1
    # Mean of the measured CRM TA (2204, 2202, 2210, 2212), before correction.
    assert table["mean"].iloc[0] == pytest.approx(2207.0)
    assert table["mean_minus_certified"].iloc[0] == pytest.approx(-summary["overall_corr"])


def test_run_writes_the_table_on_example_data() -> None:
    cfg = load_stage_config("qc")
    cfg.load_crm_values(CRM_VALUES)
    result = qc_ta_ph.run(read_excel_sheets(WORKBOOK, 0), cfg, {"WRITE_PLOTS": False}, source=str(WORKBOOK))
    table = result.tables["sheet_oa_data/qc/crm_repeatability.csv"]
    assert table.columns.tolist() == CRM_REPEATABILITY_COLUMNS
    row = table.iloc[0]
    assert len(table) == 1
    # Example data: RM213_1..4 with TA 2204.1, 2202.8, 2208.2, 2203.6, none an
    # outlier; certified TA of batch 213 is 2203.56.
    # mean = 8818.7 / 4 = 2204.675; squared deviations sum to 17.4275,
    # SD = sqrt(17.4275 / 3) = 2.41022...; offset = 2204.675 - 2203.56 = 1.115.
    assert str(row["crm_batch_used"]) == "213"
    assert row["parameter"] == "TA"
    assert row["n"] == 4
    assert row["mean"] == pytest.approx(2204.675)
    assert row["sd"] == pytest.approx(math.sqrt(17.4275 / 3))
    assert row["certified_value"] == pytest.approx(2203.56)
    assert row["mean_minus_certified"] == pytest.approx(1.115)
    assert row["n_excluded"] == 0

    manifest = json.loads(write_stage_result_to_memory(result)[MANIFEST_PATH])
    assert "sheet_oa_data/qc/crm_repeatability.csv" in manifest["outputs"]


def _run_grouped_by(column: str) -> dict:
    """Stage QC on the example data with an extra ``column`` used as GROUP_BY."""
    cfg = load_stage_config("qc")
    cfg.load_crm_values(CRM_VALUES)
    sheets = read_excel_sheets(WORKBOOK, 0)
    df = sheets["oa_data"].copy()
    df[column] = ["d1" if i % 2 else "d2" for i in range(len(df))]
    sheets["oa_data"] = df
    return qc_ta_ph.run(sheets, cfg, {"WRITE_PLOTS": False, "GROUP_BY": column}).tables


def test_group_by_the_batch_column_lists_it_once() -> None:
    # The TA correction already supports GROUP_BY=crm_batch_used: the input
    # column is overwritten with the batch, so there is one group.
    tables = _run_grouped_by("crm_batch_used")
    table = tables["sheet_oa_data/qc/crm_repeatability.csv"]
    corr = tables["sheet_oa_data/qc/ta_corrections.csv"]
    assert table.columns.tolist() == CRM_REPEATABILITY_COLUMNS
    assert table["crm_batch_used"].tolist() == corr["crm_batch_used"].tolist() == ["213"]
    assert table["n"].tolist() == [4]
    assert table["mean"].iloc[0] == pytest.approx(2204.675)


def test_group_by_a_case_variant_of_the_batch_column_is_its_own_key() -> None:
    # "CRM_Batch_Used" is a different input column; the correction groups by
    # it, and so does the table, next to crm_batch_used.
    tables = _run_grouped_by("CRM_Batch_Used")
    table = tables["sheet_oa_data/qc/crm_repeatability.csv"]
    corr = tables["sheet_oa_data/qc/ta_corrections.csv"]
    assert table.columns.tolist() == ["crm_batch_used", "CRM_Batch_Used", *CRM_REPEATABILITY_COLUMNS[1:]]
    assert table["CRM_Batch_Used"].tolist() == corr["CRM_Batch_Used"].tolist()
    assert table["n"].tolist() == corr["ta_corr_n"].tolist()


def test_group_column_named_like_a_table_column_skips_only_the_table(monkeypatch) -> None:
    # GROUP_BY=mean runs on main. The table would overwrite the group values
    # with its own mean column, so it is not written and the TA report and
    # manifest say why; every other output is unchanged.
    def run_mean():
        cfg = load_stage_config("qc")
        cfg.load_crm_values(CRM_VALUES)
        sheets = read_excel_sheets(WORKBOOK, 0)
        df = sheets["oa_data"].copy()
        df["mean"] = ["d1" if i % 2 else "d2" for i in range(len(df))]
        sheets["oa_data"] = df
        return qc_ta_ph.run(sheets, cfg, {"WRITE_PLOTS": False, "GROUP_BY": "mean"}, source=str(WORKBOOK))

    with pytest.raises(ValueError, match="'mean'"):
        crm_repeatability_table(*_two_batch_frames(), ta_col="ta", group_by="mean")

    result = run_mean()
    assert "sheet_oa_data/qc/crm_repeatability.csv" not in result.tables
    note = qc_ta_ph.crm_repeatability_skip_reason("mean")
    assert "'mean'" in note
    ta_summary = result.manifest["sheet_summaries"]["oa_data"]["ta_summary"]
    assert note in ta_summary["diagnostics"]
    assert f"- {note}" in result.reports["sheet_oa_data/reports/ta_crm_report.md"]

    # The same run with the table stubbed out stands in for main.
    monkeypatch.setattr(qc_ta_ph, "crm_repeatability_skip_reason", lambda group_by: None)
    monkeypatch.setattr(qc_ta_ph, "crm_repeatability_table", lambda *a, **k: pd.DataFrame())
    baseline = run_mean()
    baseline.tables.pop("sheet_oa_data/qc/crm_repeatability.csv")
    assert note not in baseline.manifest["sheet_summaries"]["oa_data"]["ta_summary"]["diagnostics"]
    assert result.tables.keys() == baseline.tables.keys()
    for rel, frame in result.tables.items():
        pd.testing.assert_frame_equal(frame, baseline.tables[rel])
