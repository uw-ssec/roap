"""Frontiers 2021 Table 2 flags in the Stage 4 QC-flag export (#16)."""

from __future__ import annotations

import inspect
import re

import pandas as pd
import pytest

from roap import qc_flag_export as qfe
from roap import stage3, stage4

ALLOWED_FLAGS = {0, 1, 2, 3, 4, 9}
DIC_GROUP = ["dic_best_umol_kg", "co2aq_calc_umol_kg", "hco3_calc_umol_kg", "co3_calc_umol_kg"]

EXPECTED_COLUMNS = [
    "record_id", "sample_id", "cruise_id", "transect_id", "station_id", "replicate_id", "sample_date",
    "latitude_deg", "longitude_deg", "depth_m", "pressure_output_dbar",
    "salinity", "salinity_qc_flag",
    "temperature_insitu_c", "temperature_insitu_c_qc_flag",
    "ta_best_umolkg", "ta_best_umolkg_qc_flag", "ta_best_source",
    "ph_best", "ph_best_qc_flag", "ph_best_source", "ph_best_scale_norm", "temperature_measurement_c",
    "oxygen_umol_l", "oxygen_umol_l_qc_flag",
    "nitrate_nitrite_umol_l", "nitrate_nitrite_umol_l_qc_flag",
    "phosphate_umol_l", "phosphate_umol_l_qc_flag",
    "silicate_umol_l", "silicate_umol_l_qc_flag",
    "nitrate_nitrite_umol_kg", "nitrate_nitrite_umol_kg_qc_flag",
    "phosphate_umol_kg", "phosphate_umol_kg_qc_flag",
    "silicate_umol_kg", "silicate_umol_kg_qc_flag",
    "chlorophyll", "chlorophyll_qc_flag",
    "ph_co2sys", "ph_co2sys_qc_flag",
    "dic_best_umol_kg", "dic_best_umol_kg_qc_flag",
    "pco2_best_uatm", "pco2_best_uatm_qc_flag",
    "co2aq_calc_umol_kg", "co2aq_calc_umol_kg_qc_flag",
    "hco3_calc_umol_kg", "hco3_calc_umol_kg_qc_flag",
    "co3_calc_umol_kg", "co3_calc_umol_kg_qc_flag",
    "omega_calcite_calc", "omega_calcite_calc_qc_flag",
    "omega_aragonite_calc", "omega_aragonite_calc_qc_flag",
    "revelle_factor_calc", "revelle_factor_calc_qc_flag",
    "carbonate_solver", "carbon_input_pair_used", "carbonate_constants", "carbonate_ph_scale",
    "carbonate_output_temperature",
    "analysis_audit_status", "analysis_audit_reason_codes",
]

# The Stage 4 range checks that ran in a typical run: every checked column.
CHECKED = pd.DataFrame(
    {
        "column_used": [
            "salinity", "temperature_insitu_c", "ph_best", "ph_co2sys", "ta_best_umolkg",
            "dic_best_umol_kg", "pco2_best_uatm", "omega_aragonite_calc", "omega_calcite_calc",
        ]
    }
)
NO_HITS = pd.DataFrame()


def _frame(n: int = 1, **cols) -> pd.DataFrame:
    """A Stage 4 frame with every parameter present and nothing flagged."""
    base = {
        "row_role": ["SAMPLE"] * n,
        "sample_id": [f"S{i:03d}" for i in range(n)],
        "salinity": [33.0] * n,
        "temperature_insitu_c": [10.0] * n,
        "ta_best_umolkg": [2200.0] * n,
        "ph_best": [7.9] * n,
        "oxygen_umol_l": [250.0] * n,
        "nitrate_nitrite_umol_l": [10.0] * n,
        "phosphate_umol_l": [1.0] * n,
        "silicate_umol_l": [20.0] * n,
        "nitrate_nitrite_umol_kg": [9.8] * n,
        "phosphate_umol_kg": [0.98] * n,
        "silicate_umol_kg": [19.5] * n,
        "chlorophyll": [1.5] * n,
        "ph_co2sys": [7.9] * n,
        "dic_best_umol_kg": [2000.0] * n,
        "pco2_best_uatm": [400.0] * n,
        "co2aq_calc_umol_kg": [15.0] * n,
        "hco3_calc_umol_kg": [1850.0] * n,
        "co3_calc_umol_kg": [135.0] * n,
        "omega_calcite_calc": [3.0] * n,
        "omega_aragonite_calc": [2.0] * n,
        "revelle_factor_calc": [11.0] * n,
    }
    base.update(cols)
    return pd.DataFrame(base)


def _export(df: pd.DataFrame, summary: pd.DataFrame = CHECKED, hits: pd.DataFrame = NO_HITS) -> pd.DataFrame:
    return qfe.build_qc_flag_export(df, summary, hits)


def _hits(*rows: tuple[int, str, str]) -> pd.DataFrame:
    return pd.DataFrame(rows, columns=["row_index", "column_used", "flag"])


def test_column_order_is_fixed() -> None:
    assert list(qfe.EXPORT_COLUMNS) == EXPECTED_COLUMNS
    assert _export(_frame()).columns.tolist() == EXPECTED_COLUMNS


def test_every_column_is_written_even_when_absent_from_the_frame() -> None:
    out = _export(pd.DataFrame({"row_role": ["SAMPLE"]}), summary=pd.DataFrame())
    assert out.columns.tolist() == EXPECTED_COLUMNS
    flags = out[[c for c in out.columns if c.endswith("_qc_flag")]]
    assert (flags == 9).all().all()


def test_flags_are_integers_in_the_allowed_set() -> None:
    df = _frame(3, salinity=[33.0, None, 50.0], flag_dic_inconsistent=[False, True, False])
    out = _export(df, hits=_hits((2, "salinity", "above_max")))
    for col in [c for c in out.columns if c.endswith("_qc_flag")]:
        assert pd.api.types.is_integer_dtype(out[col]), col
        assert out[col].notna().all(), col
        assert set(out[col]) <= ALLOWED_FLAGS, col


def test_base_flags_measured_checked_unchecked_and_calculated() -> None:
    out = _export(_frame()).iloc[0]
    for col in ["salinity", "temperature_insitu_c", "ta_best_umolkg", "ph_best"]:
        assert out[f"{col}_qc_flag"] == 2, col
    for col in [
        "oxygen_umol_l", "nitrate_nitrite_umol_l", "phosphate_umol_l", "silicate_umol_l",
        "nitrate_nitrite_umol_kg", "phosphate_umol_kg", "silicate_umol_kg", "chlorophyll",
    ]:
        assert out[f"{col}_qc_flag"] == 1, col
    for col in qfe.CALCULATED_PARAMETERS:
        assert out[f"{col}_qc_flag"] == 0, col


def test_measured_value_is_1_when_the_range_check_did_not_run() -> None:
    out = _export(_frame(), summary=pd.DataFrame()).iloc[0]
    assert out["salinity_qc_flag"] == 1
    assert out["ph_best_qc_flag"] == 1


def test_temperature_is_2_only_when_its_own_column_was_range_checked() -> None:
    summary = pd.DataFrame({"column_used": ["temperature_measurement_c"]})
    out = _export(_frame(), summary=summary).iloc[0]
    assert out["temperature_insitu_c_qc_flag"] == 1


def test_missing_value_is_9_and_overrides_every_other_flag() -> None:
    df = _frame(2, ph_best=[None, "not a number"], flag_ph_scale_mismatch=[True, True])
    out = _export(df)
    assert out["ph_best_qc_flag"].tolist() == [9, 9]
    assert out["ph_best"].tolist() == [-999, -999]
    # The other pH column still carries the FAIL flag.
    assert out["ph_co2sys_qc_flag"].tolist() == [4, 4]


def test_range_check_hit_gives_3_on_that_variable_only() -> None:
    out = _export(_frame(2), hits=_hits((0, "salinity", "above_max"), (1, "dic_best_umol_kg", "below_min")))
    assert out["salinity_qc_flag"].tolist() == [3, 2]
    assert out["dic_best_umol_kg_qc_flag"].tolist() == [0, 3]
    assert out["temperature_insitu_c_qc_flag"].tolist() == [2, 2]


def test_non_numeric_range_hit_is_missing_not_3() -> None:
    df = _frame(1, salinity=["ND"])
    out = _export(df, hits=_hits((0, "salinity", "non_numeric"))).iloc[0]
    assert out["salinity_qc_flag"] == 9
    assert out["salinity"] == -999


@pytest.mark.parametrize(
    ("signal", "params", "flag"),
    [
        ("flag_ph_best_missing_scale_context", ["ph_best"], 3),
        ("flag_ph_co2sys_missing_scale_context", ["ph_co2sys"], 3),
        ("flag_ph_diag_mismatch", ["ph_best", "ph_co2sys"], 3),
        ("flag_dic_unit_missing", DIC_GROUP, 3),
        ("flag_dic_species_unit_missing_audit", DIC_GROUP, 3),
        ("flag_ph_best_scale_unexpected", ["ph_best"], 4),
        ("flag_ph_co2sys_scale_unexpected", ["ph_co2sys"], 4),
        ("flag_ph_scale_mismatch", ["ph_best", "ph_co2sys"], 4),
        ("flag_ph_diag_mismatch_strict", ["ph_best", "ph_co2sys"], 4),
        ("flag_ph_diag_mismatch_robust", ["ph_best", "ph_co2sys"], 4),
        ("flag_dic_nonpositive", ["dic_best_umol_kg"], 4),
        ("flag_dic_species_nonpositive_dic_audit", ["dic_best_umol_kg"], 4),
        ("flag_co2aq_negative", ["co2aq_calc_umol_kg"], 4),
        ("flag_dic_species_negative_co2aq_audit", ["co2aq_calc_umol_kg"], 4),
        ("flag_hco3_negative", ["hco3_calc_umol_kg"], 4),
        ("flag_dic_species_negative_hco3_audit", ["hco3_calc_umol_kg"], 4),
        ("flag_co3_negative", ["co3_calc_umol_kg"], 4),
        ("flag_dic_species_negative_co3_audit", ["co3_calc_umol_kg"], 4),
        ("flag_dic_unit_mismatch", DIC_GROUP, 4),
        ("flag_dic_inconsistent", DIC_GROUP, 4),
        ("flag_dic_inconsistent_robust", DIC_GROUP, 4),
        ("flag_dic_species_audit_strict", DIC_GROUP, 4),
        ("flag_dic_species_unit_mismatch_audit", DIC_GROUP, 4),
    ],
)
def test_each_mapped_signal_sets_its_parameters(signal, params, flag) -> None:
    clean = _export(_frame(2)).iloc[1]
    out = _export(_frame(2, **{signal: [True, False]}))
    for col in qfe.MEASURED_PARAMETERS + qfe.CALCULATED_PARAMETERS:
        expected = flag if col in params else clean[f"{col}_qc_flag"]
        assert out.loc[0, f"{col}_qc_flag"] == expected, col
        assert out.loc[1, f"{col}_qc_flag"] == clean[f"{col}_qc_flag"], col


def test_signals_written_as_text_are_read_as_booleans() -> None:
    out = _export(_frame(3, flag_dic_inconsistent=["True", "False", None]))
    assert out["dic_best_umol_kg_qc_flag"].tolist() == [4, 0, 0]


def test_fail_outranks_review_and_missing_outranks_fail() -> None:
    df = _frame(
        2,
        ph_best=[7.9, None],
        flag_ph_diag_mismatch=[True, True],
        flag_ph_diag_mismatch_strict=[True, True],
    )
    out = _export(df)
    assert out["ph_best_qc_flag"].tolist() == [4, 9]
    assert out["ph_co2sys_qc_flag"].tolist() == [4, 4]


def test_review_outranks_base() -> None:
    out = _export(_frame(1, flag_dic_unit_missing=[True]), hits=_hits((0, "salinity", "above_max"))).iloc[0]
    assert out["salinity_qc_flag"] == 3
    assert out["dic_best_umol_kg_qc_flag"] == 3


@pytest.mark.parametrize("signal", sorted(qfe.NOT_MAPPED))
def test_not_mapped_signals_change_no_parameter_flag(signal) -> None:
    clean = _export(_frame(1))
    out = _export(_frame(1, **{signal: [True]}))
    flags = [c for c in EXPECTED_COLUMNS if c.endswith("_qc_flag")]
    pd.testing.assert_frame_equal(out[flags], clean[flags])


def test_mapping_table_uses_only_export_parameters_and_valid_flags() -> None:
    params = set(qfe.MEASURED_PARAMETERS) | set(qfe.CALCULATED_PARAMETERS)
    for rule in qfe.FLAG_RULES:
        assert rule.flag in {3, 4}, rule
        if rule.signal != qfe.RANGE_SIGNAL:
            assert set(rule.parameters) <= params, rule
    mapped = {rule.signal for rule in qfe.FLAG_RULES}
    assert not mapped & set(qfe.NOT_MAPPED)


# --- Completeness guard ------------------------------------------------------
#
# Every flag that feeds ``severe`` or ``review`` in Stage 4's readiness status
# must be in the mapping table or in the explicit not-mapped list, so a new
# audit flag cannot be ignored by the export without someone deciding so.


def _assignment(source: str, name: str) -> str:
    """The text of ``out["name"] = ...`` up to the next statement at that indent."""
    match = re.search(rf'^([ \t]*)out\["{re.escape(name)}"\] = (.*?)(?=^\1\S)', source, re.S | re.M)
    return match.group(2) if match else ""


def _block(source: str, name: str) -> str:
    match = re.search(rf"^\s*{name} = \((.*?)^\s*\)", source, re.S | re.M)
    assert match, f"{name} block not found in add_readiness_status"
    return match.group(1)


def _names(text: str) -> list[str]:
    return re.findall(r'(?:out\[|_bcol\(out, |_get_flag\()"(flag_\w+)"', text)


def _verdict_leaf_signals() -> set[str]:
    readiness = inspect.getsource(stage4.add_readiness_status)
    stage3_src = inspect.getsource(stage3)
    pending = _names(_block(readiness, "severe")) + _names(_block(readiness, "review"))
    leaves: set[str] = set()
    seen: set[str] = set()
    while pending:
        name = pending.pop()
        if name in seen:
            continue
        seen.add(name)
        sources: list[str] = []
        if name.startswith("flag_audit_"):
            # A Stage 4 audit copy: follow it to the column it reads.
            sources = [n for n in _names(_assignment(readiness, name)) if n != name]
        elif name.startswith("flag_any_"):
            # A Stage 3 rollup: follow it to its members.
            sources = [n for n in _names(_assignment(stage3_src, name)) if n != name]
        if sources:
            pending.extend(sources)
        else:
            leaves.add(name)
    return leaves


def test_guard_resolves_the_known_rollups() -> None:
    leaves = _verdict_leaf_signals()
    assert "flag_any_carbonate_issue" not in leaves
    assert "flag_any_negative_species" not in leaves
    assert {"flag_dic_inconsistent", "flag_hco3_negative", "flag_dic_species_audit_strict"} <= leaves
    assert "flag_audit_range_issue" in leaves


def test_every_verdict_signal_is_mapped_or_explicitly_not_mapped() -> None:
    covered = {rule.signal for rule in qfe.FLAG_RULES} | set(qfe.NOT_MAPPED)
    missing = sorted(_verdict_leaf_signals() - covered)
    assert not missing, f"Stage 4 verdict signals with no QC-flag decision: {missing}"


# --- A value already at the -999 sentinel is missing ------------------------


def test_unchecked_measured_value_at_minus_999_is_9() -> None:
    out = _export(_frame(1, oxygen_umol_l=[-999.0])).iloc[0]
    assert out["oxygen_umol_l_qc_flag"] == 9
    assert out["oxygen_umol_l"] == -999


def test_range_checked_value_at_minus_999_is_9_even_with_a_range_hit() -> None:
    out = _export(_frame(1, salinity=[-999]), hits=_hits((0, "salinity", "below_min"))).iloc[0]
    assert out["salinity_qc_flag"] == 9
    assert out["salinity"] == -999


def test_calculated_value_at_minus_999_is_9_even_with_a_fail_signal() -> None:
    out = _export(_frame(1, dic_best_umol_kg=["-999"], flag_dic_inconsistent=[True])).iloc[0]
    assert out["dic_best_umol_kg_qc_flag"] == 9
    assert out["dic_best_umol_kg"] == -999
    assert out["co2aq_calc_umol_kg_qc_flag"] == 4


def test_unflagged_numeric_columns_at_minus_999_are_written_as_missing() -> None:
    out = _export(_frame(1, depth_m=[-999.0], temperature_measurement_c=[-999.0])).iloc[0]
    assert out["depth_m"] == -999 and type(out["depth_m"]) is int
    assert out["temperature_measurement_c"] == -999 and type(out["temperature_measurement_c"]) is int
