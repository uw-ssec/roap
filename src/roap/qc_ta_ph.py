"""Stage QC: TA CRM QC and correction, and pH-standard QC.

:func:`run` is the Stage's entry point. It takes a workbook's sheets and
the Stage QC config and returns a :class:`~roap.stage_result.StageResult`;
it does no disk IO. On each sheet it decides every row's Row role from its
Tag prefix (:mod:`roap.row_roles`), then, each part on by default:

- checks the CRM rows' total alkalinity (TA) against their batch's
  Certified value and corrects the TA of the Samples;
- checks the pH of the Standards against their buffer's expected value,
  and optionally corrects the pH of the Samples.

Each sheet's ``data/derived.csv`` is the input of Stage 1A. Most other
functions in this module are the parts ``run`` is built from.
:func:`roap.pipeline.run_pipeline` runs this Stage first; notebook 02 runs
it on its own.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Dict, List, Mapping, Optional, Tuple

import pandas as pd

from . import row_roles
from .common import (
    as_bool,
    build_corrections_table,
    canonical_colname,
    die,
    first_existing,
    fmt,
    html_table,
    is_none_like,
    normalize_columns,
    resolve_col,
    robust_outlier_flags,
    safe_sheet_name,
    utc_stamp,
    write_text,
)
from .stage_result import StageResult, package_versions

if TYPE_CHECKING:
    from .stage_config import StageConfig

__all__ = [
    # Stage run
    "NOTEBOOK",
    "QC_RUN_DEFAULTS",
    "anchor_manifest_paths",
    "resolve_qc_column",
    "qc_column_params",
    "qc_run_parameters",
    "run",
    "sample_type_columns",
    # Reference data
    "CRM_CERTIFIED_TA",
    "CRM_REFERENCE_METADATA",
    "CRM_CERTIFIED_VALUES_CONFIG",
    "load_crm_certified_values",
    "PH_STD_TABLES",
    "PH_STD_REFERENCE_METADATA",
    # Dataclasses
    "TaSop",
    "PhStdStatusThresholds",
    # TA CRM
    "apply_ta_sop_auto_rule",
    "apply_ta_crm_correction",
    "certified_crm_ta",
    "CRM_REPEATABILITY_COLUMNS",
    "crm_repeatability_skip_reason",
    "crm_repeatability_table",
    "rm_ta_diff_qc_figure",
    "ta_markdown_report",
    "write_rm_ta_diff_qc_plot",
    "write_ta_markdown_report",
    # pH standard
    "ph_standard_expected",
    "ph_status_from_mean",
    "apply_ph_standard_qc_and_correction",
    "phstd_qc_figure",
    "phstd_markdown_report",
    "write_phstd_qc_plot",
    "write_phstd_markdown_report",
]


# =============================================================================
# Reference data
# =============================================================================

# CRM_CERTIFIED_TA maps CRM batch identifier to certified Total Alkalinity in
# micromol kg-1.
#
# AUDIT FIX N-1 (CRITICAL — scientific data integrity)
# ---------------------------------------------------------------------------
# The previous version of this table contained FABRICATED values that the
# code itself described as "illustrative starting points". Cross-checking
# against the authoritative NOAA OCADS Dickson CRM batch table revealed that
# SEVEN of the eight hardcoded values were wrong — by up to ~50 umol/kg
# (batch 220 read 2198.33 here vs. the certified 2148.41). Because the
# certified value is subtracted from the measured CRM to derive the
# correction applied to EVERY sample's TA, a wrong certified value injects a
# systematic bias of the same magnitude into the whole dataset. The QC
# tolerance is ~1-2 umol/kg, so a 50 umol/kg error is catastrophic and
# silent.
#
# What changed:
#   1. The preferred source of certified values is now the versioned data
#      file configs/crm_certified_values.yaml, loaded via
#      load_crm_certified_values(). Values there are transcribed from the
#      NOAA OCADS table (https://www.ncei.noaa.gov/access/
#      ocean-carbon-acidification-data-system/oceans/Dickson_CRM/batches.html).
#   2. The in-code dictionary below is retained ONLY as a fallback for code
#      that imports CRM_CERTIFIED_TA directly, and every value in it has been
#      corrected against the same authoritative table. It is NOT a complete
#      list — prefer the YAML file, or pass crm_ta_override with the exact
#      value from your certificate.
#   3. The batch lookup now raises a clear, instructive error (see
#      apply_ta_crm_correction) listing both the YAML path and the override
#      option, rather than silently offering a fabricated default.
#
# Reproducibility of Dickson certification is < 1 umol/kg, accuracy within
# 2 umol/kg (Dickson, Afghan & Anderson 2003, Marine Chemistry 80:185-197).
# GOA-ON / WMO TA data-quality objectives: 2 / 1 umol/kg.
CRM_CERTIFIED_TA: Dict[str, float] = {
    # Batch: certified TA (umol kg-1) — transcribed from NOAA OCADS, 2026-05-29.
    # Verify against the per-batch certificate PDF for your bottle lot.
    "180": 2224.47,
    "195": 2213.51,
    "200": 2186.43,
    "205": 2202.05,
    "210": 2220.62,
    "211": 2218.40,
    "212": 2193.54,
    "213": 2203.56,
    "214": 2200.67,
    "215": 2191.30,
    "216": 2188.02,
    "217": 2212.31,
    "218": 2197.08,
    "219": 2183.64,
    "220": 2148.41,
    "221": 2183.42,
    "222": 2215.63,
    "223": 2225.91,
    "224": 2235.50,
    "225": 2215.80,
}

CRM_REFERENCE_METADATA: Dict[str, str] = {
    "source": "NOAA OCADS — Dickson CO2 CRM batch table",
    "url": (
        "https://www.ncei.noaa.gov/access/ocean-carbon-acidification-data-system/"
        "oceans/Dickson_CRM/batches.html"
    ),
    "unit": "umol kg-1",
    "retrieved_utc": "2026-05-29",
    "notes": (
        "Certified TA transcribed from the NOAA OCADS batch table. Prefer the "
        "versioned file configs/crm_certified_values.yaml. Always confirm "
        "against the per-batch certificate PDF for the specific bottle lot."
    ),
}

# Default location of the versioned CRM values file, relative to the repo root.
CRM_CERTIFIED_VALUES_CONFIG = "configs/crm_certified_values.yaml"


def load_crm_certified_values(
    config_path: Optional[str | Path] = None,
) -> Dict[str, float]:
    """Load certified CRM Total Alkalinity values from a versioned YAML file.

    AUDIT FIX N-1: This is the preferred source of certified values, replacing
    the previously fabricated hardcoded table. The YAML file
    (configs/crm_certified_values.yaml) stores values transcribed from the
    authoritative NOAA OCADS Dickson CRM batch table together with provenance
    metadata (source URL, retrieval date, salinity, bottling date).

    Parameters
    ----------
    config_path:
        Path to the YAML file. When None, falls back to the corrected in-code
        CRM_CERTIFIED_TA dictionary so the function never silently returns an
        empty mapping.

    Returns
    -------
    dict[str, float]
        Mapping of batch identifier (string) to certified TA in umol kg-1.
    """
    if config_path is None:
        # No file supplied: return a copy of the corrected in-code fallback.
        return dict(CRM_CERTIFIED_TA)

    path = Path(config_path)
    if not path.exists():
        die(
            f"CRM certified-values file not found: {path}. "
            "Create it from configs/crm_certified_values.yaml (values "
            "transcribed from the NOAA OCADS Dickson CRM batch table), or "
            "pass crm_ta_override with the exact value from your certificate."
        )

    try:
        import yaml
    except ImportError:
        die(
            "Reading the CRM certified-values YAML requires PyYAML. "
            "Install with: python -m pip install pyyaml"
        )

    try:
        loaded = yaml.safe_load(path.read_text(encoding="utf-8"))
    except Exception as exc:
        die(f"Could not parse CRM certified-values file {path}: {exc}")

    if not isinstance(loaded, dict) or "batches" not in loaded:
        die(
            f"CRM certified-values file {path} must contain a top-level "
            "'batches' mapping."
        )

    result: Dict[str, float] = {}
    for batch, entry in (loaded.get("batches") or {}).items():
        key = str(batch)
        if isinstance(entry, dict):
            if "total_alkalinity_umol_kg" not in entry:
                die(
                    f"CRM batch '{key}' in {path} is missing "
                    "'total_alkalinity_umol_kg'."
                )
            value = entry["total_alkalinity_umol_kg"]
        else:
            # Allow a simple "batch: value" shorthand as well.
            value = entry
        try:
            result[key] = float(value)
        except Exception:
            die(
                f"CRM batch '{key}' in {path} has a non-numeric certified TA: "
                f"{value!r}"
            )

    if not result:
        die(f"CRM certified-values file {path} defined no usable batches.")

    return result

# PH_STD_TABLES gives expected pH of TRIS, AMP, and BIS buffers at integer
# temperatures from -2 to 29 deg C. Longer term, move this table to
# configs/ph_standard_tables.yaml with full source metadata.
PH_STD_TABLES: Dict[str, Dict[int, float]] = {
    "tris": {
        -2: 9.007,
        -1: 8.970,
        0: 8.934,
        1: 8.897,
        2: 8.861,
        3: 8.825,
        4: 8.790,
        5: 8.754,
        6: 8.719,
        7: 8.685,
        8: 8.650,
        9: 8.616,
        10: 8.582,
        11: 8.548,
        12: 8.514,
        13: 8.480,
        14: 8.447,
        15: 8.414,
        16: 8.381,
        17: 8.349,
        18: 8.316,
        19: 8.284,
        20: 8.252,
        21: 8.220,
        22: 8.188,
        23: 8.156,
        24: 8.125,
        25: 8.094,
        26: 8.062,
        27: 8.031,
        28: 8.001,
        29: 7.970,
    },
    "amp": {
        -2: 7.477,
        -1: 7.450,
        0: 7.423,
        1: 7.396,
        2: 7.370,
        3: 7.343,
        4: 7.317,
        5: 7.290,
        6: 7.264,
        7: 7.238,
        8: 7.212,
        9: 7.186,
        10: 7.161,
        11: 7.135,
        12: 7.110,
        13: 7.084,
        14: 7.059,
        15: 7.034,
        16: 7.008,
        17: 6.983,
        18: 6.958,
        19: 6.934,
        20: 6.909,
        21: 6.884,
        22: 6.860,
        23: 6.835,
        24: 6.811,
        25: 6.787,
        26: 6.762,
        27: 6.738,
        28: 6.714,
        29: 6.690,
    },
    "bis": {
        -2: 9.773,
        -1: 9.736,
        0: 9.688,
        1: 9.651,
        2: 9.624,
        3: 9.588,
        4: 9.551,
        5: 9.515,
        6: 9.478,
        7: 9.442,
        8: 9.407,
        9: 9.371,
        10: 9.336,
        11: 9.300,
        12: 9.265,
        13: 9.230,
        14: 9.196,
        15: 9.161,
        16: 9.127,
        17: 9.093,
        18: 9.059,
        19: 9.025,
        20: 8.992,
        21: 8.958,
        22: 8.925,
        23: 8.892,
        24: 8.859,
        25: 8.826,
        26: 8.793,
        27: 8.761,
        28: 8.729,
        29: 8.697,
    },
}

PH_STD_REFERENCE_METADATA: Dict[str, str] = {
    "source": "Dickson SOP buffer tables for ocean CO2 measurements",
    "temperature_range_c": "-2 to 29",
    "notes": "Values are linearly interpolated between integer temperature anchors.",
}


# =============================================================================
# Small internal helpers
# =============================================================================


def _bool_col(df: pd.DataFrame, col: str, default: bool = False) -> pd.Series:
    """Return a clean boolean Series even if the column is missing or has NA."""
    if col not in df.columns:
        return pd.Series(default, index=df.index, dtype=bool)

    s = df[col]

    if str(s.dtype) == "boolean":
        return s.fillna(default).astype(bool)

    if s.dtype == bool:
        return s.fillna(default)

    text = s.astype("string").str.strip().str.upper()
    true_values = {"TRUE", "T", "YES", "Y", "1"}
    false_values = {"FALSE", "F", "NO", "N", "0"}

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


def _safe_float(value: Any) -> float:
    """Return float(value), or nan if conversion fails."""
    try:
        return float(value)
    except Exception:
        return float("nan")


def _first_value(frame: pd.DataFrame, col: str, default: Any = pd.NA) -> Any:
    """Return the first value from frame[col], or default if unavailable."""
    if col not in frame.columns or frame.empty:
        return default
    return frame[col].iloc[0]


def _add_standard_error(
    frame: pd.DataFrame,
    sd_col: str,
    n_col: str,
    se_col: str,
) -> pd.DataFrame:
    """Add a standard error column when SD and N columns are available."""
    out = frame.copy()

    if sd_col in out.columns and n_col in out.columns:
        sd = pd.to_numeric(out[sd_col], errors="coerce")
        n = pd.to_numeric(out[n_col], errors="coerce")
        out[se_col] = sd / n.pow(0.5)

    return out


# =============================================================================
# TA CRM QC
# =============================================================================


@dataclass
class TaSop:
    """TA CRM correction thresholds in micromol kg-1."""

    no_adjust: float = 2.0
    reject: float = 20.0

    def __post_init__(self) -> None:
        """Check and convert the thresholds."""
        self.no_adjust = float(self.no_adjust)
        self.reject = float(self.reject)

        if self.no_adjust < 0:
            raise ValueError("TaSop.no_adjust must be >= 0.")

        if self.reject <= self.no_adjust:
            raise ValueError("TaSop.reject must be greater than TaSop.no_adjust.")


def apply_ta_sop_auto_rule(
    corr: pd.Series,
    sop: TaSop,
) -> Tuple[pd.Series, pd.Series]:
    """Translate raw correction values into SOP status and applied correction.

    Returns
    -------
        (status_series, correction_applied_series)
    """
    c = pd.to_numeric(corr, errors="coerce")

    status = pd.Series("INSUFFICIENT_DATA", index=c.index, dtype="string")
    corr_applied = pd.Series(pd.NA, index=c.index, dtype="Float64")

    ok = c.notna()
    status.loc[ok] = "ADJUST"
    corr_applied.loc[ok] = c.loc[ok].astype("Float64")

    no_adj = ok & (c.abs() <= float(sop.no_adjust))
    status.loc[no_adj] = "NO_ADJUST"
    corr_applied.loc[no_adj] = 0.0

    fail = ok & (c.abs() > float(sop.reject))
    status.loc[fail] = "FAIL"
    corr_applied.loc[fail] = pd.NA

    return status, corr_applied


def certified_crm_ta(
    crm_batch: str,
    crm_ta_override: Optional[float],
    crm_values: Optional[Dict[str, float]] = None,
) -> Tuple[float, str]:
    """Return the certified CRM TA and the batch label ``apply_ta_crm_correction`` uses.

    ``crm_ta_override`` wins, labelled "override". Otherwise ``crm_batch``
    is looked up in ``crm_values`` (None or empty uses ``CRM_CERTIFIED_TA``);
    an unknown batch stops with ``die``.
    """
    certified_values = dict(crm_values) if crm_values else dict(CRM_CERTIFIED_TA)
    if crm_ta_override is not None:
        return float(crm_ta_override), "override"
    if crm_batch not in certified_values:
        die(
            f"Unknown CRM batch '{crm_batch}'. "
            f"Known batches: {sorted(certified_values.keys())}. "
            "Certified values must be transcribed from the per-batch "
            "Dickson certificate (see configs/crm_certified_values.yaml, "
            "sourced from the NOAA OCADS table). If your batch is not "
            "listed, add it there with its certified value, or pass "
            "crm_ta_override with the exact value from your certificate. "
            "The pipeline refuses to guess a certified value because a "
            "wrong value biases every corrected TA measurement."
        )
    return float(certified_values[crm_batch]), str(crm_batch)


def apply_ta_crm_correction(
    df: pd.DataFrame,
    ta_col: str,
    sample_tag_col: str,
    crm_batch: str,
    crm_ta_override: Optional[float],
    group_by: Optional[str],
    require_ta_value_for_crm: bool,
    min_crm_n: int,
    mad_k: float,
    max_abs_diff: Optional[float],
    correct_only_samples: bool,
    sop: TaSop,
    crm_values: Optional[Dict[str, float]] = None,
) -> Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, Dict[str, Any]]:
    """Detect CRM rows, compute CRM correction, and apply it to eligible rows.

    Returns
    -------
        (out, crm_qc, corr_table, summary)

    ``df`` must carry the ``row_role`` column (``roap.row_roles``); CRM rows
    are the rows with the CRM role.

    CRM detection and CRM usability are recorded separately. A CRM row with
    missing or non numeric TA is still counted as a detected CRM row. If
    require_ta_value_for_crm is True, such rows cause a clear failure; if False,
    they are recorded but excluded from the correction calculation.

    AUDIT FIX N-1: ``crm_values`` lets the caller pass certified values loaded
    from configs/crm_certified_values.yaml (via load_crm_certified_values).
    When None, the corrected in-code CRM_CERTIFIED_TA fallback is used. The
    batch lookup raises a clear, instructive error if the batch is unknown,
    instead of silently substituting a fabricated default.
    """
    require_ta_value_for_crm = bool(require_ta_value_for_crm)

    ta_col = resolve_col(df, ta_col)
    sample_tag_col = resolve_col(df, sample_tag_col)

    group_by_res: Optional[str] = None
    if group_by and group_by in df.columns:
        group_by_res = resolve_col(df, group_by)

    ta_cert, batch_used = certified_crm_ta(crm_batch, crm_ta_override, crm_values)

    out = df.copy()
    out[ta_col] = pd.to_numeric(out[ta_col], errors="coerce")

    # Row roles are decided once, from the Tag prefix, before this runs (ADR-0006).
    is_crm = row_roles.is_crm(out)
    is_sample = row_roles.is_sample(out)
    is_usable_crm = is_crm & out[ta_col].notna()

    out["crm_batch_used"] = batch_used
    out["ta_certified_umolkg"] = ta_cert
    out["is_ta_crm_row"] = is_crm.astype("boolean")
    out["is_ta_crm_usable"] = is_usable_crm.astype("boolean")
    out["is_ta_sample_row"] = is_sample.astype("boolean")

    crm_detected = out.loc[out["is_ta_crm_row"].fillna(False)].copy()
    crm = out.loc[out["is_ta_crm_usable"].fillna(False)].copy()

    n_crm_missing_ta = int(
        out.loc[out["is_ta_crm_row"].fillna(False), ta_col].isna().sum()
    )

    if require_ta_value_for_crm and n_crm_missing_ta > 0:
        die(
            f"{n_crm_missing_ta} TA CRM rows were detected but have missing "
            f"or non numeric TA values. Set require_ta_value_for_crm=False "
            f"to record these rows but exclude them from correction."
        )

    # FIX 4-A: Guard the CRM computation block *before* the computations so
    # the empty path never reaches the arithmetic. The previous code placed
    # the guard *after* assigning into crm[], making it a dead block that
    # silently re-assigned empty typed Series over already-existing columns.
    if crm.empty:
        crm = crm.copy()  # avoid SettingWithCopyWarning on empty slice
        crm["ta_certified_umolkg"] = pd.Series(dtype="float64")
        crm["ta_diff_umolkg"] = pd.Series(dtype="float64")
        crm["ta_exceeds_sop_reject"] = pd.Series(dtype="boolean")
        crm["ta_diff_umolkg_is_outlier"] = pd.Series(dtype="boolean")
    else:
        crm["ta_certified_umolkg"] = ta_cert
        crm["ta_diff_umolkg"] = crm["ta_certified_umolkg"] - crm[ta_col]
        crm["ta_exceeds_sop_reject"] = (
            crm["ta_diff_umolkg"].abs() > float(sop.reject)
        ).astype("boolean")
        crm["ta_diff_umolkg_is_outlier"] = robust_outlier_flags(
            crm["ta_diff_umolkg"],
            mad_k=mad_k,
            max_abs=max_abs_diff,
            min_n=max(5, int(min_crm_n)),
        ).astype("boolean")

    crm_for_correction = crm.loc[
        crm["ta_diff_umolkg"].notna()
        & ~crm["ta_diff_umolkg_is_outlier"].fillna(False)
    ].copy()

    corr_table = build_corrections_table(
        crm_for_correction,
        group_by=group_by_res,
        diff_col="ta_diff_umolkg",
        min_n=min_crm_n,
    )

    if group_by_res and group_by_res in corr_table.columns:
        corr_table = corr_table.rename(
            columns={
                "n": "ta_corr_n",
                "correction": "ta_corr_value",
                "sd": "ta_corr_sd",
                "group_has_min_n": "ta_corr_group_has_min_n",
            }
        )
        corr_table = _add_standard_error(
            corr_table,
            sd_col="ta_corr_sd",
            n_col="ta_corr_n",
            se_col="ta_corr_se",
        )

    overall_n = int(_first_value(corr_table, "overall_n", 0) or 0)
    overall_corr = _safe_float(_first_value(corr_table, "overall_correction", float("nan")))
    overall_sd = _safe_float(_first_value(corr_table, "overall_sd", float("nan")))
    overall_se = overall_sd / (overall_n ** 0.5) if overall_n > 0 and pd.notna(overall_sd) else float("nan")

    out["ta_correction_raw_umolkg"] = pd.Series(pd.NA, index=out.index, dtype="Float64")
    out["ta_correction_level"] = pd.Series(pd.NA, index=out.index, dtype="string")

    if group_by_res and group_by_res in out.columns and group_by_res in corr_table.columns:
        merge_cols = [
            group_by_res,
            "ta_corr_n",
            "ta_corr_value",
            "ta_corr_sd",
            "ta_corr_group_has_min_n",
        ]
        if "ta_corr_se" in corr_table.columns:
            merge_cols.append("ta_corr_se")

        out = out.merge(corr_table[merge_cols], on=group_by_res, how="left")
        group_raw = pd.to_numeric(out["ta_corr_value"], errors="coerce")
        has_group_corr = group_raw.notna()
        raw = group_raw.fillna(overall_corr)
        out["ta_correction_raw_umolkg"] = raw.astype("Float64")
        out["ta_correction_level"] = pd.Series("overall", index=out.index, dtype="string")
        out.loc[has_group_corr, "ta_correction_level"] = "group"
    else:
        out["ta_corr_n"] = overall_n
        out["ta_corr_value"] = overall_corr
        out["ta_corr_sd"] = overall_sd
        out["ta_corr_se"] = overall_se
        out["ta_corr_group_has_min_n"] = overall_n >= int(min_crm_n)
        out["ta_correction_raw_umolkg"] = pd.Series(overall_corr, index=out.index, dtype="Float64")
        out["ta_correction_level"] = pd.Series("overall", index=out.index, dtype="string")

    if overall_n < int(min_crm_n) or pd.isna(overall_corr):
        out["ta_correction_raw_umolkg"] = pd.NA
        out["ta_correction_level"] = pd.NA

    out.loc[out["ta_correction_raw_umolkg"].isna(), "ta_correction_level"] = pd.NA

    ta_status, ta_corr_applied = apply_ta_sop_auto_rule(
        out["ta_correction_raw_umolkg"],
        sop=sop,
    )

    out["ta_qc_status"] = ta_status
    out["ta_correction_used_umolkg"] = ta_corr_applied

    sample_mask = out["is_ta_sample_row"].fillna(False).astype(bool)
    has_ta = out[ta_col].notna()
    non_crm_with_ta = (~out["is_ta_crm_row"].fillna(False).astype(bool)) & has_ta
    eligible_mask = sample_mask if correct_only_samples else non_crm_with_ta
    corr_used = pd.to_numeric(out["ta_correction_used_umolkg"], errors="coerce")

    out["ta_correction_applied"] = (eligible_mask & has_ta & corr_used.notna()).astype("boolean")
    out["ta_correction_withheld"] = (
        eligible_mask
        & has_ta
        & out["ta_qc_status"].isin(["FAIL", "INSUFFICIENT_DATA"])
    ).astype("boolean")

    out["ta_corrected_umolkg"] = pd.Series(pd.NA, index=out.index, dtype="Float64")

    apply_mask = out["ta_correction_applied"].fillna(False).astype(bool)
    out.loc[apply_mask, "ta_corrected_umolkg"] = (
        out.loc[apply_mask, ta_col] + corr_used.loc[apply_mask]
    )

    not_eligible = ~eligible_mask
    out.loc[not_eligible, "ta_corrected_umolkg"] = out.loc[not_eligible, ta_col]

    out["ta_has_value"] = has_ta.astype("boolean")
    out["ta_corrected_available"] = out["ta_corrected_umolkg"].notna().astype("boolean")

    crm_valid = int(crm["ta_diff_umolkg"].notna().sum()) if "ta_diff_umolkg" in crm.columns else 0
    crm_out = (
        int((crm["ta_diff_umolkg"].notna() & crm["ta_diff_umolkg_is_outlier"].fillna(False)).sum())
        if "ta_diff_umolkg_is_outlier" in crm.columns and "ta_diff_umolkg" in crm.columns
        else 0
    )
    crm_kept = int(crm_for_correction.shape[0])

    overall_status = (
        "INSUFFICIENT_DATA"
        if overall_n < int(min_crm_n) or pd.isna(overall_corr)
        else (
            "NO_ADJUST"
            if abs(overall_corr) <= float(sop.no_adjust)
            else "FAIL"
            if abs(overall_corr) > float(sop.reject)
            else "ADJUST"
        )
    )

    diagnostics: list[str] = []
    if int(crm_detected.shape[0]) == 0:
        diagnostics.append("No TA CRM or RM rows were detected.")
    if int(crm_detected.shape[0]) > 0 and int(crm.shape[0]) == 0:
        diagnostics.append("CRM rows were detected, but none had numeric TA.")
    if n_crm_missing_ta > 0:
        diagnostics.append(
            f"{n_crm_missing_ta} detected CRM rows had missing or non numeric TA "
            "and were excluded from correction."
        )
    if crm_valid > 0 and crm_kept == 0:
        diagnostics.append("All valid CRM differences were rejected as outliers.")
    if overall_n < int(min_crm_n):
        diagnostics.append(f"Not enough non outlier CRMs to compute a correction: kept N = {overall_n}.")
    if overall_status == "FAIL":
        diagnostics.append("Mean TA difference exceeds the SOP reject threshold, so correction is withheld.")
    if overall_status == "NO_ADJUST":
        diagnostics.append("Mean TA difference is within the SOP no adjust threshold, so correction is forced to 0.0.")
    if not correct_only_samples:
        diagnostics.append(
            "TA correction was allowed for non CRM rows with TA. CRM rows are "
            "still never corrected because they are the basis for the correction."
        )

    n_samples_flagged = int(sample_mask.sum())
    n_samples_ta_missing = int(out.loc[sample_mask, ta_col].isna().sum()) if n_samples_flagged else 0
    n_samples_corrected = int(out.loc[sample_mask, "ta_corrected_available"].sum()) if n_samples_flagged else 0
    n_correction_applied = int(out["ta_correction_applied"].fillna(False).sum())
    n_correction_withheld = int(out["ta_correction_withheld"].fillna(False).sum())

    summary: Dict[str, Any] = {
        "crm_n_detected": int(crm_detected.shape[0]),
        "crm_n_usable": int(crm.shape[0]),
        "crm_n_missing_ta": int(n_crm_missing_ta),
        "crm_n_valid": int(crm_valid),
        "crm_n_outlier": int(crm_out),
        "crm_n_kept": int(crm_kept),
        "overall_n_kept": int(overall_n),
        "overall_corr": overall_corr,
        "overall_sd": overall_sd,
        "overall_se": overall_se,
        "sop_no_adjust": float(sop.no_adjust),
        "sop_reject": float(sop.reject),
        "overall_status": overall_status,
        "n_samples_flagged": n_samples_flagged,
        "n_samples_ta_missing": n_samples_ta_missing,
        "n_samples_corrected": n_samples_corrected,
        "n_ta_correction_applied": n_correction_applied,
        "n_ta_correction_withheld": n_correction_withheld,
        "correct_only_samples": bool(correct_only_samples),
        "require_ta_value_for_crm": bool(require_ta_value_for_crm),
        "group_by": group_by_res,
        "min_crm_n": int(min_crm_n),
        "mad_k": float(mad_k),
        "max_abs_diff": max_abs_diff,
        "crm_batch_used": batch_used,
        "crm_certified_ta_umolkg": ta_cert,
        "crm_reference_source": CRM_REFERENCE_METADATA["source"],
        "diagnostics": diagnostics,
    }

    return out, crm, corr_table, summary


# Columns of crm_repeatability.csv. With a TA-correction group column, it
# follows crm_batch_used.
CRM_REPEATABILITY_COLUMNS: List[str] = [
    "crm_batch_used",
    "parameter",
    "unit",
    "n",
    "mean",
    "sd",
    "certified_value",
    "mean_minus_certified",
    "n_excluded",
]


def crm_repeatability_skip_reason(group_by: Optional[str]) -> Optional[str]:
    """Why crm_repeatability.csv cannot be written for this group column, or None.

    A group column named like one of the table's own non-key columns would
    be overwritten by it, so the table is left out instead.
    """
    if group_by and group_by in CRM_REPEATABILITY_COLUMNS[1:]:
        return (
            f"crm_repeatability.csv was not written: the TA correction group column "
            f"'{group_by}' has the same name as one of that table's columns."
        )
    return None


def crm_repeatability_table(
    df: pd.DataFrame,
    crm_qc: pd.DataFrame,
    ta_col: str,
    group_by: Optional[str] = None,
) -> pd.DataFrame:
    """Repeatability of the CRM runs: one row per CRM batch, group and parameter (#105).

    ``df`` and ``crm_qc`` are the first two frames ``apply_ta_crm_correction``
    returns, and ``group_by`` the group column it used (its summary's
    ``group_by``), so the groups are the TA correction's groups; without one,
    the table groups by batch alone. This grouping is provisional until the
    lab confirms it.

    Only CRM-role rows count. ``n``, ``mean`` and ``sd`` (ddof=1, blank below
    two runs) describe the measured TA, before correction, of the CRM runs
    the correction uses: numeric TA and not an outlier. ``n_excluded``
    counts the group's other detected CRM rows. ``mean_minus_certified`` is
    mean minus certified TA, the opposite sign of ``ta_diff_umolkg``. TA is
    the only parameter with a certified value in Stage QC.

    Raises ``ValueError`` when ``crm_repeatability_skip_reason`` gives a
    reason not to build the table.
    """
    reason = crm_repeatability_skip_reason(group_by)
    if reason is not None:
        raise ValueError(reason)
    # GROUP_BY may be crm_batch_used itself; it is then a key only once.
    keys = ["crm_batch_used", *([group_by] if group_by and group_by != "crm_batch_used" else [])]
    columns = [*keys, *CRM_REPEATABILITY_COLUMNS[1:]]
    detected = df.loc[row_roles.is_crm(df)]
    if detected.empty:
        return pd.DataFrame(columns=columns)

    used = crm_qc.loc[
        crm_qc["ta_diff_umolkg"].notna() & ~_bool_col(crm_qc, "ta_diff_umolkg_is_outlier")
    ]
    values = pd.to_numeric(used[resolve_col(crm_qc, ta_col)], errors="coerce")
    stats = values.groupby([used[k] for k in keys], dropna=False).agg(["count", "mean", "std"])

    groups = detected.groupby(keys, dropna=False, sort=True)
    n_detected = groups.size()
    certified = pd.to_numeric(groups["ta_certified_umolkg"].first(), errors="coerce")
    stats = stats.reindex(n_detected.index)
    n = stats["count"].fillna(0).astype(int)

    table = n_detected.index.to_frame(index=False)
    table["parameter"] = "TA"
    table["unit"] = CRM_REFERENCE_METADATA["unit"]
    table["n"] = n.to_numpy()
    table["mean"] = stats["mean"].to_numpy()
    table["sd"] = stats["std"].to_numpy()
    table["certified_value"] = certified.to_numpy()
    table["mean_minus_certified"] = table["mean"] - table["certified_value"]
    table["n_excluded"] = (n_detected - n).to_numpy()
    return table[columns]


def rm_ta_diff_qc_figure(
    crm_qc: pd.DataFrame,
    sample_tag_col: str,
    sop: TaSop,
    annotate_points: bool = True,
    title: str = "RM Alkalinity Difference",
) -> Optional[Any]:
    """Scatter of analysis number against certified minus measured TA.

    Returns the matplotlib Figure, or None when there is nothing to plot.
    """
    try:
        import matplotlib.pyplot as plt
    except Exception as e:  # pragma: no cover
        die(f"matplotlib is required for plotting. Details: {e}")

    if crm_qc.empty:
        print("INFO: no CRM/RM TA rows to plot; skipping TA plot.")
        return None

    dfp = crm_qc.copy()
    dfp["ta_diff_umolkg"] = pd.to_numeric(dfp["ta_diff_umolkg"], errors="coerce")
    dfp = dfp[dfp["ta_diff_umolkg"].notna()].copy()

    if dfp.empty:
        print("INFO: no numeric TA differences to plot; skipping TA plot.")
        return None

    dfp["analysis_number"] = range(1, len(dfp) + 1)

    exceeds_mask = _bool_col(dfp, "ta_exceeds_sop_reject")
    outlier_mask = _bool_col(dfp, "ta_diff_umolkg_is_outlier")

    exceeds = dfp[exceeds_mask].copy()
    rest = dfp[~exceeds_mask].copy()
    rest_outlier_mask = _bool_col(rest, "ta_diff_umolkg_is_outlier")
    rest_bad = rest[rest_outlier_mask].copy()
    rest_ok = rest[~rest_outlier_mask].copy()

    fig, ax = plt.subplots(figsize=(9.2, 4.9), dpi=170)

    if not rest_ok.empty:
        ax.scatter(rest_ok["analysis_number"], rest_ok["ta_diff_umolkg"], s=56, marker="o",
                   label="RM kept (within SOP)")
    if not rest_bad.empty:
        ax.scatter(rest_bad["analysis_number"], rest_bad["ta_diff_umolkg"], s=72, marker="x",
                   label="RM statistical outlier")
    if not exceeds.empty:
        ax.scatter(exceeds["analysis_number"], exceeds["ta_diff_umolkg"], s=120, marker="x",
                   label=f"RM exceeds SOP (±{float(sop.reject):g})")

    ax.axhline(0.0, linewidth=1.2)
    ax.axhline(+float(sop.no_adjust), linestyle="--", linewidth=1.2,
               label=f"no-adjust ±{float(sop.no_adjust):g} (GOA-ON/Dickson SOP)")
    ax.axhline(-float(sop.no_adjust), linestyle="--", linewidth=1.2)
    ax.axhline(+float(sop.reject), linestyle=":", linewidth=1.6,
               label=f"reject ±{float(sop.reject):g}")
    ax.axhline(-float(sop.reject), linestyle=":", linewidth=1.6)

    ax.set_title(title, fontsize=16, pad=10)
    ax.set_xlabel("Analysis Number", fontsize=12)
    ax.set_ylabel("RM TA Difference (umol/kg)\n(certified - measured)", fontsize=12)
    # light horizontal-only grid: aids reading the difference value without
    # competing with the data or the dotted SOP threshold lines.
    ax.grid(True, axis="y", linestyle="-", linewidth=0.5, color="0.85", alpha=0.8)
    ax.set_axisbelow(True)

    if annotate_points and sample_tag_col in dfp.columns:
        # AUDIT FIX N-4: iterate with zip over the three needed columns instead
        # of DataFrame.iterrows(), which builds a per-row Series. This is a
        # small per-analysis subset so the impact is minor, but zip avoids the
        # Series-construction overhead and the dtype coercion iterrows performs.
        for tag_val, x_val, y_val in zip(
            dfp[sample_tag_col], dfp["analysis_number"], dfp["ta_diff_umolkg"]
        ):
            tag = str(tag_val).strip() if tag_val is not None else ""
            if tag and tag.lower() not in {"nan", "<na>", "none"}:
                ax.annotate(
                    tag,
                    (x_val, y_val),
                    textcoords="offset points",
                    xytext=(6, 4),
                    fontsize=9,
                )

    ymax = float(dfp["ta_diff_umolkg"].abs().max())
    pad = max(2.0, 0.15 * ymax)
    ax.set_ylim(-(ymax + pad), +(ymax + pad))
    ax.legend(frameon=False, fontsize=10, loc="best")
    fig.tight_layout()
    # Detach from pyplot so many runs do not accumulate open figures; the
    # Figure can still be saved.
    plt.close(fig)
    return fig


def write_rm_ta_diff_qc_plot(
    crm_qc: pd.DataFrame,
    out_jpeg: Path,
    sample_tag_col: str,
    sop: TaSop,
    annotate_points: bool = True,
    title: str = "RM Alkalinity Difference",
) -> bool:
    """Save :func:`rm_ta_diff_qc_figure` as a JPEG; False if there was nothing to plot."""
    fig = rm_ta_diff_qc_figure(crm_qc, sample_tag_col, sop, annotate_points=annotate_points, title=title)
    if fig is None:
        return False
    out_jpeg.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_jpeg, format="jpeg", dpi=240, bbox_inches="tight")
    return True

def ta_markdown_report(
    xlsx_path: Path,
    sheet_name: str,
    params: Dict[str, Any],
    ta_summary: Dict[str, Any],
    ta_col_used: str,
    sample_tag_col_used: str,
    group_by: Optional[str],
) -> str:
    """Markdown summary of TA CRM QC."""
    diag_lines = "\n".join([f"- {d}" for d in ta_summary.get("diagnostics", [])]) or "- (none)"

    md = f"""# TA CRM QC Report

**Generated:** {utc_stamp()}
**Workbook:** `{xlsx_path}`
**Sheet:** `{sheet_name}`

## Status
- SOP status: **{ta_summary.get("overall_status")}**
- mean_diff_kept: {fmt(ta_summary.get("overall_corr"), nd=3)} umol/kg
- sd_diff_kept: {fmt(ta_summary.get("overall_sd"), nd=3)} umol/kg
- se_diff_kept: {fmt(ta_summary.get("overall_se"), nd=3)} umol/kg

## Reference material
- CRM batch used: `{ta_summary.get("crm_batch_used")}`
- certified TA used: {fmt(ta_summary.get("crm_certified_ta_umolkg"), nd=3)} umol/kg
- CRM reference source: {ta_summary.get("crm_reference_source")}

## Inputs and policy
- TA column: `{ta_col_used}`
- sample tag column: `{sample_tag_col_used}`
- CRM tag prefix: `{params.get("CRM_TAG_PREFIX")}`
- group_by: `{group_by if group_by else "None"}`
- grouped correction: `{bool(group_by)}`
- correct only samples: `{ta_summary.get("correct_only_samples")}`
- require TA value for detected CRM rows: `{ta_summary.get("require_ta_value_for_crm")}`
- minimum CRM N: `{ta_summary.get("min_crm_n")}`
- MAD k: `{ta_summary.get("mad_k")}`
- max absolute difference threshold: `{ta_summary.get("max_abs_diff")}`
- SOP no adjust threshold: `{ta_summary.get("sop_no_adjust")}` umol/kg
- SOP reject threshold: `{ta_summary.get("sop_reject")}` umol/kg

## Counts
- CRM detected: {ta_summary.get("crm_n_detected")}
- CRM usable: {ta_summary.get("crm_n_usable")}
- CRM missing or non numeric TA: {ta_summary.get("crm_n_missing_ta")}
- CRM valid: {ta_summary.get("crm_n_valid")}
- CRM kept: {ta_summary.get("crm_n_kept")}
- CRM outliers: {ta_summary.get("crm_n_outlier")}
- sample rows detected: {ta_summary.get("n_samples_flagged")}
- sample rows missing TA: {ta_summary.get("n_samples_ta_missing")}
- sample rows with corrected TA available: {ta_summary.get("n_samples_corrected")}
- rows where TA correction was applied: {ta_summary.get("n_ta_correction_applied")}
- rows where TA correction was withheld: {ta_summary.get("n_ta_correction_withheld")}

## Diagnostics
{diag_lines}
"""
    return md


def write_ta_markdown_report(
    out_md: Path,
    xlsx_path: Path,
    sheet_name: str,
    params: Dict[str, Any],
    ta_summary: Dict[str, Any],
    ta_col_used: str,
    sample_tag_col_used: str,
    group_by: Optional[str],
) -> None:
    """Save :func:`ta_markdown_report` to ``out_md``."""
    write_text(out_md, ta_markdown_report(xlsx_path, sheet_name, params, ta_summary, ta_col_used, sample_tag_col_used, group_by))

# =============================================================================
# pH standard QC
# =============================================================================


@dataclass
class PhStdStatusThresholds:
    """pH standard status thresholds."""

    ok: float = 0.02
    warn: float = 0.05

    def __post_init__(self) -> None:
        """Check and convert the thresholds."""
        self.ok = float(self.ok)
        self.warn = float(self.warn)

        if self.ok < 0:
            raise ValueError("PhStdStatusThresholds.ok must be >= 0.")

        if self.warn <= self.ok:
            raise ValueError("PhStdStatusThresholds.warn must be greater than ok.")


def ph_standard_expected(
    buffer: str,
    temp_c: float,
    allow_clamp: bool = False,
) -> tuple[float, bool]:
    """Return expected pH and whether temperature was outside the table range.

    If `allow_clamp` is False, out of range temperatures return nan and True.
    If `allow_clamp` is True, out of range temperatures are clamped to the
    nearest endpoint and still return True.
    """
    b = str(buffer).strip().lower()

    if b not in PH_STD_TABLES:
        die(f"Unknown pH buffer '{buffer}'. Choose from: {list(PH_STD_TABLES.keys())}")

    table = PH_STD_TABLES[b]
    xs = sorted(table.keys())
    temp = float(temp_c)
    out_of_range = temp < xs[0] or temp > xs[-1]

    if out_of_range and not allow_clamp:
        return float("nan"), True

    if temp <= xs[0]:
        return float(table[xs[0]]), True

    if temp >= xs[-1]:
        return float(table[xs[-1]]), True

    for lo, hi in zip(xs[:-1], xs[1:]):
        if lo <= temp <= hi:
            ylo = float(table[lo])
            yhi = float(table[hi])
            w = (temp - lo) / (hi - lo)
            return ylo + w * (yhi - ylo), False

    return float("nan"), True


def ph_status_from_mean(mean_diff: Optional[float], thr: PhStdStatusThresholds) -> str:
    """Map a mean expected minus measured pH residual to status."""
    if mean_diff is None or pd.isna(mean_diff):
        return "INSUFFICIENT_DATA"

    a = abs(float(mean_diff))

    if a <= float(thr.ok):
        return "OK"
    if a <= float(thr.warn):
        return "WARN"
    return "FAIL"


def apply_ph_standard_qc_and_correction(
    df: pd.DataFrame,
    buffer: str,
    ph_col: str,
    temp_col: str,
    sample_tag_col: str,
    group_by: Optional[str],
    mad_k: float,
    max_abs_diff: Optional[float],
    min_std_n: int,
    correct_samples: bool,
    status_thr: PhStdStatusThresholds,
    apply_warn_correction: bool = True,
    allow_temp_clamp: bool = False,
) -> Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, Dict[str, Any]]:
    """Detect pH standard rows, compute pH offset, and optionally correct samples.

    Returns
    -------
        (out, phstd_qc, corr_table, summary)

    ``df`` must carry the ``row_role`` column (``roap.row_roles``); pH
    standard rows are the rows with the Standard role.
    """
    out = df.copy()

    ph_col = resolve_col(out, ph_col)
    temp_col = resolve_col(out, temp_col)
    sample_tag_col = resolve_col(out, sample_tag_col)

    group_by_res: Optional[str] = None
    if group_by and group_by in out.columns:
        group_by_res = resolve_col(out, group_by)

    out[ph_col] = pd.to_numeric(out[ph_col], errors="coerce")
    out[temp_col] = pd.to_numeric(out[temp_col], errors="coerce")

    # Row roles are decided once, from the Tag prefix, before this runs (ADR-0006).
    is_std = row_roles.is_standard(out)
    is_sample = row_roles.is_sample(out)

    out["is_phstd_row"] = is_std.astype("boolean")
    out["is_ph_sample_row"] = is_sample.astype("boolean")

    std_detected = out.loc[out["is_phstd_row"].fillna(False)].copy()
    n_detected = int(std_detected.shape[0])

    std = std_detected[
        std_detected[temp_col].notna() & std_detected[ph_col].notna()
    ].copy()
    n_numeric_temp_and_ph = int(std.shape[0])

    if not std.empty:
        expected_pairs = std[temp_col].map(
            lambda t: ph_standard_expected(
                buffer=buffer,
                temp_c=float(t),
                allow_clamp=allow_temp_clamp,
            )
        )
        std["phstd_expected"] = expected_pairs.map(lambda pair: pair[0])
        std["flag_phstd_temp_outside_table"] = expected_pairs.map(
            lambda pair: pair[1]
        ).astype("boolean")
        std["phstd_diff"] = pd.to_numeric(std["phstd_expected"], errors="coerce") - std[ph_col]
        std["phstd_diff_is_outlier"] = robust_outlier_flags(
            std["phstd_diff"],
            mad_k=mad_k,
            max_abs=max_abs_diff,
            min_n=max(5, int(min_std_n)),
        ).astype("boolean")
    else:
        std["phstd_expected"] = pd.Series(dtype="float64")
        std["flag_phstd_temp_outside_table"] = pd.Series(dtype="boolean")
        std["phstd_diff"] = pd.Series(dtype="float64")
        std["phstd_diff_is_outlier"] = pd.Series(dtype="boolean")

    n_valid = int(std["phstd_diff"].notna().sum()) if "phstd_diff" in std.columns else 0
    n_temp_outside = int(std["flag_phstd_temp_outside_table"].fillna(False).sum()) if "flag_phstd_temp_outside_table" in std.columns else 0
    n_outlier = (
        int((std["phstd_diff"].notna() & std["phstd_diff_is_outlier"].fillna(False)).sum())
        if "phstd_diff" in std.columns and "phstd_diff_is_outlier" in std.columns
        else 0
    )
    std_for_correction = std.loc[
        std["phstd_diff"].notna()
        & ~std["phstd_diff_is_outlier"].fillna(False)
    ].copy()
    n_kept = int(std_for_correction.shape[0])

    corr_table = build_corrections_table(
        std_for_correction,
        group_by=group_by_res,
        diff_col="phstd_diff",
        min_n=min_std_n,
    )

    if group_by_res and group_by_res in corr_table.columns:
        corr_table = corr_table.rename(
            columns={
                "n": "phstd_corr_n",
                "correction": "phstd_corr_value",
                "std": "phstd_corr_sd",
                "sd": "phstd_corr_sd",
                "group_has_min_n": "phstd_corr_group_has_min_n",
            }
        )
        corr_table = _add_standard_error(
            corr_table,
            sd_col="phstd_corr_sd",
            n_col="phstd_corr_n",
            se_col="phstd_corr_se",
        )

    overall_n_kept = int(_first_value(corr_table, "overall_n", 0) or 0)
    overall_corr = _safe_float(_first_value(corr_table, "overall_correction", float("nan")))
    overall_sd = _safe_float(_first_value(corr_table, "overall_sd", float("nan")))
    overall_se = overall_sd / (overall_n_kept ** 0.5) if overall_n_kept > 0 and pd.notna(overall_sd) else float("nan")

    out["phstd_buffer"] = buffer.lower()
    out["phstd_expected"] = pd.Series(pd.NA, index=out.index, dtype="Float64")
    out["phstd_diff"] = pd.Series(pd.NA, index=out.index, dtype="Float64")
    out["phstd_diff_is_outlier"] = pd.Series(pd.NA, index=out.index, dtype="boolean")
    out["flag_phstd_temp_outside_table"] = pd.Series(pd.NA, index=out.index, dtype="boolean")

    if not std.empty:
        out.loc[std.index, "phstd_expected"] = pd.to_numeric(std["phstd_expected"], errors="coerce")
        out.loc[std.index, "phstd_diff"] = pd.to_numeric(std["phstd_diff"], errors="coerce")
        out.loc[std.index, "phstd_diff_is_outlier"] = std["phstd_diff_is_outlier"].astype("boolean")
        out.loc[std.index, "flag_phstd_temp_outside_table"] = std["flag_phstd_temp_outside_table"].astype("boolean")

    out["phstd_correction_raw"] = pd.Series(pd.NA, index=out.index, dtype="Float64")
    out["phstd_correction_level"] = pd.Series(pd.NA, index=out.index, dtype="string")

    if group_by_res and group_by_res in out.columns and group_by_res in corr_table.columns:
        merge_cols = [
            group_by_res,
            "phstd_corr_n",
            "phstd_corr_value",
            "phstd_corr_sd",
            "phstd_corr_group_has_min_n",
        ]
        if "phstd_corr_se" in corr_table.columns:
            merge_cols.append("phstd_corr_se")

        out = out.merge(corr_table[merge_cols], on=group_by_res, how="left")
        group_raw = pd.to_numeric(out["phstd_corr_value"], errors="coerce")
        has_group_corr = group_raw.notna()
        raw = group_raw.fillna(overall_corr)
        out["phstd_correction_raw"] = raw.astype("Float64")
        out["phstd_correction_level"] = pd.Series("overall", index=out.index, dtype="string")
        out.loc[has_group_corr, "phstd_correction_level"] = "group"
    else:
        out["phstd_corr_n"] = overall_n_kept
        out["phstd_corr_value"] = overall_corr
        out["phstd_corr_sd"] = overall_sd
        out["phstd_corr_se"] = overall_se
        out["phstd_corr_group_has_min_n"] = overall_n_kept >= int(min_std_n)
        out["phstd_correction_raw"] = pd.Series(overall_corr, index=out.index, dtype="Float64")
        out["phstd_correction_level"] = pd.Series("overall", index=out.index, dtype="string")

    if overall_n_kept < int(min_std_n) or pd.isna(overall_corr):
        out["phstd_correction_raw"] = pd.NA
        out["phstd_correction_level"] = pd.NA

    out.loc[out["phstd_correction_raw"].isna(), "phstd_correction_level"] = pd.NA

    out["phstd_status"] = (
        out["phstd_correction_raw"]
        .map(lambda v: ph_status_from_mean(v, status_thr))
        .astype("string")
    )

    out["phstd_correction_used"] = pd.to_numeric(
        out["phstd_correction_raw"],
        errors="coerce",
    ).astype("Float64")

    withhold = out["phstd_status"].isin(["FAIL", "INSUFFICIENT_DATA"])
    if not apply_warn_correction:
        withhold = withhold | out["phstd_status"].eq("WARN")

    out.loc[withhold, "phstd_correction_used"] = pd.NA

    sample_mask = out["is_ph_sample_row"].fillna(False).astype(bool)
    corr_used = pd.to_numeric(out["phstd_correction_used"], errors="coerce")
    has_ph = out[ph_col].notna()
    sample_with_ph = sample_mask & has_ph

    out["phstd_correction_applied"] = (
        bool(correct_samples)
        & sample_with_ph
        & corr_used.notna()
    ).astype("boolean")

    out["phstd_correction_withheld"] = (
        sample_with_ph
        & out["phstd_status"].isin(["FAIL", "INSUFFICIENT_DATA", "WARN"])
        & corr_used.isna()
    ).astype("boolean")

    out["ph_corrected_from_phstd"] = pd.Series(
        pd.NA,
        index=out.index,
        dtype="Float64",
    )

    if correct_samples:
        valid = sample_with_ph & corr_used.notna()

        out.loc[valid, "ph_corrected_from_phstd"] = (
            out.loc[valid, ph_col] + corr_used.loc[valid]
        )

        fallback = sample_with_ph & ~valid
        out.loc[fallback, "ph_corrected_from_phstd"] = out.loc[fallback, ph_col]
    else:
        out.loc[sample_with_ph, "ph_corrected_from_phstd"] = out.loc[
            sample_with_ph,
            ph_col,
        ]

    out["ph_corrected_available"] = (
        out["ph_corrected_from_phstd"].notna().astype("boolean")
    )

    overall_status = ph_status_from_mean(
        overall_corr if overall_n_kept >= int(min_std_n) else float("nan"),
        status_thr,
    )

    diagnostics: list[str] = []
    if not correct_samples:
        diagnostics.append("Samples are not corrected because phstd_correct_samples is False.")
    if not apply_warn_correction:
        diagnostics.append("WARN status pH standard corrections are withheld by configuration.")
    if n_detected == 0:
        diagnostics.append("No pH standard rows were detected.")
    if n_numeric_temp_and_ph == 0 and n_detected > 0:
        diagnostics.append("Standard rows were detected, but none had both numeric temperature and numeric pH.")
    if n_temp_outside > 0 and not allow_temp_clamp:
        diagnostics.append("Some pH standard temperatures were outside the buffer table range and were not clamped.")
    if n_temp_outside > 0 and allow_temp_clamp:
        diagnostics.append("Some pH standard temperatures were outside the buffer table range and were clamped to endpoints.")
    if n_valid > 0 and n_kept == 0:
        diagnostics.append("All valid pH standards were rejected as outliers.")
    if overall_n_kept < int(min_std_n):
        diagnostics.append(f"Not enough non outlier standards to compute a correction: kept N = {overall_n_kept}.")
    if overall_status == "FAIL":
        diagnostics.append("Mean pH offset exceeds the FAIL threshold, so correction is withheld.")

    n_samples_flagged = int(sample_mask.sum())
    n_samples_ph_missing = int(out.loc[sample_mask, ph_col].isna().sum()) if n_samples_flagged else 0
    n_samples_ph_corrected_available = int(out.loc[sample_mask, "ph_corrected_available"].sum()) if n_samples_flagged else 0
    n_correction_applied = int(out["phstd_correction_applied"].fillna(False).sum())
    n_correction_withheld = int(out["phstd_correction_withheld"].fillna(False).sum())

    temp_min = _safe_float(std[temp_col].min()) if temp_col in std.columns and not std.empty else float("nan")
    temp_max = _safe_float(std[temp_col].max()) if temp_col in std.columns and not std.empty else float("nan")

    # FIX 4-B: Include the actual out-of-range temperature values in the
    # summary so operators can assess severity (lab at 30°C vs polar sample at
    # -3°C have very different scientific implications). Previously only the
    # count was reported, hiding the magnitude of the range violation.
    _table_temp_min = min(PH_STD_TABLES.get(buffer.lower(), {}).keys(), default=-2)
    _table_temp_max = max(PH_STD_TABLES.get(buffer.lower(), {}).keys(), default=29)
    if temp_col in std.columns and not std.empty:
        _temp_vals = pd.to_numeric(std[temp_col], errors="coerce")
        _outside_mask = _temp_vals.notna() & (
            (_temp_vals < _table_temp_min) | (_temp_vals > _table_temp_max)
        )
        temperature_outside_table_values = sorted(
            _temp_vals[_outside_mask].dropna().tolist()
        )
    else:
        temperature_outside_table_values = []

    summary: Dict[str, Any] = {
        "buffer": buffer.lower(),
        "ph_col_used": ph_col,
        "temp_col_used": temp_col,
        "group_by": group_by_res,
        "n_detected": n_detected,
        "n_numeric_temp_and_ph": n_numeric_temp_and_ph,
        "n_valid": n_valid,
        "n_temp_outside_table": n_temp_outside,
        # FIX 4-B: actual out-of-range temperature values for operator review
        "temperature_outside_table_values": temperature_outside_table_values,
        "n_outlier": n_outlier,
        "n_kept": n_kept,
        "overall_n_kept": overall_n_kept,
        "mean_diff_kept": overall_corr if overall_n_kept >= int(min_std_n) else float("nan"),
        "sd_diff_kept": overall_sd,
        "se_diff_kept": overall_se,
        "overall_status": overall_status,
        "status_ok": float(status_thr.ok),
        "status_warn": float(status_thr.warn),
        "n_samples_flagged": n_samples_flagged,
        "n_samples_ph_missing": n_samples_ph_missing,
        "n_samples_ph_corrected_available": n_samples_ph_corrected_available,
        "n_phstd_correction_applied": n_correction_applied,
        "n_phstd_correction_withheld": n_correction_withheld,
        "apply_warn_correction": bool(apply_warn_correction),
        "allow_temp_clamp": bool(allow_temp_clamp),
        "correct_samples": bool(correct_samples),
        "min_std_n": int(min_std_n),
        "mad_k": float(mad_k),
        "max_abs_diff": max_abs_diff,
        "temperature_min_c": temp_min,
        "temperature_max_c": temp_max,
        "ph_buffer_table_source": PH_STD_REFERENCE_METADATA["source"],
        "ph_buffer_table_temperature_range_c": PH_STD_REFERENCE_METADATA["temperature_range_c"],
        "diagnostics": diagnostics,
    }

    return out, std, corr_table, summary


def phstd_qc_figure(
    phstd_qc: pd.DataFrame,
    sample_tag_col: str,
    diff_col: str,
    outlier_col: str,
    thr_ok: float,
    thr_warn: float,
    annotate_points: bool,
    title: str,
    summary: Dict[str, Any],
) -> Optional[Any]:
    """Scatter of analysis number against expected minus measured pH.

    Returns the matplotlib Figure, or None when there is nothing to plot.
    """
    try:
        import matplotlib.pyplot as plt
    except Exception as e:  # pragma: no cover
        die(f"matplotlib is required for plotting. Details: {e}")

    if phstd_qc.empty:
        # No standard rows to plot is a normal QC outcome (e.g. standards
        # were logged but carry no measured pH/temperature). Skip the plot
        # and signal that nothing was written rather than aborting the run.
        print("INFO: no pH standard rows to plot; skipping pH-standard plot.")
        return None

    dfp = phstd_qc.copy()
    dfp[diff_col] = pd.to_numeric(dfp[diff_col], errors="coerce")
    dfp = dfp[dfp[diff_col].notna()].copy()

    if dfp.empty:
        print(
            "INFO: no numeric pH differences to plot "
            "(standards present but missing pH/temp); skipping plot."
        )
        return None

    dfp["analysis_number"] = range(1, len(dfp) + 1)
    outlier_mask = _bool_col(dfp, outlier_col)

    # AUDIT FIX: mark points by whether they EXCEED the drawn acceptance
    # threshold (|diff| > thr_ok), not only by the MAD statistical flag. The
    # previous version flagged the statistically most-distant point as the
    # "outlier" while ignoring the +/- thr_ok lines it draws — so a point that
    # actually breached the tolerance could be shown as "kept" and a point
    # comfortably within tolerance shown as the "outlier". This mirrors the TA
    # plot, which already separates a threshold-exceeds category.
    diff_abs = dfp[diff_col].abs()
    exceeds_mask = diff_abs > float(thr_ok)

    exceeds = dfp[exceeds_mask].copy()
    rest = dfp[~exceeds_mask].copy()
    rest_outlier_mask = _bool_col(rest, outlier_col)
    rest_bad = rest[rest_outlier_mask].copy()
    rest_ok = rest[~rest_outlier_mask].copy()

    fig, ax = plt.subplots(figsize=(9.2, 4.9), dpi=170)

    if not rest_ok.empty:
        ax.scatter(rest_ok["analysis_number"], rest_ok[diff_col], s=58, marker="o",
                   label="Std kept (within tolerance)")
    if not rest_bad.empty:
        ax.scatter(rest_bad["analysis_number"], rest_bad[diff_col], s=92, marker="x",
                   label="Std statistical outlier")
    if not exceeds.empty:
        ax.scatter(exceeds["analysis_number"], exceeds[diff_col], s=120, marker="x",
                   label=f"Std exceeds tolerance (±{thr_ok:g})")

    ax.axhline(0.0, linewidth=1.2)
    ax.axhline(+thr_ok, linestyle="--", linewidth=1.2,
               label=f"acceptance ±{thr_ok:g} (GOA-ON/Dickson SOP)")
    ax.axhline(-thr_ok, linestyle="--", linewidth=1.2)
    ax.axhline(+thr_warn, linestyle=":", linewidth=1.6,
               label=f"warning ±{thr_warn:g}")
    ax.axhline(-thr_warn, linestyle=":", linewidth=1.6)

    ax.set_title(title, fontsize=18, pad=10)
    ax.set_xlabel("Analysis Number", fontsize=12)
    ax.set_ylabel("pH Difference\n(expected - measured)", fontsize=12)
    ax.grid(True, axis="y", linestyle="-", linewidth=0.5, color="0.85", alpha=0.8)
    ax.set_axisbelow(True)

    if annotate_points and sample_tag_col in dfp.columns:
        # AUDIT FIX N-4: see the TA plot above — iterate with zip over the
        # needed columns instead of DataFrame.iterrows().
        for tag_val, x_val, y_val in zip(
            dfp[sample_tag_col], dfp["analysis_number"], dfp[diff_col]
        ):
            tag = str(tag_val).strip() if tag_val is not None else ""
            if tag and tag.lower() not in {"nan", "<na>", "none"}:
                ax.annotate(
                    tag,
                    (x_val, y_val),
                    textcoords="offset points",
                    xytext=(6, 4),
                    fontsize=10,
                )

    box = (
        f"N_detected={summary.get('n_detected','?')}, N_valid={summary.get('n_valid','?')}\n"
        f"N_kept={summary.get('n_kept','?')}, N_outlier={summary.get('n_outlier','?')}\n"
        f"mean_kept={fmt(summary.get('mean_diff_kept'), nd=4)}, sd_kept={fmt(summary.get('sd_diff_kept'), nd=4)}\n"
        f"status={summary.get('overall_status','?')}"
    )
    ax.text(
        0.99,
        0.02,
        box,
        transform=ax.transAxes,
        ha="right",
        va="bottom",
        fontsize=10,
        bbox=dict(boxstyle="round,pad=0.35", fc="white", ec="0.6", alpha=0.95),
    )

    ymax = float(dfp[diff_col].abs().max())
    pad = max(0.01, 0.20 * ymax)
    ax.set_ylim(-(ymax + pad), +(ymax + pad))
    ax.legend(frameon=False, fontsize=10, loc="best")
    fig.tight_layout()
    # Detach from pyplot so many runs do not accumulate open figures; the
    # Figure can still be saved.
    plt.close(fig)
    return fig


def write_phstd_qc_plot(
    phstd_qc: pd.DataFrame,
    out_jpeg: Path,
    sample_tag_col: str,
    diff_col: str,
    outlier_col: str,
    thr_ok: float,
    thr_warn: float,
    annotate_points: bool,
    title: str,
    summary: Dict[str, Any],
) -> bool:
    """Save :func:`phstd_qc_figure` as a JPEG; False if there was nothing to plot."""
    fig = phstd_qc_figure(phstd_qc, sample_tag_col, diff_col, outlier_col, thr_ok, thr_warn, annotate_points, title, summary)
    if fig is None:
        return False
    out_jpeg.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_jpeg, format="jpeg", dpi=240, bbox_inches="tight")
    return True

def phstd_markdown_report(
    xlsx_path: Path,
    sheet_name: str,
    params: Dict[str, Any],
    ph_summary: Dict[str, Any],
) -> str:
    """Markdown summary of pH standard QC."""
    diag_lines = "\n".join([f"- {d}" for d in ph_summary.get("diagnostics", [])]) or "- (none)"

    md = f"""# pH Standard QC Report

**Generated:** {utc_stamp()}
**Workbook:** `{xlsx_path}`
**Sheet:** `{sheet_name}`
**Buffer:** `{ph_summary.get("buffer")}`
**Standard tag prefix:** `{params.get("STANDARD_TAG_PREFIX")}`

## Status
- Overall status: **{ph_summary.get("overall_status")}**
- mean_diff_kept: {fmt(ph_summary.get("mean_diff_kept"), nd=4)}
- sd_diff_kept: {fmt(ph_summary.get("sd_diff_kept"), nd=4)}
- se_diff_kept: {fmt(ph_summary.get("se_diff_kept"), nd=4)}

## Reference table
- pH buffer table source: {ph_summary.get("ph_buffer_table_source")}
- table temperature range: {ph_summary.get("ph_buffer_table_temperature_range_c")} deg C
- expected pH method: table lookup with linear temperature interpolation, not a full buffer composition model
- temperature clamping allowed: `{ph_summary.get("allow_temp_clamp")}`
- standard temperature range observed: {fmt(ph_summary.get("temperature_min_c"), nd=2)} to {fmt(ph_summary.get("temperature_max_c"), nd=2)} deg C

## Inputs and policy
- pH column: `{ph_summary.get("ph_col_used")}`
- temperature column: `{ph_summary.get("temp_col_used")}`
- group_by: `{ph_summary.get("group_by") if ph_summary.get("group_by") else "None"}`
- minimum standard N: `{ph_summary.get("min_std_n")}`
- MAD k: `{ph_summary.get("mad_k")}`
- max absolute difference threshold: `{ph_summary.get("max_abs_diff")}`
- OK threshold: `{ph_summary.get("status_ok")}`
- WARN threshold: `{ph_summary.get("status_warn")}`
- correct samples: `{ph_summary.get("correct_samples")}`
- apply WARN correction: `{ph_summary.get("apply_warn_correction")}`

## Counts
- detected: {ph_summary.get("n_detected")}
- numeric temperature and pH: {ph_summary.get("n_numeric_temp_and_ph")}
- valid: {ph_summary.get("n_valid")}
- temperature outside table: {ph_summary.get("n_temp_outside_table")}
- kept: {ph_summary.get("n_kept")}
- outliers: {ph_summary.get("n_outlier")}
- sample rows detected: {ph_summary.get("n_samples_flagged")}
- sample rows missing pH: {ph_summary.get("n_samples_ph_missing")}
- sample rows with corrected or original pH available: {ph_summary.get("n_samples_ph_corrected_available")}
- rows where pH correction was applied: {ph_summary.get("n_phstd_correction_applied")}
- rows where pH correction was withheld: {ph_summary.get("n_phstd_correction_withheld")}

## Diagnostics
{diag_lines}
"""
    return md


def write_phstd_markdown_report(
    out_md: Path,
    xlsx_path: Path,
    sheet_name: str,
    params: Dict[str, Any],
    ph_summary: Dict[str, Any],
) -> None:
    """Save :func:`phstd_markdown_report` to ``out_md``."""
    write_text(out_md, phstd_markdown_report(xlsx_path, sheet_name, params, ph_summary))


# =============================================================================
# Stage run (#42)
# =============================================================================

NOTEBOOK = "02_ta_ph_qc"

# Defaults for the notebook 02 parameters that change what Stage QC computes
# or writes. Kept equal to the notebook's parameters cell by a test.
QC_RUN_DEFAULTS: Dict[str, Any] = {
    "HTML_MAX_ROWS": None,
    "WRITE_DERIVED_CSV": True,
    "WRITE_HTML_TABLE": True,
    "WRITE_PLOTS": True,
    "TA_COL": "ta",
    "PH_COL": "pH_lab",
    "PH_TEMP_COL": "temp_lab",
    "SAMPLE_TAG_COL": "sample_tag",
    "ROW_ROLE_PREFIXES": {"CRM": "RM", "STANDARD": "TRIS"},
    "CRM_CORRECT_TA": True,
    "CRM_BATCH": "213",
    "CRM_TA_OVERRIDE": None,
    "NO_REQUIRE_TA_FOR_CRM": False,
    "GROUP_BY": None,
    "MIN_CRM_N": 2,
    "TA_MAD_K": 3.5,
    "TA_MAX_ABS_DIFF": 20.0,
    "CORRECT_CRM_TOO": False,
    "TA_NO_ADJUST": 2.0,
    "TA_REJECT": 20.0,
    "TA_PLOT_TITLE": "RM Alkalinity Difference",
    "TA_PLOT_NO_LABELS": False,
    "PHSTD_QC": True,
    "PH_BUFFER": "tris",
    "PHSTD_CORRECT_SAMPLES": False,
    "MIN_PHSTD_N": 2,
    "PH_MAD_K": 3.5,
    "PH_MAX_ABS_DIFF": 0.03,
    "PH_OK": 0.02,
    "PH_WARN": 0.05,
    "PH_PLOT_TITLE": "TRIS pH Difference",
    "PH_PLOT_NO_LABELS": False,
}

_BOOL_PARAMETERS = (
    "WRITE_DERIVED_CSV", "WRITE_HTML_TABLE", "WRITE_PLOTS", "CRM_CORRECT_TA",
    "NO_REQUIRE_TA_FOR_CRM", "CORRECT_CRM_TOO", "PHSTD_QC", "PHSTD_CORRECT_SAMPLES",
    "TA_PLOT_NO_LABELS", "PH_PLOT_NO_LABELS",
)


def qc_run_parameters(params: Optional[Mapping[str, Any]] = None) -> Dict[str, Any]:
    """Stage QC's run parameters: ``QC_RUN_DEFAULTS`` overridden by ``params``.

    Keys outside ``QC_RUN_DEFAULTS`` are ignored. Booleans and numbers are
    normalised from their notebook or YAML spellings. Raises ``ValueError``
    for a value Stage QC cannot use; an unreadable boolean stops with
    ``SystemExit``.
    """
    p = {**QC_RUN_DEFAULTS, **{k: v for k, v in (params or {}).items() if k in QC_RUN_DEFAULTS}}
    for key in _BOOL_PARAMETERS:
        p[key] = as_bool(p[key])
    p["HTML_MAX_ROWS"] = None if is_none_like(p["HTML_MAX_ROWS"]) else int(p["HTML_MAX_ROWS"])
    p["PH_BUFFER"] = str(p["PH_BUFFER"]).strip().lower()

    if int(p["MIN_CRM_N"]) < 1:
        raise ValueError(f"MIN_CRM_N must be >= 1, got {p['MIN_CRM_N']}")
    if int(p["MIN_PHSTD_N"]) < 1:
        raise ValueError(f"MIN_PHSTD_N must be >= 1, got {p['MIN_PHSTD_N']}")
    if float(p["TA_REJECT"]) <= float(p["TA_NO_ADJUST"]):
        raise ValueError(
            "TA_REJECT must be greater than TA_NO_ADJUST. "
            f"Got TA_REJECT={p['TA_REJECT']}, TA_NO_ADJUST={p['TA_NO_ADJUST']}"
        )
    if float(p["PH_WARN"]) <= float(p["PH_OK"]):
        raise ValueError(f"PH_WARN must be greater than PH_OK. Got PH_WARN={p['PH_WARN']}, PH_OK={p['PH_OK']}")
    try:
        p["ROW_ROLE_PREFIXES"] = {
            role.value: prefix for role, prefix in row_roles.parse_prefixes(p["ROW_ROLE_PREFIXES"]).items()
        }
    except (ValueError, AttributeError) as exc:
        raise ValueError(f"Invalid ROW_ROLE_PREFIXES {p['ROW_ROLE_PREFIXES']!r}: {exc}") from exc
    if p["PH_BUFFER"] not in {"tris", "amp", "bis"}:
        raise ValueError(f"PH_BUFFER must be one of tris, amp, or bis. Got: {p['PH_BUFFER']}")
    if not p["WRITE_DERIVED_CSV"]:
        raise ValueError("WRITE_DERIVED_CSV must be True when running the full pipeline.")
    return p


def resolve_qc_column(
    df: pd.DataFrame,
    param: str,
    configured: str,
    user_aliases: Optional[Mapping[str, List[str]]] = None,
) -> str:
    """Return the column Stage QC reads for ``param`` (``TA_COL``, ``PH_COL``, ...).

    The configured name wins when it matches a column. Otherwise, when the
    configured name is one of the parameter's raw-input synonyms
    (``schema.QC_RAW_SYNONYMS`` plus the user aliases of its canonical),
    exactly one column of that group must be present and is used. Corrected
    and derived columns are never substituted. Zero or several candidates,
    or a configured name outside the group that matches nothing, stop the run.
    """
    from .schema import QC_RAW_SYNONYMS

    found = first_existing(df, [configured])
    if found is not None:
        return found
    canonical, synonyms = QC_RAW_SYNONYMS[param]
    group = [*synonyms, *(user_aliases or {}).get(canonical, [])]
    if canonical_colname(configured) not in {canonical_colname(name) for name in group}:
        return resolve_col(df, configured)
    present: List[str] = []
    for name in group:
        col = first_existing(df, [name])
        if col is not None and col not in present:
            present.append(col)
    if len(present) == 1:
        return present[0]
    raise SystemExit(
        f"ERROR: {param} column {configured!r} not found, and "
        + (
            f"several raw synonyms are present: {present}. Set {param} to one of them."
            if present
            else f"none of its raw synonyms {group} is present. Available columns: {list(df.columns)}"
        )
    )


def qc_column_params(p: Mapping[str, Any]) -> List[str]:
    """Return the column parameters Stage QC resolves on each sheet, given run parameters ``p``."""
    used = ["SAMPLE_TAG_COL"]
    if p["CRM_CORRECT_TA"]:
        used.append("TA_COL")
    if p["PHSTD_QC"]:
        used += ["PH_COL", "PH_TEMP_COL"]
    return used


def sample_type_columns(user_aliases: Optional[Mapping[str, List[str]]] = None) -> List[str]:
    """Return the ``sample_type`` columns Stage QC checks declared Row roles in."""
    from .schema import DEFAULT_CONFIG as SCHEMA_DEFAULTS

    return [
        *SCHEMA_DEFAULTS["canonical_candidates"]["sample_type"],
        *(user_aliases or {}).get("sample_type", []),
    ]


def _max_abs(value: Any) -> Optional[float]:
    return None if is_none_like(value) or float(value) == 0 else float(value)


def run(
    sheets: Mapping[str, pd.DataFrame],
    stage_config: "StageConfig",
    params: Optional[Mapping[str, Any]] = None,
    *,
    source: Optional[str] = None,
) -> StageResult:
    """Run Stage QC (TA CRM QC + pH-standard QC) on a workbook's sheets; no disk IO.

    A row whose ``sample_type`` declares a CRM or Standard that its Tag
    prefix does not give stops the run before any correction
    (:func:`roap.row_roles.check_declared_row_roles`).

    Parameters
    ----------
    sheets : Mapping of str to pandas.DataFrame
        Each sheet's rows by sheet name, as read from the workbook (for
        example with ``roap.common.read_excel_sheets``).
    stage_config : StageConfig
        The Stage QC config, from ``load_stage_config("qc", ...)``. The CRM
        Certified values come from its ``crm_certified_values`` (loaded with
        ``StageConfig.load_crm_values``); None uses the in-code table.
    params : Mapping of str to Any, optional
        Notebook 02's parameters (see :func:`qc_run_parameters`). The
        config's ``parameters:`` block takes precedence over them.
    source : str, optional
        The workbook's path, a label for the reports, the manifest and the
        run bundle.

    Returns
    -------
    StageResult
        The ``"qc"`` result. Each sheet's files sit under
        ``sheet_<safe name>/``: ``data/derived.csv`` (the sheet with its
        ``row_role`` column and corrections, the input of Stage 1A, held in
        ``tables`` so it is saved as CSV only), the TA CRM and pH-standard
        QC tables under ``qc/``, their reports under ``reports/`` and their
        figures under ``figures/``.

    Raises
    ------
    ValueError
        If ``stage_config`` is another Stage's config or a parameter is
        unusable. :class:`roap.row_roles.DeclaredRoleMismatchError`, a
        ``ValueError``, if a declared Row role contradicts the Tag prefix.
    SystemExit
        If a QC column cannot be resolved, a boolean parameter cannot be
        read, the CRM batch has no Certified value, or a CRM row has no
        numeric TA (unless ``NO_REQUIRE_TA_FOR_CRM`` is set).

    See Also
    --------
    roap.pipeline.run_pipeline : Runs this Stage, then Stages 1A to 4.

    Examples
    --------
    >>> from roap import qc_ta_ph
    >>> from roap.common import read_excel_sheets
    >>> from roap.stage_config import load_stage_config
    >>> config = load_stage_config("qc")
    >>> values = config.load_crm_values("configs/crm_certified_values.yaml")
    >>> sheets = read_excel_sheets("examples/example_data.xlsx", 0)
    >>> result = qc_ta_ph.run(sheets, config, source="examples/example_data.xlsx")
    >>> derived = result.tables["sheet_oa_data/data/derived.csv"]
    >>> derived["row_role"].value_counts().sort_index().to_dict()
    {'CRM': 4, 'SAMPLE': 20, 'STANDARD': 3}
    """
    if stage_config.stage != "qc":
        raise ValueError(f"Stage QC needs the qc config, got {stage_config.stage}.")
    # The config file's `parameters:` block overrides ``params``, the same
    # file-over-notebook precedence notebook 02 applies to its globals.
    p = qc_run_parameters({**(params or {}), **(stage_config.config.get("parameters") or {})})
    workbook = Path(source) if source is not None else Path("workbook.xlsx")
    crm_values = stage_config.crm_certified_values if p["CRM_CORRECT_TA"] else None
    buffer_slug = safe_sheet_name(p["PH_BUFFER"])
    sop = TaSop(no_adjust=float(p["TA_NO_ADJUST"]), reject=float(p["TA_REJECT"]))
    ph_thr = PhStdStatusThresholds(ok=float(p["PH_OK"]), warn=float(p["PH_WARN"]))
    prefixes = p["ROW_ROLE_PREFIXES"]
    report_params = {
        "CRM_TAG_PREFIX": prefixes["CRM"],
        "CRM_BATCH": p["CRM_BATCH"],
        "PH_BUFFER": p["PH_BUFFER"],
        "STANDARD_TAG_PREFIX": prefixes["STANDARD"],
    }
    user_aliases = stage_config.schema_aliases
    sample_type_cols = sample_type_columns(user_aliases)

    result = StageResult(
        stage="qc",
        input_file=source,
        config_files=[stage_config.source, stage_config.crm_values_source, stage_config.aliases_source],
        bundle_name=NOTEBOOK,
    )
    sheet_summaries: Dict[str, Dict[str, Any]] = {}
    resolved_columns: Dict[str, Dict[str, str]] = {}

    for sheet_name, raw in sheets.items():
        df = normalize_columns(raw)
        safe_sheet = safe_sheet_name(str(sheet_name))
        root = f"sheet_{safe_sheet}"
        # Each sheet may use different headers, so the columns are resolved
        # per sheet and recorded in the manifest.
        cols = {param: resolve_qc_column(df, param, p[param], user_aliases) for param in qc_column_params(p)}
        resolved_columns[str(sheet_name)] = cols
        tag_param = cols["SAMPLE_TAG_COL"]

        df_out = df.copy()
        # A row declared CRM/Standard in sample_type (or an alias of it) whose
        # Tag gives another role stops the run before any correction (#17).
        row_roles.check_declared_row_roles(
            df_out,
            prefixes,
            tag_col=resolve_col(df_out, tag_param),
            sample_type_cols=sample_type_cols,
            where=f"sheet {str(sheet_name)!r}",
        )
        # Decide each row's role once, from the Tag prefix (ADR-0006); every
        # later Stage reads the row_role column instead of re-deriving it.
        df_out[row_roles.ROW_ROLE_COL] = row_roles.assign_row_roles(
            df_out, prefixes, tag_col=resolve_col(df_out, tag_param)
        )
        role_counts = row_roles.summarize_row_roles(df_out, tag_col=resolve_col(df_out, tag_param))
        ta_summary: Dict[str, Any] = {}
        ph_summary: Dict[str, Any] = {}

        if p["CRM_CORRECT_TA"]:
            df_out, crm_qc, ta_corr_table, ta_summary = apply_ta_crm_correction(
                df=df_out,
                ta_col=cols["TA_COL"],
                sample_tag_col=tag_param,
                crm_batch=p["CRM_BATCH"],
                crm_ta_override=p["CRM_TA_OVERRIDE"],
                group_by=p["GROUP_BY"],
                require_ta_value_for_crm=not p["NO_REQUIRE_TA_FOR_CRM"],
                min_crm_n=int(p["MIN_CRM_N"]),
                mad_k=float(p["TA_MAD_K"]),
                max_abs_diff=_max_abs(p["TA_MAX_ABS_DIFF"]),
                correct_only_samples=not p["CORRECT_CRM_TOO"],
                sop=sop,
                crm_values=crm_values,  # AUDIT FIX N-1
            )
            result.tables[f"{root}/qc/ta_crm_qc.csv"] = crm_qc
            result.tables[f"{root}/qc/ta_corrections.csv"] = ta_corr_table
            skip_reason = crm_repeatability_skip_reason(ta_summary["group_by"])
            if skip_reason is None:
                result.tables[f"{root}/qc/crm_repeatability.csv"] = crm_repeatability_table(
                    df_out, crm_qc, ta_col=cols["TA_COL"], group_by=ta_summary["group_by"]
                )
            else:
                ta_summary["diagnostics"].append(skip_reason)
            result.reports[f"{root}/reports/ta_crm_report.md"] = ta_markdown_report(
                xlsx_path=workbook,
                sheet_name=str(sheet_name),
                params=report_params,
                ta_summary=ta_summary,
                ta_col_used=cols["TA_COL"],
                sample_tag_col_used=resolve_col(df, tag_param),
                group_by=p["GROUP_BY"],
            )
            if p["WRITE_PLOTS"] and tag_param in crm_qc.columns:
                fig = rm_ta_diff_qc_figure(
                    crm_qc=crm_qc,
                    sample_tag_col=resolve_col(crm_qc, tag_param),
                    sop=sop,
                    annotate_points=not p["TA_PLOT_NO_LABELS"],
                    title=str(p["TA_PLOT_TITLE"]),
                )
                if fig is not None:
                    result.figures[f"{root}/figures/rm_ta_diff_qc.jpeg"] = fig

        if p["PHSTD_QC"]:
            df_out, phstd_qc, ph_corr_table, ph_summary = apply_ph_standard_qc_and_correction(
                df=df_out,
                buffer=p["PH_BUFFER"],
                ph_col=cols["PH_COL"],
                temp_col=cols["PH_TEMP_COL"],
                sample_tag_col=tag_param,
                group_by=p["GROUP_BY"],
                mad_k=float(p["PH_MAD_K"]),
                max_abs_diff=_max_abs(p["PH_MAX_ABS_DIFF"]),
                min_std_n=int(p["MIN_PHSTD_N"]),
                correct_samples=p["PHSTD_CORRECT_SAMPLES"],
                status_thr=ph_thr,
            )
            result.tables[f"{root}/qc/phstd_qc_{buffer_slug}.csv"] = phstd_qc
            result.tables[f"{root}/qc/phstd_corrections_{buffer_slug}.csv"] = ph_corr_table
            result.reports[f"{root}/reports/phstd_report_{buffer_slug}.md"] = phstd_markdown_report(
                xlsx_path=workbook, sheet_name=str(sheet_name), params=report_params, ph_summary=ph_summary
            )
            # Plot only usable standards (numeric expected-minus-measured
            # diffs); with none there is nothing to draw.
            plottable = (
                "phstd_diff" in phstd_qc.columns
                and pd.to_numeric(phstd_qc["phstd_diff"], errors="coerce").notna().any()
            )
            if p["WRITE_PLOTS"] and plottable and tag_param in phstd_qc.columns:
                fig = phstd_qc_figure(
                    phstd_qc=phstd_qc,
                    sample_tag_col=resolve_col(phstd_qc, tag_param),
                    diff_col="phstd_diff",
                    outlier_col="phstd_diff_is_outlier",
                    thr_ok=float(ph_thr.ok),
                    thr_warn=float(ph_thr.warn),
                    annotate_points=not p["PH_PLOT_NO_LABELS"],
                    title=str(p["PH_PLOT_TITLE"]),
                    summary=ph_summary,
                )
                if fig is not None:
                    result.figures[f"{root}/figures/phstd_diff_qc_{buffer_slug}.jpeg"] = fig

        # derived.csv is the file Stage 1A reads. It keeps the plain
        # DataFrame.to_csv layout it always had, so it is a table here.
        result.tables[f"{root}/data/derived.csv"] = df_out
        if p["WRITE_HTML_TABLE"]:
            result.texts[f"{root}/tables/table.html"] = html_table(
                df_out, p["HTML_MAX_ROWS"], f"{workbook.stem} - sheet {sheet_name} (derived)"
            )

        sheet_summaries[str(sheet_name)] = {
            "sheet_name": str(sheet_name),
            "sheet_safe_name": safe_sheet,
            "row_role_counts": role_counts,
            "ta_summary": ta_summary,
            "ph_summary": ph_summary,
            "root": root,
            "derived_csv": f"{root}/data/derived.csv",
        }

    result.manifest = {
        "notebook": NOTEBOOK,
        "generated_utc": utc_stamp(),
        "input_xlsx": source,
        "config": {
            "config_path": stage_config.source,
            "crm_values_path": stage_config.crm_values_source if p["CRM_CORRECT_TA"] else None,
            "parameter_keys": sorted((stage_config.config.get("parameters") or {}).keys()),
            "warnings": list(stage_config.warnings),
        },
        "schema_aliases": stage_config.aliases_provenance(),
        "resolved_columns": resolved_columns,
        "parameters": {
            **p,
            "CRM_VALUES_SOURCE": "yaml_file" if crm_values is not None else "in_code_fallback",
            "PH_BUFFER_FILE_SLUG": buffer_slug,
        },
        "sheets_processed": list(sheets.keys()),
        "derived_csv_by_sheet": {name: info["derived_csv"] for name, info in sheet_summaries.items()},
        "sheet_summaries": sheet_summaries,
        "package_versions": package_versions(),
    }
    return result


def anchor_manifest_paths(result: StageResult, out_dir: Path) -> None:
    """Make the per-sheet paths in a Stage QC manifest absolute under ``out_dir``.

    ``run`` records them relative to the output directory it does not know;
    the manifest has always held absolute paths.
    """
    out_dir = Path(out_dir)
    summaries = result.manifest["sheet_summaries"]
    for info in summaries.values():
        info["root"] = str(out_dir / info["root"])
        info["derived_csv"] = str(out_dir / info["derived_csv"])
    result.manifest["derived_csv_by_sheet"] = {name: info["derived_csv"] for name, info in summaries.items()}
    result.manifest["output_root"] = str(out_dir)
