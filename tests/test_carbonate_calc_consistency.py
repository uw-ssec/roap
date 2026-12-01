"""The internal carbonate calculation must leave one consistent chemistry (#27).

When PyCO2SYS recomputes a row, it overwrites the species columns. The DIC and
pCO2 the rest of the pipeline reads (``dic_calculated_umol_kg``,
``dic_best_umol_kg``, ``pco2_best_uatm``) must come from the same calculation,
or the strict DIC species audit compares new species with the old DIC and fails
every recomputed row.
"""

import shutil
from pathlib import Path

import pandas as pd
import pytest

pytest.importorskip("PyCO2SYS")

from roap import carbonate_calc as cc
from roap.pipeline import run_pipeline

REPO_ROOT = Path(__file__).resolve().parent.parent
EXAMPLE_XLSX = REPO_ROOT / "examples" / "example_data.xlsx"

STALE_DIC = 2060.48
STALE_PCO2 = 442.8


def _stale_rows() -> pd.DataFrame:
    """Two samples carrying upstream DIC/pCO2; the second lacks pH."""
    row = {
        "sample_tag": "J1-C1-N6",
        "ta_corrected_umolkg": 2163.8285,
        "ph_observed": 8.020047626852753,
        "sal": 35.1783,
        "temp_lab": 23.6,
        "temp_insitu": 29.2012,
        "pressure_insitu_dbar": 4.022,
        "dic_calculated_umol_kg": STALE_DIC,
        "dic_best_umol_kg": STALE_DIC,
        "dic_best_source": "dic_calculated_umol_kg",
        "pco2_calc_uatm": STALE_PCO2,
        "pco2_best_uatm": STALE_PCO2,
        "pco2_best_source": "pco2_calc_uatm",
    }
    df = pd.DataFrame([row, row])
    df.loc[1, "ph_observed"] = float("nan")
    return df


def test_recomputed_dic_matches_species_sum() -> None:
    res = cc.compute(_stale_rows())
    row = res.df.iloc[0]
    species = row["co2aq_calc_umol_kg"] + row["hco3_calc_umol_kg"] + row["co3_calc_umol_kg"]
    assert row["dic_calculated_umol_kg"] == pytest.approx(species, abs=0.01)
    assert row["dic_best_umol_kg"] == pytest.approx(species, abs=0.01)
    assert row["dic_best_source"] == "dic_calculated_umol_kg"
    assert row["dic"] == pytest.approx(species, abs=0.01)


def test_recomputed_pco2_becomes_best() -> None:
    row = cc.compute(_stale_rows()).df.iloc[0]
    assert row["pco2_best_uatm"] == pytest.approx(row["pco2_calc_uatm"])
    assert row["pco2_best_uatm"] != pytest.approx(STALE_PCO2)
    assert row["pco2_best_source"] == "pco2_calc_uatm"


def test_rows_not_recomputed_keep_their_chemistry() -> None:
    row = cc.compute(_stale_rows()).df.iloc[1]
    assert row["dic_calculated_umol_kg"] == STALE_DIC
    assert row["dic_best_umol_kg"] == STALE_DIC
    assert row["pco2_best_uatm"] == STALE_PCO2


def test_pipeline_with_carbonate_calc_passes_dic_audit(tmp_path: Path) -> None:
    """The example workbook must not fail the strict audit once recomputed."""
    cfg_dir = tmp_path / "cfg"
    cfg_dir.mkdir()
    shutil.copy(REPO_ROOT / "configs" / "crm_certified_values.yaml", cfg_dir)
    (cfg_dir / "08_stage4.yaml").write_text("carbonate_calc:\n  enabled: true\n")
    out_root = tmp_path / "out"
    result = run_pipeline(EXAMPLE_XLSX, out_root, cfg_dir, runs_dir=out_root / "runs" / "t", log=lambda _: None)

    df = pd.read_csv(result["final"])
    samples = df[df["row_role"] == "SAMPLE"]
    assert samples["carbonate_calc_internal"].eq(True).all()
    assert not samples["flag_dic_species_audit_strict"].astype(bool).any()
