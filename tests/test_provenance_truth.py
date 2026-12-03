"""Carbonate provenance says what the calculation that ran actually used (#16).

The internal PyCO2SYS calculation stamps ``carbonate_constants`` and
``carbonate_ph_scale`` from the option codes it passes to the solver, and
Stage 4's unknown-solver and unknown-input-pair flags reflect the provenance a
row carries after that calculation.
"""

from __future__ import annotations

import importlib.util
import warnings
from pathlib import Path

import pandas as pd
import pytest

pytest.importorskip("PyCO2SYS")

from roap import carbonate_calc as cc
from roap import stage4
from roap.stage_config import load_stage_config

REPO_ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("golden_baseline", REPO_ROOT / "tools" / "golden_baseline.py")
gb = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gb)

STAGE3_OUTPUT = gb.GOLDEN_DIR / "oa_stage3_outputs" / "data" / "enhanced.csv"

DEFAULT_CONSTANTS = "Lueker2000;KSO4_Dickson1990;B_Lee2010;KF_PerezFraga1987"


def _row() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "ta_corrected_umolkg": [2173.6],
            "ph_best": [8.02],
            "salinity": [35.18],
            "temperature_measurement_c": [23.6],
            "temperature_insitu_c": [29.2],
        }
    )


def _stamps(settings=None) -> tuple[str, str]:
    out = cc.compute(_row(), settings).df
    return out.loc[0, "carbonate_constants"], out.loc[0, "carbonate_ph_scale"]


def _stage3() -> pd.DataFrame:
    return pd.read_csv(STAGE3_OUTPUT)


def _stage4(df: pd.DataFrame, config=None, carbonate_calc: bool = False) -> pd.DataFrame:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        result = stage4.run(
            df, config or load_stage_config("stage4"), source="in.csv", carbonate_calc=carbonate_calc
        )
    return result.data["data/analysis_ready.csv"]


# =============================================================================
# Bug 1: constants and pH scale follow the solver options
# =============================================================================


def test_default_options_keep_todays_strings() -> None:
    assert _stamps() == (DEFAULT_CONSTANTS, "total")


@pytest.mark.parametrize(
    ("settings", "constants"),
    [
        ({"opt_k_bisulfate": 2}, "Lueker2000;KSO4_Khoo1977;B_Lee2010;KF_PerezFraga1987"),
        ({"opt_total_borate": 1}, "Lueker2000;KSO4_Dickson1990;B_Uppstrom1974;KF_PerezFraga1987"),
        ({"opt_k_fluoride": 1}, "Lueker2000;KSO4_Dickson1990;B_Lee2010;KF_DicksonRiley1979"),
        # Codes not verified against PyCO2SYS are written as the literal setting.
        ({"opt_k_carbonic": 4}, "opt_k_carbonic=4;KSO4_Dickson1990;B_Lee2010;KF_PerezFraga1987"),
        ({"opt_k_bisulfate": 3}, "Lueker2000;opt_k_bisulfate=3;B_Lee2010;KF_PerezFraga1987"),
        ({"opt_total_borate": 3}, "Lueker2000;KSO4_Dickson1990;opt_total_borate=3;KF_PerezFraga1987"),
    ],
)
def test_constants_follow_the_solver_options(settings, constants) -> None:
    assert _stamps(settings)[0] == constants


@pytest.mark.parametrize(("code", "scale"), [(1, "total"), (2, "seawater"), (3, "free"), (4, "nbs")])
def test_ph_scale_follows_the_solver_option(code, scale) -> None:
    assert _stamps({"opt_pH_scale": code})[1] == scale


def test_stage4_config_override_is_stamped_truthfully(tmp_path: Path) -> None:
    cfg_path = tmp_path / "08_stage4.yaml"
    cfg_path.write_text("carbonate_calc:\n  enabled: true\n  opt_k_carbonic: 4\n  opt_pH_scale: 3\n")
    out = _stage4(_stage3(), load_stage_config("stage4", cfg_path))
    computed = out[out["carbonate_calc_internal"].astype("string").str.upper().eq("TRUE")]
    assert not computed.empty
    assert set(computed["carbonate_constants"]) == {"opt_k_carbonic=4;KSO4_Dickson1990;B_Lee2010;KF_PerezFraga1987"}
    assert set(computed["carbonate_ph_scale"]) == {"free"}


# =============================================================================
# Bug 2: unknown-solver and unknown-input-pair flags after the calculation
# =============================================================================



def _blank(col: str, row: int = 0) -> pd.DataFrame:
    df = _stage3()
    df[col] = df[col].astype(object)
    df.loc[row, col] = ""
    return df


@pytest.mark.parametrize(
    ("col", "flag", "reason"),
    [
        ("carbonate_solver", "flag_solver_unknown", "unknown_solver"),
        ("carbon_input_pair_used", "flag_carbon_input_pair_unknown", "unknown_input_pair"),
    ],
)
def test_recomputed_row_is_not_failed_for_provenance_it_now_has(col, flag, reason) -> None:
    out = _stage4(_blank(col), carbonate_calc=True)
    assert str(out.loc[0, "carbonate_calc_internal"]).upper() == "TRUE"
    assert isinstance(out.loc[0, col], str) and out.loc[0, col].strip()
    assert not bool(out.loc[0, flag])
    assert reason not in str(out.loc[0, "analysis_audit_reason_codes"]).split(";")


@pytest.mark.parametrize(
    ("col", "reason"),
    [("carbonate_solver", "unknown_solver"), ("carbon_input_pair_used", "unknown_input_pair")],
)
def test_blank_provenance_without_the_calculation_still_fails(col, reason) -> None:
    out = _stage4(_blank(col))
    assert out.loc[0, "analysis_audit_status"] == "FAIL"
    assert reason in str(out.loc[0, "analysis_audit_reason_fail"]).split(";")
