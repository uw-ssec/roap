"""Stage 4 QC-flag export: Frontiers 2021 Table 2 flags and the -999 sentinel (#16).

``build_qc_flag_export`` turns the audited Stage 4 frame into the submission
file ``data/analysis_ready_export.csv``: Sample rows only, a fixed column list,
an integer ``<column>_qc_flag`` after every measured and calculated parameter,
and ``-999`` in place of every missing value. It does no I/O and reads no
config; ``analysis_ready.csv`` and the PASS/REVIEW/FAIL verdicts are unchanged.

Flags (Frontiers 2021 Table 2), highest precedence first:

- 9: the value is missing (blank, text that does not parse as a number, or
  already -999).
- 4: a check that makes the row FAIL today fired on this parameter.
- 3: a check that makes the row REVIEW today fired on this parameter.
- Base: a measured parameter is 2 when Stage 4's range check ran on its column
  in this run, else 1 (not evaluated); a calculated parameter is 0.

Flag 6 (median of replicates) is not produced. ``FLAG_RULES`` is the one table
that ties today's QC signals to parameters; ``NOT_MAPPED`` lists the verdict
signals that deliberately change no parameter flag (they stay visible in
``analysis_audit_status`` and ``analysis_audit_reason_codes``).

Known limits: measured DIC that a workbook supplies lands in the calculated DIC
column (#114), so it is flagged 0; with the Stage 4 carbonate calculation on,
Stage 3's consistency flags were computed on the imported values, not the
recomputed ones; a failed TA CRM batch or pH-standard check does not change
Sample flags.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Tuple

import pandas as pd

from . import row_roles

__all__ = [
    "CALCULATED_PARAMETERS",
    "EXPORT_COLUMNS",
    "FLAG_RULES",
    "FlagRule",
    "MEASURED_PARAMETERS",
    "MISSING",
    "NOT_MAPPED",
    "RANGE_SIGNAL",
    "build_qc_flag_export",
]

MISSING = -999
_MISSING_TEXT = str(MISSING)
FLAG_SUFFIX = "_qc_flag"
# Same date format as the Stage data writer (stage_result._data_csv_bytes).
_DATE_FORMAT = "%Y-%m-%dT%H:%M:%SZ"

IDENTITY_COLUMNS: Tuple[str, ...] = (
    "record_id",
    "sample_id",
    "cruise_id",
    "transect_id",
    "station_id",
    "replicate_id",
    "sample_date",
)
POSITION_COLUMNS: Tuple[str, ...] = ("latitude_deg", "longitude_deg", "depth_m", "pressure_output_dbar")
MEASURED_PARAMETERS: Tuple[str, ...] = (
    "salinity",
    "temperature_insitu_c",
    "ta_best_umolkg",
    "ph_best",
    "oxygen_umol_l",
    "nitrate_nitrite_umol_l",
    "phosphate_umol_l",
    "silicate_umol_l",
    "nitrate_nitrite_umol_kg",
    "phosphate_umol_kg",
    "silicate_umol_kg",
    "chlorophyll",
)
CALCULATED_PARAMETERS: Tuple[str, ...] = (
    "ph_co2sys",
    "dic_best_umol_kg",
    "pco2_best_uatm",
    "co2aq_calc_umol_kg",
    "hco3_calc_umol_kg",
    "co3_calc_umol_kg",
    "omega_calcite_calc",
    "omega_aragonite_calc",
    "revelle_factor_calc",
)
# Context columns without a flag, written after the parameter they describe.
_CONTEXT_AFTER: Dict[str, Tuple[str, ...]] = {
    "ta_best_umolkg": ("ta_best_source",),
    "ph_best": ("ph_best_source", "ph_best_scale_norm", "temperature_measurement_c"),
}
PROVENANCE_COLUMNS: Tuple[str, ...] = (
    "carbonate_solver",
    "carbon_input_pair_used",
    "carbonate_constants",
    "carbonate_ph_scale",
    "carbonate_output_temperature",
)
VERDICT_COLUMNS: Tuple[str, ...] = ("analysis_audit_status", "analysis_audit_reason_codes")

_NUMERIC_COLUMNS = frozenset(POSITION_COLUMNS + MEASURED_PARAMETERS + CALCULATED_PARAMETERS) | {
    "temperature_measurement_c"
}


def _export_columns() -> Tuple[str, ...]:
    cols = list(IDENTITY_COLUMNS + POSITION_COLUMNS)
    for param in MEASURED_PARAMETERS + CALCULATED_PARAMETERS:
        cols += [param, param + FLAG_SUFFIX, *_CONTEXT_AFTER.get(param, ())]
    return tuple(cols + list(PROVENANCE_COLUMNS + VERDICT_COLUMNS))


EXPORT_COLUMNS: Tuple[str, ...] = _export_columns()


# =============================================================================
# The mapping from today's QC signals to parameter flags
# =============================================================================


@dataclass(frozen=True)
class FlagRule:
    """When ``signal`` is True on a row, ``parameters`` get at least ``flag``."""

    signal: str
    parameters: Tuple[str, ...]
    flag: int


# Stage 4's range check (below min or above max, per variable): it flags the
# column the check used, taken from the range_flags_long table rather than from
# a frame column. A non-numeric hit is a missing value and gets 9 instead.
RANGE_SIGNAL = "flag_audit_range_issue"

_PH = ("ph_best", "ph_co2sys")
_DIC_GROUP = ("dic_best_umol_kg", "co2aq_calc_umol_kg", "hco3_calc_umol_kg", "co3_calc_umol_kg")

FLAG_RULES: Tuple[FlagRule, ...] = (
    # REVIEW today -> 3 (questionable)
    FlagRule(RANGE_SIGNAL, ("<range-checked column>",), 3),
    FlagRule("flag_ph_best_missing_scale_context", ("ph_best",), 3),
    FlagRule("flag_ph_co2sys_missing_scale_context", ("ph_co2sys",), 3),
    FlagRule("flag_ph_diag_mismatch", _PH, 3),
    FlagRule("flag_dic_unit_missing", _DIC_GROUP, 3),
    FlagRule("flag_dic_species_unit_missing_audit", _DIC_GROUP, 3),
    # FAIL today -> 4 (known bad)
    FlagRule("flag_ph_best_scale_unexpected", ("ph_best",), 4),
    FlagRule("flag_ph_co2sys_scale_unexpected", ("ph_co2sys",), 4),
    FlagRule("flag_ph_scale_mismatch", _PH, 4),
    FlagRule("flag_ph_diag_mismatch_strict", _PH, 4),
    FlagRule("flag_ph_diag_mismatch_robust", _PH, 4),
    FlagRule("flag_dic_nonpositive", ("dic_best_umol_kg",), 4),
    FlagRule("flag_dic_species_nonpositive_dic_audit", ("dic_best_umol_kg",), 4),
    FlagRule("flag_co2aq_negative", ("co2aq_calc_umol_kg",), 4),
    FlagRule("flag_dic_species_negative_co2aq_audit", ("co2aq_calc_umol_kg",), 4),
    FlagRule("flag_hco3_negative", ("hco3_calc_umol_kg",), 4),
    FlagRule("flag_dic_species_negative_hco3_audit", ("hco3_calc_umol_kg",), 4),
    FlagRule("flag_co3_negative", ("co3_calc_umol_kg",), 4),
    FlagRule("flag_dic_species_negative_co3_audit", ("co3_calc_umol_kg",), 4),
    FlagRule("flag_dic_unit_mismatch", _DIC_GROUP, 4),
    FlagRule("flag_dic_inconsistent", _DIC_GROUP, 4),
    FlagRule("flag_dic_inconsistent_robust", _DIC_GROUP, 4),
    FlagRule("flag_dic_species_audit_strict", _DIC_GROUP, 4),
    FlagRule("flag_dic_species_unit_mismatch_audit", _DIC_GROUP, 4),
)

# Signals that feed the Stage 4 verdict but deliberately set no parameter flag.
NOT_MAPPED: Dict[str, str] = {
    "flag_audit_missing_key": "row identity, not a parameter",
    "flag_audit_required_analysis_missing": "the value is missing, so its flag is already 9",
    "flag_audit_duplicate_complete_key": "duplicate row, not a parameter",
    "flag_stage2_replicate_conflict_carried": "replicate conflict or replicate SD exceeded",
    "flag_solver_unknown": "calculation provenance, not a value",
    "flag_carbon_input_pair_unknown": "calculation provenance, not a value",
    "flag_carbonate_constants_unknown": "calculation provenance, not a value",
    "flag_carbonate_ph_scale_unknown": "calculation provenance, not a value",
    "flag_carbonate_output_temperature_unknown": "calculation provenance, not a value",
    "flag_dic_species_audit_not_run": "the DIC audit did not run",
    "flag_dic_species_values_missing_audit": "DIC audit values missing",
}


# =============================================================================
# The export
# =============================================================================


def _truthy(df: pd.DataFrame, name: str) -> pd.Series:
    """Return a signal column as bool; absent, missing and unknown text are False."""
    if name not in df.columns:
        return pd.Series(False, index=df.index)
    series = df[name]
    if pd.api.types.is_bool_dtype(series):
        return series.fillna(False).astype(bool)
    text = series.astype("string").str.strip().str.upper()
    return text.isin({"TRUE", "T", "YES", "Y", "1", "ON"}).fillna(False).astype(bool)


def _numeric(df: pd.DataFrame, name: str) -> pd.Series:
    if name not in df.columns:
        return pd.Series(float("nan"), index=df.index)
    values = pd.to_numeric(df[name], errors="coerce")
    # A value already at the sentinel (a workbook that used the standard's
    # -999) is missing too, so it is written as -999 with flag 9.
    return values.where(values != MISSING)


def _numeric_out(values: pd.Series) -> pd.Series:
    # Object dtype so a missing value is written as -999, not -999.0, while
    # present values keep the float text the Stage data writer uses.
    return values.astype(object).where(values.notna(), MISSING)


def _text_out(df: pd.DataFrame, name: str) -> pd.Series:
    if name not in df.columns:
        return pd.Series(_MISSING_TEXT, index=df.index, dtype=object)
    text = df[name].astype("string").str.strip()
    return text.where(text.notna() & text.ne(""), _MISSING_TEXT).astype(object)


def _date_out(df: pd.DataFrame, name: str) -> pd.Series:
    if name not in df.columns:
        return pd.Series(_MISSING_TEXT, index=df.index, dtype=object)
    dates = pd.to_datetime(df[name], errors="coerce", utc=True)
    return dates.dt.strftime(_DATE_FORMAT).where(dates.notna(), _MISSING_TEXT).astype(object)


def _range_checked_columns(range_summary: pd.DataFrame) -> set:
    if range_summary is None or range_summary.empty or "column_used" not in range_summary.columns:
        return set()
    return set(range_summary["column_used"].astype(str))


def _range_hits(range_flags: pd.DataFrame, index: pd.Index) -> Dict[str, pd.Series]:
    """Per column, the rows where a below-min or above-max range check fired."""
    hits: Dict[str, pd.Series] = {}
    if range_flags is None or range_flags.empty:
        return hits
    fired = range_flags.loc[range_flags["flag"].isin(["below_min", "above_max"])]
    for col, rows in fired.groupby("column_used")["row_index"]:
        hits[str(col)] = pd.Series(index.isin(rows), index=index)
    return hits


def build_qc_flag_export(
    df: pd.DataFrame,
    range_summary: pd.DataFrame,
    range_flags: pd.DataFrame,
) -> pd.DataFrame:
    """Build the Stage 4 QC-flag export from the audited Stage 4 frame.

    ``df`` is the frame after ``stage4.add_readiness_status``; ``range_summary``
    and ``range_flags`` are Stage 4's range-check tables for the same run
    (empty when range checks were off). Returns Sample rows only, with
    ``EXPORT_COLUMNS`` in order, no missing cell and ``-999`` for every
    missing value. ``df`` is not changed.
    """
    frame = df.loc[row_roles.is_sample(df)]
    checked = _range_checked_columns(range_summary)
    hits = _range_hits(range_flags, frame.index)

    raised: Dict[str, Dict[int, pd.Series]] = {}
    for rule in FLAG_RULES:
        targets = rule.parameters
        if rule.signal == RANGE_SIGNAL:
            targets = tuple(col for col in hits if col in MEASURED_PARAMETERS + CALCULATED_PARAMETERS)
        for param in targets:
            fired = hits[param] if rule.signal == RANGE_SIGNAL else _truthy(frame, rule.signal)
            by_flag = raised.setdefault(param, {})
            by_flag[rule.flag] = by_flag.get(rule.flag, pd.Series(False, index=frame.index)) | fired

    out: Dict[str, pd.Series] = {}
    for col in EXPORT_COLUMNS:
        if col.endswith(FLAG_SUFFIX):
            param = col[: -len(FLAG_SUFFIX)]
            values = _numeric(frame, param)
            if param in CALCULATED_PARAMETERS:
                base = 0
            else:
                base = 2 if param in checked else 1
            flag = pd.Series(base, index=frame.index, dtype="int64")
            for level in (3, 4):
                flag[raised.get(param, {}).get(level, pd.Series(False, index=frame.index))] = level
            flag[values.isna()] = 9
            out[col] = flag
        elif col in _NUMERIC_COLUMNS:
            out[col] = _numeric_out(_numeric(frame, col))
        elif col == "sample_date":
            out[col] = _date_out(frame, col)
        else:
            out[col] = _text_out(frame, col)

    return pd.DataFrame(out, index=frame.index).reset_index(drop=True)
