"""Stage 1B: best available analysis fields, provenance and analysis gates.

:func:`run` is the Stage's entry point. It takes Stage 1A's ``staged.csv``
and the Stage 1B config and returns a
:class:`~roap.stage_result.StageResult`; it does no disk IO. It builds the
best available TA, pH, pCO2 and DIC fields from the config's precedence
lists, marks the Sample rows from their Row role, attaches the provenance
later Stages need, and adds unit, scale, presence and Range policy flags
and the QC and strict analysis gates. Most other functions in this
module are the parts ``run`` is built from.

Stage 1B prepares analysis inputs. It does not run PyCO2SYS and therefore does
not invent carbonate solver provenance. Existing solver metadata is preserved
when present, and missing solver metadata remains missing unless the user
explicitly supplies a real default in configuration.
"""

from __future__ import annotations

import sys
from dataclasses import asdict
from typing import TYPE_CHECKING, Any, Dict, List, Optional

import pandas as pd

from . import row_roles
from .common import (
    build_flag_summary,
    coalesce_numeric_series,
    coalesce_string_series,
    coerce_datetime,
    coerce_numeric,
    empty_float_series,
    empty_string_series,
    existing_columns,
    first_existing,
    make_missingness_table,
    md_table_from_df,
    percent_missing,
    safe_str_series,
    safe_upper,
    utc_stamp,
    value_counts_frame,
)
from .policy import RangePolicy
from .schema import normalize_ph_scale, normalize_ta_units
from .stage_result import StageResult, json_text, package_versions

if TYPE_CHECKING:
    from .stage_config import StageConfig

__all__ = [
    "NOTEBOOK",
    "STAGE1B_DEFAULTS",
    "build_numeric_candidates_for_stage1b",
    "add_status_normalizations",
    "add_best_analysis_fields",
    "add_provenance_fields",
    "validate_ta_units",
    "add_scale_flags",
    "add_presence_flags",
    "add_analysis_range_flags",
    "analysis_ready_subset",
    "provenance_counts_table",
    "run",
]

NOTEBOOK = "05_stage1b"


# =============================================================================
# Stage 1B config defaults
# =============================================================================

STAGE1B_DEFAULTS: Dict[str, Any] = {
    # Fresh QC corrected values are intentionally preferred over previous
    # Stage 1B best fields. Previous best fields are kept last only to support
    # deliberate reruns from an already processed file.
    "ta_precedence": [
        "ta_corrected_umolkg",
        "ta_corrected",
        "ta_umol_kg",
        "ta_umolkg",
        "ta",
        "TA",
        "ta_best_umolkg",
    ],
    # ph_after_phstd_qc is created inside add_best_analysis_fields. It carries
    # either true pH standard corrected pH or the original pH fallback from the
    # QC module, with row level source status preserved separately.
    "ph_precedence": [
        "ph_after_phstd_qc",
        "ph_corrected_from_phstd",
        "pH_corrected_from_std",
        "ph_observed",
        "pH_lab",
        "ph_lab",
        "pH",
        "ph",
        "ph_best",
    ],
    # Calculated pH remains separate from observed pH.
    "ph_co2sys_candidates": [
        "ph_calculated",
        "ph_co2sys",
        "pH_calc",
        "ph_calc",
    ],
    "pco2_precedence": [
        "pco2_calc_uatm",
        "pco2_uatm",
        "pCO2",
        "pco2",
        "pco2_best_uatm",
    ],
    "dic_precedence": [
        "dic_calculated_umol_kg",
        "dic_measured_umol_kg",
        "dic_umol_kg",
        "dic_umolkg",
        "dic_calc",
        "DIC",
        "dic",
        "dic_best_umol_kg",
    ],
    "status_candidates": {
        "ta_qc_status": ["ta_qc_status", "TA_qc_status", "ta_status"],
        "ph_qc_status": ["ph_qc_status", "pH_qc_status", "ph_status"],
        "phstd_status": ["phstd_status", "pHstd_status", "ph_std_status"],
    },
    "ta_unit_candidates": [
        "ta_units_normalized",
        "ta_units",
        "ta_units_raw",
        "ta_unit",
        "TA_unit",
        "ta_corrected_unit",
        "ta_corrected_units",
    ],
    "ph_scale_observed_candidates": [
        "ph_scale_observed_normalized",
        "ph_scale_observed",
        "ph_scale_observed_raw",
        "pH_scale_observed",
        "ph_scale",
        "pH_scale",
    ],
    "ph_scale_calculated_candidates": [
        "ph_scale_calculated_normalized",
        "ph_scale_calculated",
        "ph_scale_calculated_raw",
        "ph_scale_calc",
        "pH_scale_calc",
        "ph_calc_scale",
        "pH_calc_scale",
    ],
    "analysis_policy": {
        # Conservative default: TA QC status is required. pH QC status is not
        # required by default because pH QC may be represented by phstd_status
        # and row level pH fallback provenance.
        "missing_qc_status_blocks_analysis": True,
        "required_qc_status_norm_columns": [
            "ta_qc_status_norm",
        ],
        # Status values allowed to pass the QC gate. Blank or missing values
        # are handled separately by missing_qc_status_blocks_analysis.
        "allowed_qc_status_for_analysis": [
            "PASS",
            "OK",
            "NO_ADJUST",
            "ADJUST",
        ],
        # If True, rows whose pH best value was truly pH standard corrected are
        # blocked when phstd_status is FAIL. Original pH fallback rows are not
        # treated as corrected pH.
        "phstd_fail_blocks_corrected_ph": False,
        "corrected_ph_status_source_names": [
            "phstd_corrected",
        ],
        # Kept for backward compatibility with older configs and reports.
        "corrected_ph_source_names": [
            "ph_corrected_from_phstd",
            "pH_corrected_from_std",
        ],
        # If True, require pressure_output_dbar for strict gate.
        "require_pressure_for_strict": False,
        # If True, using temperature_measurement_c as calc temperature blocks
        # strict analysis. Default False because some datasets may intentionally
        # use measurement temperature before later carbonate processing.
        "measurement_temperature_blocks_strict": False,
        "accepted_ph_scale_observed": ["total"],
    },
    "provenance_defaults": {
        # FIX 5-C: Use None instead of pd.NA here — see FIX 2-A in schema.py.
        # pd.NA is not JSON-serialisable; write_manifest() silently converts it
        # to the string "<NA>" which then appears as a real provenance value
        # when manifests are read back. None serialises cleanly to JSON null.
        # add_provenance_fields() converts None → pd.NA when writing to DataFrame
        # columns so column dtype is preserved.
        "carbonate_solver": None,
        "carbon_input_pair_used": None,
        "preferred_ta_for_analysis": "ta_best_umolkg",
        "preferred_ph_for_analysis": "ph_best",
        "preferred_pco2_for_analysis": "pco2_best_uatm",
        "preferred_dic_for_analysis": "dic_best_umol_kg",
    },
    "variable_roles": {
        "ta_role": "measured",
        "ph_observed_role": "measured",
        "ph_calculated_role": "derived",
        "pco2_role": "derived",
        "dic_role": "derived",
        "oxygen_role": "measured",
        "nitrate_nitrite_role": "measured",
        "phosphate_role": "measured",
        "silicate_role": "measured",
        "chlorophyll_role": "measured",
    },
}


# =============================================================================
# Internal helpers
# =============================================================================


def _has_value(s: pd.Series) -> pd.Series:
    """Return True where a Series has a non missing and non blank value.

    FIX 1-A (stage1b.py copy): Use text.notna() instead of s.notna() in the
    string branch — consistent with the fix applied to common.has_value_series.
    """
    if pd.api.types.is_string_dtype(s) or s.dtype == object:
        text = s.astype("string").str.strip()
        return text.notna() & text.ne("")
    return s.notna()


def _scalar_default_has_value(value: Any) -> bool:
    """Return True when a scalar config default is usable for filling blanks."""
    if value is None or value is pd.NA:
        return False

    try:
        return not bool(pd.isna(value))
    except (TypeError, ValueError):
        return True


def _bool_series(df: pd.DataFrame, col: str, default: bool = False) -> pd.Series:
    """Return a clean bool Series from a possibly absent or nullable column."""
    if col not in df.columns:
        return pd.Series(default, index=df.index, dtype=bool)

    s = df[col]
    if str(s.dtype) == "boolean":
        return s.fillna(default).astype(bool)
    if s.dtype == bool:
        return s.fillna(default)

    text = s.astype("string").str.strip().str.upper()
    true_values = {"TRUE", "T", "YES", "Y", "1"}
    false_values = {"FALSE", "F", "NO", "N", "0", "", "NONE", "NULL", "<NA>", "NAN"}
    parsed = text.map(
        lambda value: (
            True
            if value in true_values
            else False
            if value in false_values
            else default
        )
    )
    return parsed.astype(bool)


def _range_flags(
    series: pd.Series,
    low: float,
    high: float,
) -> tuple[pd.Series, pd.Series, pd.Series]:
    """Return missing, non numeric, and out of range flags."""
    text = series.astype("string").str.strip()
    missing = (series.isna() | text.isna() | text.eq("")).astype("boolean")

    num = pd.to_numeric(series, errors="coerce")
    non_numeric = (~missing.fillna(False) & num.isna()).astype("boolean")
    out_of_range = (
        num.notna() & ~num.between(low, high, inclusive="both")
    ).astype("boolean")

    return missing, non_numeric, out_of_range


def _add_range_triplet(
    df: pd.DataFrame,
    value_col: str,
    missing_flag: str,
    non_numeric_flag: str,
    out_of_range_flag: str,
    low: float,
    high: float,
) -> None:
    """Add missing, non numeric, and out of range flags for one value column.

    A column absent from the dataframe is treated as not assessed, not as a
    missing value for every row. Core chemistry missingness is handled by
    flag_core_chemistry_missing.
    """
    if value_col in df.columns:
        missing, non_numeric, out_of_range = _range_flags(df[value_col], low, high)
        df[missing_flag] = missing
        df[non_numeric_flag] = non_numeric
        df[out_of_range_flag] = out_of_range
    else:
        df[missing_flag] = pd.Series(False, index=df.index, dtype="boolean")
        df[non_numeric_flag] = pd.Series(False, index=df.index, dtype="boolean")
        df[out_of_range_flag] = pd.Series(False, index=df.index, dtype="boolean")


def _status_is_allowed(
    status: pd.Series,
    allowed: set[str],
    missing_blocks: bool,
) -> pd.Series:
    """Return True where a status value is acceptable for analysis."""
    norm = safe_upper(status).replace("", pd.NA)

    if missing_blocks:
        return norm.notna() & norm.isin(allowed)

    return norm.isna() | norm.isin(allowed)


# =============================================================================
# Numeric coercion candidates
# =============================================================================


def build_numeric_candidates_for_stage1b(config: Dict[str, Any]) -> List[str]:
    """Return column names Stage 1B should pre cast to numeric."""
    out: List[str] = []

    for key in [
        "ta_precedence",
        "ph_precedence",
        "ph_co2sys_candidates",
        "pco2_precedence",
        "dic_precedence",
    ]:
        out.extend(config.get(key, []))

    out.extend(
        [
            "depth_m",
            "latitude_deg",
            "longitude_deg",
            "temperature_measurement_c",
            "temperature_insitu_c",
            "pressure_measurement_dbar",
            "pressure_output_dbar",
            "salinity",
            "oxygen_umol_l",
            "nitrate_nitrite_umol_l",
            "phosphate_umol_l",
            "silicate_umol_l",
            "chlorophyll",
            "co2aq_calc_umol_kg",
            "hco3_calc_umol_kg",
            "co3_calc_umol_kg",
            "omega_calcite_calc",
            "omega_aragonite_calc",
        ]
    )

    seen = set()
    unique: List[str] = []
    for col in out:
        if col not in seen:
            unique.append(col)
            seen.add(col)

    return unique


# =============================================================================
# QC status normalisation
# =============================================================================


def add_status_normalizations(
    df: pd.DataFrame,
    config: Dict[str, Any],
) -> Dict[str, Optional[str]]:
    """Add normalised QC status columns in place.

    If a raw status column exists, it is used to rebuild the canonical status
    and normalised status columns.

    If no raw status column exists but an existing normalised column is already
    present, preserve it instead of overwriting it with blanks. This supports
    reruns or partially processed files that already contain columns such as
    ta_qc_status_norm.
    """
    used: Dict[str, Optional[str]] = {}

    for out_col, candidates in config.get("status_candidates", {}).items():
        norm_col = f"{out_col}_norm"
        src_col = first_existing(df, candidates)
        used[out_col] = src_col

        if src_col:
            df[out_col] = safe_str_series(df[src_col]).replace("", pd.NA)
            df[norm_col] = safe_upper(df[src_col]).replace("", pd.NA)
            continue

        if norm_col in df.columns:
            df[norm_col] = safe_upper(df[norm_col]).replace("", pd.NA)

            if out_col not in df.columns:
                df[out_col] = safe_str_series(df[norm_col]).replace("", pd.NA)
            else:
                df[out_col] = safe_str_series(df[out_col]).replace("", pd.NA)

            used[out_col] = norm_col
            continue

        if out_col in df.columns:
            df[out_col] = safe_str_series(df[out_col]).replace("", pd.NA)
            df[norm_col] = safe_upper(df[out_col]).replace("", pd.NA)
            used[out_col] = out_col
            continue

        df[out_col] = empty_string_series(df.index)
        df[norm_col] = empty_string_series(df.index)

    return used


# =============================================================================
# Best source analysis fields
# =============================================================================


def add_best_analysis_fields(
    df: pd.DataFrame,
    config: Dict[str, Any],
) -> Dict[str, Any]:
    """Build best analysis fields and row level source columns in place."""
    meta: Dict[str, Any] = {}

    for col in [
        "record_id",
        "sample_id",
        "cruise_id",
        "transect_id",
        "station_id",
        "sample_type",
        "collection_mode",
        "replicate_id",
    ]:
        if col in df.columns:
            df[col] = safe_str_series(df[col]).replace("", pd.NA)

    if "sample_date" in df.columns:
        coerce_datetime(df, "sample_date", utc=True)

        if pd.api.types.is_datetime64_any_dtype(df["sample_date"]):
            sample_dt = df["sample_date"]
            if getattr(sample_dt.dt, "tz", None) is not None:
                sample_dt = sample_dt.dt.tz_convert("UTC").dt.tz_localize(None)
            df["sample_month"] = sample_dt.dt.to_period("M").astype("string")

    ta_candidates = existing_columns(df, config.get("ta_precedence", []))
    df["ta_best_umolkg"], df["ta_best_source"] = coalesce_numeric_series(df, ta_candidates)
    meta["ta_precedence_used"] = ta_candidates

    corrected_ph_col = first_existing(
        df,
        ["ph_corrected_from_phstd", "pH_corrected_from_std"],
    )

    df["ph_after_phstd_qc"] = empty_float_series(df.index)
    df["ph_after_phstd_qc_source"] = empty_string_series(df.index)

    if corrected_ph_col:
        ph_after = pd.to_numeric(df[corrected_ph_col], errors="coerce").astype("Float64")
        df["ph_after_phstd_qc"] = ph_after

        if "phstd_correction_applied" in df.columns:
            applied = _bool_series(df, "phstd_correction_applied", default=False)
        else:
            # FIX 5-A: Older files may have a corrected pH column but no
            # phstd_correction_applied flag. In that case we cannot confirm
            # which rows were truly corrected vs. which carry the original pH
            # as a fallback. This means phstd_fail_blocks_corrected_ph in
            # analysis_ready_subset() will NOT block those rows, which differs
            # from behaviour on new files that have the flag.
            # Emit a visible warning so operators know about this difference.
            print(
                "\nWARNING (stage1b.add_best_analysis_fields): "
                f"Column '{corrected_ph_col}' is present but 'phstd_correction_applied' "
                "is absent. Cannot confirm per-row pH correction status. "
                "phstd_fail_blocks_corrected_ph will not apply to these rows. "
                "Re-run the QC notebook to regenerate phstd_correction_applied.\n",
                file=sys.stderr,
            )
            applied = pd.Series(False, index=df.index, dtype=bool)

        has_ph_after = df["ph_after_phstd_qc"].notna()
        df.loc[applied & has_ph_after, "ph_after_phstd_qc_source"] = "phstd_corrected"
        df.loc[
            ~applied & has_ph_after,
            "ph_after_phstd_qc_source",
        ] = "phstd_original_fallback"

    ph_candidates = existing_columns(df, config.get("ph_precedence", []))
    df["ph_best"], df["ph_best_source"] = coalesce_numeric_series(df, ph_candidates)
    meta["ph_precedence_used"] = ph_candidates

    df["ph_best_correction_status_source"] = empty_string_series(df.index)
    if "ph_after_phstd_qc_source" in df.columns:
        from_ph_after = df["ph_best_source"].eq("ph_after_phstd_qc")
        df.loc[
            from_ph_after,
            "ph_best_correction_status_source",
        ] = df.loc[from_ph_after, "ph_after_phstd_qc_source"]

    ph_co2sys_col = first_existing(df, config.get("ph_co2sys_candidates", []))
    meta["ph_co2sys_source"] = ph_co2sys_col
    if ph_co2sys_col:
        df["ph_co2sys"] = pd.to_numeric(df[ph_co2sys_col], errors="coerce").astype("Float64")
    else:
        df["ph_co2sys"] = empty_float_series(df.index)

    pco2_candidates = existing_columns(df, config.get("pco2_precedence", []))
    df["pco2_best_uatm"], df["pco2_best_source"] = coalesce_numeric_series(df, pco2_candidates)
    meta["pco2_precedence_used"] = pco2_candidates

    dic_candidates = existing_columns(df, config.get("dic_precedence", []))
    df["dic_best_umol_kg"], df["dic_best_source"] = coalesce_numeric_series(df, dic_candidates)
    meta["dic_precedence_used"] = dic_candidates

    return meta


# =============================================================================
# Chemistry provenance and role flags
# =============================================================================


def add_provenance_fields(
    df: pd.DataFrame,
    config: Dict[str, Any],
) -> Dict[str, Any]:
    """Add unit, scale, calculation input, and role provenance in place."""
    meta: Dict[str, Any] = {}

    # Row roles are decided once at Stage QC from the Tag prefix (ADR-0006).
    df["is_sample_row"] = row_roles.is_sample(df).astype("boolean")

    ta_units_cols = existing_columns(df, config.get("ta_unit_candidates", []))
    ta_units_raw, ta_units_source = coalesce_string_series(df, ta_units_cols)
    df["ta_units_normalized"] = ta_units_raw.map(normalize_ta_units)
    df["ta_units_source"] = ta_units_source

    ph_scale_obs_cols = existing_columns(df, config.get("ph_scale_observed_candidates", []))
    ph_scale_obs_raw, ph_scale_obs_source = coalesce_string_series(df, ph_scale_obs_cols)
    df["ph_scale_observed_normalized"] = ph_scale_obs_raw.map(normalize_ph_scale)
    df["ph_scale_observed_source"] = ph_scale_obs_source

    ph_scale_calc_cols = existing_columns(df, config.get("ph_scale_calculated_candidates", []))
    ph_scale_calc_raw, ph_scale_calc_source = coalesce_string_series(df, ph_scale_calc_cols)
    df["ph_scale_calculated_normalized"] = ph_scale_calc_raw.map(normalize_ph_scale)
    df["ph_scale_calculated_source"] = ph_scale_calc_source

    defaults = config.get("provenance_defaults", {})

    for col, value in defaults.items():
        if col in {"carbonate_solver", "carbon_input_pair_used"}:
            if col not in df.columns:
                df[col] = pd.Series(pd.NA, index=df.index, dtype="string")
            else:
                df[col] = safe_str_series(df[col]).replace("", pd.NA)

            # FIX 5-C: config stores None for "no default" (see STAGE1B_DEFAULTS).
            # Convert None → pd.NA so the DataFrame column gets the correct
            # nullable sentinel, not the Python None or string "None".
            df_value = pd.NA if value is None else value
            if _scalar_default_has_value(df_value):
                missing = df[col].isna()
                df.loc[missing, col] = str(df_value)
        else:
            df[col] = value

    df["calc_temperature_c"] = empty_float_series(df.index)
    df["calc_temperature_source"] = empty_string_series(df.index)

    if "temperature_insitu_c" in df.columns:
        insitu = pd.to_numeric(df["temperature_insitu_c"], errors="coerce").astype("Float64")
        take = insitu.notna()
        df.loc[take, "calc_temperature_c"] = insitu.loc[take]
        df.loc[take, "calc_temperature_source"] = "temperature_insitu_c"

    if "temperature_measurement_c" in df.columns:
        measured = pd.to_numeric(df["temperature_measurement_c"], errors="coerce").astype("Float64")
        take = df["calc_temperature_c"].isna() & measured.notna()
        df.loc[take, "calc_temperature_c"] = measured.loc[take]
        df.loc[take, "calc_temperature_source"] = "temperature_measurement_c"

    df["flag_calc_temperature_from_measurement"] = (
        df["calc_temperature_source"].eq("temperature_measurement_c")
    ).astype("boolean")

    df["calc_salinity"] = (
        pd.to_numeric(df["salinity"], errors="coerce").astype("Float64")
        if "salinity" in df.columns
        else empty_float_series(df.index)
    )

    df["calc_pressure_dbar"] = (
        pd.to_numeric(df["pressure_output_dbar"], errors="coerce").astype("Float64")
        if "pressure_output_dbar" in df.columns
        else empty_float_series(df.index)
    )

    roles = config.get("variable_roles", {})
    role_specs = [
        ("ta_role", "ta_best_umolkg", "measured"),
        ("ph_observed_role", "ph_best", "measured"),
        ("ph_calculated_role", "ph_co2sys", "derived"),
        ("pco2_role", "pco2_best_uatm", "derived"),
        ("dic_role", "dic_best_umol_kg", "derived"),
        ("oxygen_role", "oxygen_umol_l", "measured"),
        ("nitrate_nitrite_role", "nitrate_nitrite_umol_l", "measured"),
        ("phosphate_role", "phosphate_umol_l", "measured"),
        ("silicate_role", "silicate_umol_l", "measured"),
        ("chlorophyll_role", "chlorophyll", "measured"),
    ]

    for role_col, value_col, default_role in role_specs:
        chosen_role = roles.get(role_col, default_role)
        df[role_col] = pd.Series(pd.NA, index=df.index, dtype="string")

        if value_col in df.columns:
            df.loc[_has_value(df[value_col]), role_col] = chosen_role

    meta["carbonate_solver"] = defaults.get("carbonate_solver")
    meta["carbon_input_pair_used"] = defaults.get("carbon_input_pair_used")
    meta["carbonate_solver_existing_non_missing"] = (
        int(_has_value(df["carbonate_solver"]).sum())
        if "carbonate_solver" in df.columns
        else 0
    )
    meta["carbon_input_pair_existing_non_missing"] = (
        int(_has_value(df["carbon_input_pair_used"]).sum())
        if "carbon_input_pair_used" in df.columns
        else 0
    )
    meta["calc_temperature_sources"] = (
        df["calc_temperature_source"].value_counts(dropna=False).to_dict()
        if "calc_temperature_source" in df.columns
        else {}
    )

    return meta


# =============================================================================
# Unit, scale, presence, and range flags
# =============================================================================


def validate_ta_units(df: pd.DataFrame) -> Dict[str, Any]:
    """Add TA units presence and unexpected value flags in place."""
    df["flag_ta_units_missing"] = (
        df["ta_best_umolkg"].notna() & df["ta_units_normalized"].isna()
    ).astype("boolean")

    df["flag_ta_units_unexpected"] = (
        df["ta_best_umolkg"].notna()
        & df["ta_units_normalized"].notna()
        & ~df["ta_units_normalized"].eq("umol kg-1")
    ).astype("boolean")

    return {
        "unexpected_ta_units": (
            df.loc[df["flag_ta_units_unexpected"].fillna(False), "ta_units_normalized"]
            .value_counts(dropna=False)
            .to_dict()
        ),
    }


def add_scale_flags(
    df: pd.DataFrame,
    accepted_observed_scales: Optional[List[str]] = None,
) -> None:
    """Add pH scale missing and unexpected flags in place."""
    accepted = {
        normalize_ph_scale(x)
        for x in (accepted_observed_scales or ["total"])
    }
    accepted = {x for x in accepted if pd.notna(x)}

    df["flag_ph_scale_observed_missing"] = (
        df["ph_best"].notna() & df["ph_scale_observed_normalized"].isna()
    ).astype("boolean")

    df["flag_ph_scale_observed_unexpected"] = (
        df["ph_best"].notna()
        & df["ph_scale_observed_normalized"].notna()
        & ~df["ph_scale_observed_normalized"].isin(accepted)
    ).astype("boolean")

    df["flag_ph_scale_calculated_missing"] = (
        df["ph_co2sys"].notna() & df["ph_scale_calculated_normalized"].isna()
    ).astype("boolean")


def add_presence_flags(df: pd.DataFrame) -> None:
    """Add sample scoped core chemistry and pressure presence flags in place."""
    is_sample = df["is_sample_row"].fillna(False).astype(bool)

    sal_missing = (
        df["calc_salinity"].isna()
        if "calc_salinity" in df.columns
        else pd.Series(True, index=df.index)
    )

    temp_missing = (
        df["calc_temperature_c"].isna()
        if "calc_temperature_c" in df.columns
        else pd.Series(True, index=df.index)
    )

    df["flag_core_chemistry_missing"] = (
        is_sample
        & (
            df["ta_best_umolkg"].isna()
            | df["ph_best"].isna()
            | sal_missing
            | temp_missing
        )
    ).astype("boolean")

    pressure_missing = (
        df["calc_pressure_dbar"].isna()
        if "calc_pressure_dbar" in df.columns
        else pd.Series(True, index=df.index)
    )

    df["flag_pressure_output_dbar_missing"] = (
        is_sample
        & df["ta_best_umolkg"].notna()
        & df["ph_best"].notna()
        & pressure_missing
    ).astype("boolean")


def add_analysis_range_flags(df: pd.DataFrame, policy: RangePolicy) -> None:
    """Add Stage 1B range diagnostics for best analysis fields in place."""
    specs = [
        (
            "latitude_deg",
            "flag_lat_missing",
            "flag_lat_non_numeric",
            "flag_lat_out_of_range",
            policy.lat_min,
            policy.lat_max,
        ),
        (
            "longitude_deg",
            "flag_lon_missing",
            "flag_lon_non_numeric",
            "flag_lon_out_of_range",
            policy.lon_min,
            policy.lon_max,
        ),
        (
            "salinity",
            "flag_sal_missing",
            "flag_sal_non_numeric",
            "flag_sal_out_of_range",
            policy.sal_min,
            policy.sal_max,
        ),
        (
            "depth_m",
            "flag_depth_missing",
            "flag_depth_non_numeric",
            "flag_depth_out_of_range",
            policy.depth_min,
            policy.depth_max,
        ),
        (
            "calc_temperature_c",
            "flag_calc_temperature_missing",
            "flag_calc_temperature_non_numeric",
            "flag_calc_temperature_out_of_range",
            policy.temp_min,
            policy.temp_max,
        ),
        (
            "ta_best_umolkg",
            "flag_ta_missing",
            "flag_ta_non_numeric",
            "flag_ta_out_of_range",
            policy.ta_min,
            policy.ta_max,
        ),
        (
            "ph_best",
            "flag_ph_missing",
            "flag_ph_non_numeric",
            "flag_ph_out_of_range",
            policy.ph_min,
            policy.ph_max,
        ),
        (
            "ph_co2sys",
            "flag_ph_co2sys_missing",
            "flag_ph_co2sys_non_numeric",
            "flag_ph_co2sys_out_of_range",
            policy.ph_min,
            policy.ph_max,
        ),
    ]

    for value_col, missing_flag, non_numeric_flag, out_flag, low, high in specs:
        _add_range_triplet(
            df,
            value_col=value_col,
            missing_flag=missing_flag,
            non_numeric_flag=non_numeric_flag,
            out_of_range_flag=out_flag,
            low=low,
            high=high,
        )


# =============================================================================
# Analysis ready subset
# =============================================================================


def analysis_ready_subset(df: pd.DataFrame, config: Dict[str, Any]) -> pd.DataFrame:
    """Return all rows with QC and strict analysis gates, preserving CRM/TRIS."""
    # Keep ALL rows (not just samples) to preserve CRM/TRIS rows with appropriate verdicts
    out = df.copy()

    # Deprecated: row_role replaces row_classification, which is kept for one
    # release with its old SAMPLE/CRM/STD labels (#40).
    out["row_classification"] = row_roles.legacy_classification(df)

    policy = config.get("analysis_policy", {})
    allowed_qc_status = set(
        str(x).upper()
        for x in policy.get(
            "allowed_qc_status_for_analysis",
            ["PASS", "OK", "NO_ADJUST", "ADJUST"],
        )
    )
    missing_blocks = bool(policy.get("missing_qc_status_blocks_analysis", True))

    safe_qc = pd.Series(True, index=out.index, dtype=bool)

    required_status_cols = policy.get(
        "required_qc_status_norm_columns",
        ["ta_qc_status_norm"],
    )

    for status_col in required_status_cols:
        if status_col in out.columns:
            safe_qc &= _status_is_allowed(
                out[status_col],
                allowed=allowed_qc_status,
                missing_blocks=missing_blocks,
            ).fillna(False)
        else:
            safe_qc &= not missing_blocks

    phstd_fail = pd.Series(False, index=out.index, dtype=bool)
    if "phstd_status_norm" in out.columns:
        phstd_fail = safe_upper(out["phstd_status_norm"]).eq("FAIL").fillna(False)

    corrected_status_sources = set(
        str(x)
        for x in policy.get(
            "corrected_ph_status_source_names",
            ["phstd_corrected"],
        )
    )

    if "ph_best_correction_status_source" in out.columns:
        ph_best_from_corrected = out["ph_best_correction_status_source"].isin(
            corrected_status_sources
        )
    else:
        # Backward compatible fallback for outputs created before the row level
        # correction status column existed. This is less precise than the new
        # ph_best_correction_status_source column.
        corrected_sources = set(policy.get("corrected_ph_source_names", []))
        ph_best_from_corrected = (
            out["ph_best_source"].isin(corrected_sources)
            if "ph_best_source" in out.columns
            else pd.Series(False, index=out.index)
        )

    out["phstd_fail_diagnostic"] = phstd_fail.astype("boolean")
    out["ph_best_from_corrected"] = ph_best_from_corrected.astype("boolean")

    if bool(policy.get("phstd_fail_blocks_corrected_ph", False)):
        safe_qc &= ~(phstd_fail & ph_best_from_corrected)

    out["safe_for_analysis_qc"] = safe_qc.astype("boolean")

    strict = safe_qc.copy()

    strict_block_flags = [
        "flag_lat_out_of_range",
        "flag_lon_out_of_range",
        "flag_sal_out_of_range",
        "flag_depth_out_of_range",
        "flag_calc_temperature_out_of_range",
        "flag_ta_out_of_range",
        "flag_ph_out_of_range",
        "flag_ta_non_numeric",
        "flag_ph_non_numeric",
        "flag_sal_non_numeric",
        "flag_calc_temperature_non_numeric",
        "flag_ta_units_missing",
        "flag_ta_units_unexpected",
        "flag_ph_scale_observed_missing",
        "flag_ph_scale_observed_unexpected",
        "flag_core_chemistry_missing",
    ]

    for flag_col in strict_block_flags:
        if flag_col in out.columns:
            strict &= ~_bool_series(out, flag_col, default=False)

    if bool(policy.get("require_pressure_for_strict", False)):
        strict &= ~_bool_series(out, "flag_pressure_output_dbar_missing", default=False)

    if bool(policy.get("measurement_temperature_blocks_strict", False)):
        strict &= ~_bool_series(out, "flag_calc_temperature_from_measurement", default=False)

    out["safe_for_analysis_strict"] = strict.astype("boolean")

    return out


# =============================================================================
# Report helper
# =============================================================================


def provenance_counts_table(df: pd.DataFrame) -> pd.DataFrame:
    """Return a tidy population summary for key Stage 1B provenance fields."""
    specs = [
        ("ta_best_umolkg", "Best TA"),
        ("ta_best_source", "Best TA source"),
        ("ph_best", "Best observed pH"),
        ("ph_best_source", "Best observed pH source"),
        ("ph_best_correction_status_source", "Best pH correction status source"),
        ("ph_co2sys", "Calculated pH"),
        ("pco2_best_uatm", "Best pCO2"),
        ("dic_best_umol_kg", "Best DIC"),
        ("ta_units_normalized", "TA units"),
        ("ph_scale_observed_normalized", "Observed pH scale"),
        ("ph_scale_calculated_normalized", "Calculated pH scale"),
        ("calc_temperature_c", "Calculation temperature"),
        ("calc_temperature_source", "Calculation temperature source"),
        ("calc_salinity", "Calculation salinity"),
        ("calc_pressure_dbar", "Calculation pressure"),
        ("carbonate_solver", "Carbonate solver"),
        ("carbon_input_pair_used", "Carbonate input pair"),
    ]

    rows = []

    for col, label in specs:
        if col in df.columns:
            rows.append(
                {
                    "field": label,
                    "column": col,
                    "non_missing": int(_has_value(df[col]).sum()),
                    "pct_missing": round(percent_missing(df[col]), 2),
                    "n_unique": int(df[col].nunique(dropna=True)),
                }
            )

    return pd.DataFrame(rows)


# =============================================================================
# Stage run (#42)
# =============================================================================


def _count_true(df: pd.DataFrame, col: str) -> Optional[int]:
    return int((df[col] == True).sum()) if col in df.columns else None  # noqa: E712


def run(df: pd.DataFrame, stage_config: "StageConfig", *, source: Optional[str] = None) -> StageResult:
    """Run Stage 1B on Stage 1A's staged frame; no disk IO.

    Parameters
    ----------
    df : pandas.DataFrame
        Stage 1A's ``data/staged.csv``.
    stage_config : StageConfig
        The Stage 1B config, from ``load_stage_config("stage1b", ...)``.
    source : str, optional
        A label for the input (e.g. the staged.csv path) in the frame's
        ``source_file_stage1b`` column, the report, the manifest and the
        run bundle.

    Returns
    -------
    StageResult
        The ``"stage1b"`` result: ``data/analysis_fields.csv`` (every row
        with the analysis fields and flags) and
        ``data/analysis_ready_samples.csv`` (the input of Stage 2: every row,
        CRM and Standard rows included, with the analysis gates) under
        ``data``, ``logs/missingness.csv`` and ``reports/report.md``.

    Raises
    ------
    ValueError
        If ``stage_config`` is another Stage's config or ``df`` is empty.
    KeyError
        If ``df`` has no ``row_role`` column.

    See Also
    --------
    roap.pipeline.run_pipeline : Runs every Stage, reading each input from disk.

    Examples
    --------
    Run Stage QC and Stage 1A on the example workbook, then Stage 1B:

    >>> from roap import qc_ta_ph, stage1a, stage1b
    >>> from roap.common import read_excel_sheets
    >>> from roap.stage_config import load_stage_config as config
    >>> qc = qc_ta_ph.run(read_excel_sheets("examples/example_data.xlsx", 0), config("qc"))
    >>> df = qc.tables["sheet_oa_data/data/derived.csv"]
    >>> df = stage1a.run(df, config("stage1a")).data["data/staged.csv"]
    >>> result = stage1b.run(df, config("stage1b"), source="staged.csv")
    >>> sorted(result.data)
    ['data/analysis_fields.csv', 'data/analysis_ready_samples.csv']
    """
    if stage_config.stage != "stage1b":
        raise ValueError(f"Stage 1B needs the stage1b config, got {stage_config.stage}.")
    if df.empty:
        raise ValueError(f"Stage 1B input is empty: {source or '<frame>'}")
    config, range_policy = stage_config.config, stage_config.range_policy

    df = df.copy()
    df["source_file_stage1b"] = str(source) if source is not None else ""
    df["stage1b_processed_utc"] = utc_stamp()
    if "sample_date" in df.columns:
        coerce_datetime(df, "sample_date")
    coerce_numeric(df, build_numeric_candidates_for_stage1b(config))

    meta = add_best_analysis_fields(df, config)
    status_meta = add_status_normalizations(df, config)
    provenance_meta = add_provenance_fields(df, config)
    unit_meta = validate_ta_units(df)
    add_scale_flags(df)
    add_presence_flags(df)
    add_analysis_range_flags(df, policy=range_policy)

    missing_tbl = make_missingness_table(df)
    df_ready = analysis_ready_subset(df, config)

    manifest = {
        "notebook": NOTEBOOK,
        "generated_utc": utc_stamp(),
        "input_csv": source,
        "config_source": stage_config.source,
        "config_warnings": list(stage_config.warnings),
        "parameters": {},
        "policy": {
            "range_policy": asdict(range_policy),
            "ta_precedence": config.get("ta_precedence", []),
            "ph_precedence": config.get("ph_precedence", []),
            "ph_co2sys_candidates": config.get("ph_co2sys_candidates", []),
            "pco2_precedence": config.get("pco2_precedence", []),
            "dic_precedence": config.get("dic_precedence", []),
            "analysis_policy": config.get("analysis_policy", {}),
            "provenance_defaults": config.get("provenance_defaults", {}),
            "variable_roles": config.get("variable_roles", {}),
        },
        "field_sources": {**meta, **status_meta, **unit_meta, **provenance_meta},
        "row_counts": {
            "analysis_fields_rows": int(len(df)),
            "analysis_ready_rows": int(len(df_ready)),
            "sample_rows": _count_true(df, "is_sample_row"),
            "rows_missing_ta_units": _count_true(df, "flag_ta_units_missing"),
            "rows_unexpected_ta_units": _count_true(df, "flag_ta_units_unexpected"),
            "rows_missing_observed_ph_scale": _count_true(df, "flag_ph_scale_observed_missing"),
            "rows_missing_pressure_output_dbar": _count_true(df, "flag_pressure_output_dbar_missing"),
            "rows_safe_for_analysis_qc": (
                int(df_ready["safe_for_analysis_qc"].sum()) if "safe_for_analysis_qc" in df_ready.columns else None
            ),
            "rows_safe_for_analysis_strict": (
                int(df_ready["safe_for_analysis_strict"].sum())
                if "safe_for_analysis_strict" in df_ready.columns
                else None
            ),
        },
        "package_versions": package_versions(),
    }
    return StageResult(
        stage="stage1b",
        data={"data/analysis_fields.csv": df, "data/analysis_ready_samples.csv": df_ready},
        tables={"logs/missingness.csv": missing_tbl},
        reports={"reports/report.md": _report(df, df_ready, source, config, range_policy, meta, provenance_meta, missing_tbl)},
        texts={"logs/effective_config.json": json_text(config)},
        manifest=manifest,
        input_file=source,
        config_files=[stage_config.source],
        bundle_name=NOTEBOOK,
    )


def _report(df, df_ready, source, config, range_policy, meta, provenance_meta, missing_tbl) -> str:
    flag_summary = build_flag_summary(df)
    prov_df = provenance_counts_table(df)

    def blocks(pairs, empty: str) -> str:
        found = [
            f"### {title}\n{md_table_from_df(value_counts_frame(df, col))}"
            for col, title in pairs
            if col in df.columns
        ]
        return "\n\n".join(found) if found else empty

    qc_text = blocks(
        [
            ("ta_qc_status", "TA QC status distribution"),
            ("ph_qc_status", "Observed pH QC status distribution"),
            ("phstd_status", "pH standard QC status distribution"),
        ],
        "_(No QC status columns found.)_",
    )
    source_text = blocks(
        [
            ("ta_best_source", "Best TA source distribution"),
            ("ph_best_source", "Best observed pH source distribution"),
            ("pco2_best_source", "Best pCO2 source distribution"),
            ("dic_best_source", "Best DIC source distribution"),
        ],
        "_(No source columns found.)_",
    )
    ap = config.get("analysis_policy", {})
    phstd_note = (
        "FAILED pH standards block corrected-observed-pH rows in safe_for_analysis_qc."
        if ap.get("phstd_fail_blocks_corrected_ph")
        else "FAILED pH standards are kept as a diagnostic; do not block by default."
    )
    pressure_note = (
        "Pressure is required for safe_for_analysis_strict."
        if ap.get("require_pressure_for_strict")
        else "Pressure remains a provenance / warning field by default."
    )
    n_qc = int(df_ready["safe_for_analysis_qc"].sum()) if "safe_for_analysis_qc" in df_ready.columns else 0
    n_strict = int(df_ready["safe_for_analysis_strict"].sum()) if "safe_for_analysis_strict" in df_ready.columns else 0
    return f"""# Stage 1B Report

**Generated:** {utc_stamp()}
**Source CSV:** `{source}`
**Rows:** {len(df):,}
**Columns:** {df.shape[1]:,}

## What Stage 1B does
1. Loads Stage 1A's staged.csv
2. Builds best-source fields for TA, observed pH, calculated pH, pCO2, DIC
3. Normalises QC status, TA units, pH scales
4. Adds chemistry provenance + completeness flags
5. Writes the analysis-ready frame with every row, CRM and Standard rows included, and the analysis gates

## pH policy
- `ph_best` precedence used: `{meta.get("ph_precedence_used", [])}`
- `ph_co2sys` is kept SEPARATE from `ph_best` (observed measurement
  chain vs CO2SYS-derived; downstream code can compare).
- `phstd_status` policy: **{phstd_note}**

## TA policy
- `ta_best_umolkg` precedence used: `{meta.get("ta_precedence_used", [])}`
- TA unit handling reads from the normalised `ta_units_normalized`.

## Chemistry provenance summary
- Carbonate solver: **{provenance_meta.get("carbonate_solver")}**
- Carbon input pair: **{provenance_meta.get("carbon_input_pair_used")}**
- Pressure rule: **{pressure_note}**

{md_table_from_df(prov_df, max_rows=50) if not prov_df.empty else "_(No provenance summary available.)_"}

## Source tracking
{source_text}

## Missingness inventory (top 50)
{md_table_from_df(missing_tbl.head(50), max_rows=200)}

## Range policy used
- TA: {range_policy.ta_min} to {range_policy.ta_max} umol/kg
- pH: {range_policy.ph_min} to {range_policy.ph_max}
- Salinity: {range_policy.sal_min} to {range_policy.sal_max}
- Depth: {range_policy.depth_min} to {range_policy.depth_max} m

## Flag summary
{md_table_from_df(flag_summary, max_rows=200) if not flag_summary.empty else "_(No flags were added.)_"}

## QC rollups
{qc_text}

## Analysis subset summary
- Sample rows: **{_count_true(df, "is_sample_row") or 0}**
- Analysis-ready rows: **{len(df_ready):,}**
- Rows safe_for_analysis_qc: **{n_qc}**
- Rows safe_for_analysis_strict: **{n_strict}**

## Main outputs
- `data/analysis_fields.csv`: every row with the best fields
- `data/analysis_ready_samples.csv`: every row, CRM and Standard rows included, with the analysis gates (Stage 2 reads this)
"""
