"""CRM and Standard detection is by Tag prefix only, never by sample_type (ADR-0006, #17)."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from roap import qc_ta_ph, row_roles
from roap.common import read_excel_sheets
from roap.stage_config import load_stage_config

REPO_ROOT = Path(__file__).resolve().parent.parent
WORKBOOK = REPO_ROOT / "examples" / "example_data.xlsx"
CRM_VALUES = REPO_ROOT / "configs" / "crm_certified_values.yaml"
TYPE_COLS = ("sample_type", "crm_or_sample")


def _example() -> pd.DataFrame:
    return next(iter(read_excel_sheets(WORKBOOK, 0).values()))


def _drop(df: pd.DataFrame) -> pd.DataFrame:
    return df.drop(columns=[c for c in TYPE_COLS if c in df.columns])


def _fill(value):
    def mutate(df: pd.DataFrame) -> pd.DataFrame:
        out = df.copy()
        for col in TYPE_COLS:
            if col in out.columns:
                out[col] = value
        return out

    return mutate


def _reverse(df: pd.DataFrame) -> pd.DataFrame:
    return _fill(list(reversed(df["crm_or_sample"].tolist())))(df)


MUTATIONS = {
    "removed": _drop,
    "all_sample": _fill("sample"),
    "all_blank": _fill(""),
    "all_missing": _fill(None),
    "unrecognised": _fill("bottle"),
    "reversed": _reverse,
}


@pytest.mark.parametrize("mutation", sorted(MUTATIONS))
def test_sample_type_never_changes_row_roles(mutation) -> None:
    df = _example()
    expected = row_roles.assign_row_roles(df).tolist()
    assert row_roles.assign_row_roles(MUTATIONS[mutation](df)).tolist() == expected


def test_example_roles_follow_the_tag_prefix() -> None:
    df = _example()
    tag = df["sample_tag"].astype(str).str.upper()
    expected = ["CRM" if t.startswith("RM") else "STANDARD" if t.startswith("TRIS") else "SAMPLE" for t in tag]
    assert row_roles.assign_row_roles(df).tolist() == expected


@pytest.mark.parametrize(
    ("prefixes", "tags", "expected"),
    [
        ({"CRM": "CRM"}, ["CRM-7", "RM213_1", "tris_1"], ["CRM", "SAMPLE", "STANDARD"]),
        ({"STANDARD": "amp"}, ["AMP_1", "tris_1", "RM213_1"], ["STANDARD", "SAMPLE", "CRM"]),
    ],
)
def test_configured_prefixes_are_honoured_whatever_sample_type_says(prefixes, tags, expected) -> None:
    for declared in (["sample"] * 3, ["crm"] * 3, ["std"] * 3, [""] * 3):
        df = pd.DataFrame({"sample_tag": tags, "sample_type": declared})
        assert row_roles.assign_row_roles(df, prefixes).tolist() == expected


def _qc_config(params=None):
    cfg = load_stage_config("qc")
    cfg.load_crm_values(CRM_VALUES)
    if params:
        cfg.config.setdefault("parameters", {}).update(params)
    return cfg


def _row_role_after_qc(df: pd.DataFrame, params=None) -> list:
    result = qc_ta_ph.run({"oa_data": df}, _qc_config(params), source=str(WORKBOOK))
    return result.tables["sheet_oa_data/data/derived.csv"][row_roles.ROW_ROLE_COL].tolist()


@pytest.mark.parametrize("mutation", ["removed", "all_sample", "unrecognised"])
def test_stage_qc_row_role_ignores_sample_type(mutation) -> None:
    df = _example()
    assert _row_role_after_qc(MUTATIONS[mutation](df)) == _row_role_after_qc(df)


def test_stage_qc_uses_configured_prefixes() -> None:
    """A CRM retagged under a configured prefix keeps the CRM role and passes the check."""
    df = _example()
    df["sample_tag"] = df["sample_tag"].astype(str).str.replace(r"^RM", "CRM", regex=True)
    roles = _row_role_after_qc(df, {"ROW_ROLE_PREFIXES": {"CRM": "CRM", "STANDARD": "tris"}})
    assert roles == _row_role_after_qc(_example())
