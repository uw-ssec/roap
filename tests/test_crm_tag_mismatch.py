"""A declared CRM or Standard whose Tag prefix disagrees stops Stage QC (#17).

The Tag prefix decides the Row role (ADR-0006). A row whose ``sample_type``
says CRM or Standard but whose Tag gives another role would otherwise be
treated as a seawater Sample and get the TA correction, so it is an error.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from roap import qc_ta_ph, row_roles
from roap.common import read_excel_sheets
from roap.row_roles import DeclaredRoleMismatchError
from roap.stage_config import load_stage_config

REPO_ROOT = Path(__file__).resolve().parent.parent
WORKBOOK = REPO_ROOT / "examples" / "example_data.xlsx"
CRM_VALUES = REPO_ROOT / "configs" / "crm_certified_values.yaml"


def _check(df: pd.DataFrame, prefixes=None, cols=("sample_type",)) -> None:
    row_roles.check_declared_row_roles(df, prefixes, sample_type_cols=cols)


@pytest.mark.parametrize(
    ("tag", "declared", "tag_role"),
    [
        ("Batch213_1", "crm", "SAMPLE"),  # the issue's example
        ("tris_1", "crm", "STANDARD"),
        ("S001", "std", "SAMPLE"),
        ("RM213_1", "std", "CRM"),
        ("", "crm", "SAMPLE"),  # a blank Tag gives the Sample role
        ("Batch213_1", "  CRM ", "SAMPLE"),  # case and whitespace ignored
        ("S001", "STD", "SAMPLE"),
    ],
)
def test_declared_reference_with_disagreeing_tag_raises(tag, declared, tag_role) -> None:
    df = pd.DataFrame({"sample_tag": [tag], "sample_type": [declared]})
    with pytest.raises(DeclaredRoleMismatchError) as exc:
        _check(df)
    assert f"Tag prefix gives {tag_role}" in str(exc.value)


def test_error_is_a_value_error() -> None:
    assert issubclass(DeclaredRoleMismatchError, ValueError)


@pytest.mark.parametrize(
    ("tag", "declared"),
    [
        ("RM213_1", "crm"),
        ("tris_1", "std"),
        ("S001", "sample"),
        # Reverse case: the Tag says reference, sample_type says sample. The Tag
        # wins (ADR-0006) and a loosely filled sample_type must not block a run.
        ("RM213_1", "sample"),
        ("tris_1", "sample"),
        # Blank, missing and unrecognised sample_type values are not checked.
        ("Batch213_1", ""),
        ("Batch213_1", None),
        ("Batch213_1", float("nan")),
        ("Batch213_1", "phstd"),
        ("Batch213_1", "blank"),
    ],
)
def test_consistent_reverse_and_unchecked_rows_pass(tag, declared) -> None:
    _check(pd.DataFrame({"sample_tag": [tag], "sample_type": [declared]}))


def test_no_sample_type_column_means_no_check() -> None:
    _check(pd.DataFrame({"sample_tag": ["Batch213_1", "S001"]}))


def test_alias_column_crm_or_sample_is_checked() -> None:
    """Every candidate column that is present is checked; absent ones are skipped."""
    df = pd.DataFrame({"sample_tag": ["Batch213_1"], "crm_or_sample": ["crm"]})
    with pytest.raises(DeclaredRoleMismatchError, match="crm_or_sample 'crm'"):
        _check(df, cols=("sample_type", "crm_or_sample"))


def test_configured_prefixes_decide_what_agrees() -> None:
    df = pd.DataFrame({"sample_tag": ["CRM-7", "RM213_1"], "sample_type": ["crm", "crm"]})
    with pytest.raises(DeclaredRoleMismatchError) as exc:
        _check(df, prefixes={"CRM": "CRM"})
    message = str(exc.value)
    assert "1 row " in message
    assert "'RM213_1'" in message
    assert "'CRM-7'" not in message


def test_error_names_count_rows_tags_values_roles_and_fix() -> None:
    df = pd.DataFrame(
        {
            "sample_tag": ["S001", "Batch213_1", "RM213_1", "S002"],
            "sample_type": ["sample", "crm", "std", "sample"],
        },
        index=[10, 20, 30, 40],
    )
    with pytest.raises(DeclaredRoleMismatchError) as exc:
        row_roles.check_declared_row_roles(df, where="sheet 'oa_data'")
    message = str(exc.value)
    assert message.startswith("sheet 'oa_data': 2 rows ")
    # Row positions, not index labels.
    assert "row 1: Tag 'Batch213_1', sample_type 'crm' (CRM), Tag prefix gives SAMPLE" in message
    assert "row 2: Tag 'RM213_1', sample_type 'std' (STANDARD), Tag prefix gives CRM" in message
    assert "'S001'" not in message and "'S002'" not in message
    assert "CRM 'RM'" in message and "STANDARD 'TRIS'" in message
    assert "correct the Tag prefix or the sample_type" in message


def test_listing_is_capped() -> None:
    n = row_roles.MAX_LISTED_MISMATCHES + 5
    df = pd.DataFrame({"sample_tag": [f"Batch213_{i}" for i in range(n)], "sample_type": ["crm"] * n})
    with pytest.raises(DeclaredRoleMismatchError) as exc:
        _check(df)
    message = str(exc.value)
    assert f"{n} rows " in message
    assert message.count("Tag 'Batch213_") == row_roles.MAX_LISTED_MISMATCHES
    assert "... and 5 more" in message


# --- Through Stage QC's run() ------------------------------------------------


def _qc_config():
    cfg = load_stage_config("qc")
    cfg.load_crm_values(CRM_VALUES)
    return cfg


def _example_with_untagged_crm() -> dict:
    sheets = read_excel_sheets(WORKBOOK, 0)
    name, df = next(iter(sheets.items()))
    df = df.copy()
    pos = int(df.index.get_loc(df.index[df["sample_tag"].astype(str).str.startswith("RM")][0]))
    df.iloc[pos, df.columns.get_loc("sample_tag")] = "Batch213_1"
    return {name: df}, pos


def test_stage_qc_run_stops_before_any_correction(monkeypatch) -> None:
    sheets, pos = _example_with_untagged_crm()
    called = []

    def _spy(*args, **kwargs):
        called.append("correction")
        raise AssertionError("a correction ran before the mismatch check")

    monkeypatch.setattr(qc_ta_ph, "apply_ta_crm_correction", _spy)
    monkeypatch.setattr(qc_ta_ph, "apply_ph_standard_qc_and_correction", _spy)
    with pytest.raises(DeclaredRoleMismatchError) as exc:
        qc_ta_ph.run(sheets, _qc_config(), source=str(WORKBOOK))
    assert not called
    message = str(exc.value)
    assert "sheet 'oa_data'" in message
    assert f"row {pos}: Tag 'Batch213_1', crm_or_sample 'crm' (CRM), Tag prefix gives SAMPLE" in message


def test_stage_qc_run_on_shipped_example_passes() -> None:
    result = qc_ta_ph.run(read_excel_sheets(WORKBOOK, 0), _qc_config(), source=str(WORKBOOK))
    assert result.tables
