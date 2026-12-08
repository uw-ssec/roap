"""SDG 14.3.1 data sheet from the Stage 4 QC-flag export (#20).

GOA-ON asks for discrete (bottle) data to go to IOC-UNESCO's SDG 14.3.1 Data
Portal (https://oa.iode.org). ``build_sdg1431_sheet`` turns the QC-flag export
(``data/analysis_ready_export.csv``, see ``roap.qc_flag_export``) into the
portal's data sheet: a subset of the columns of its ``Example
Template_discrete`` sheet, one row per Sample row, measured values only, pH on
the total scale only, and a blank cell for every missing value (the portal
defines no missing-value code). ``write_sdg1431_xlsx`` writes it as an Excel
sheet with the cell types the portal's upload rules ask for. No Stage calls
this module.
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import openpyxl
import pandas as pd

__all__ = [
    "COLUMN_MAP",
    "MEASURED_PH_SOURCES",
    "MEASURED_TA_SOURCES",
    "UNITS",
    "build_sdg1431_sheet",
    "write_sdg1431_xlsx",
]

# Data-sheet column -> QC-flag export column, in sheet order. DATE_UTC and
# TIME_UTC both come from sample_date. No calculated parameter is exported.
COLUMN_MAP: dict[str, str] = {
    "MOORING_NAME": "cruise_id",
    "LATITUDE": "latitude_deg",
    "LONGITUDE": "longitude_deg",
    "DATE_UTC": "sample_date",
    "TIME_UTC": "sample_date",
    "DEPTH_SAMPLING": "depth_m",
    "CTDTMP": "temperature_insitu_c",
    "CTDTMP FLAG": "temperature_insitu_c_qc_flag",
    "CTDSAL": "salinity",
    "CTDSAL FLAG": "salinity_qc_flag",
    "ALKALI": "ta_best_umolkg",
    "ALKALI FLAG": "ta_best_umolkg_qc_flag",
    "PH_TOT": "ph_best",
    "PH_TOT FLAG": "ph_best_qc_flag",
    "PH_TMP": "temperature_measurement_c",
}

# Row 2 of the sheet; a column not listed here has no unit text.
UNITS: dict[str, str] = {
    "LATITUDE": "decimal degrees",
    "LONGITUDE": "decimal degrees",
    "DEPTH_SAMPLING": "meters",
    "CTDTMP": "decimal C",
    "CTDSAL": "PSU",
    "ALKALI": "umol/kg",
    "PH_TOT": "total scale",
    "PH_TMP": "decimal C",
}

# ta_best_source / ph_best_source hold the name of the column a row's best value
# came from: Stage 1B's ta_precedence and ph_precedence lists
# (stage1b.STAGE1B_DEFAULTS), coalesced by common.coalesce_numeric_series. Every
# name below is a measured value (schema.py aliases them to the measured
# ta_umol_kg / ph_observed canonicals), possibly corrected against a CRM or a
# pH standard. The last entries of those lists, ta_best_umolkg and ph_best, are
# a previous run's best value of unknown origin, so they are not listed; nor is
# any name a user config adds.
MEASURED_TA_SOURCES: frozenset[str] = frozenset({
    "ta_corrected_umolkg",
    "ta_corrected",
    "ta_umol_kg",
    "ta_umolkg",
    "ta",
    "TA",
})
MEASURED_PH_SOURCES: frozenset[str] = frozenset({
    "ph_after_phstd_qc",
    "ph_corrected_from_phstd",
    "pH_corrected_from_std",
    "ph_observed",
    "pH_lab",
    "ph_lab",
    "pH",
    "ph",
})

_TOTAL_SCALE = "total"
_MISSING = -999
_MISSING_TEXT = str(_MISSING)
_MISSING_FLAG = 9
# The QC-flag export's sample_date format (qc_flag_export._DATE_FORMAT).
_EXPORT_DATE_FORMAT = "%Y-%m-%dT%H:%M:%SZ"
_FLAG_COLUMNS = tuple(name for name in COLUMN_MAP if name.endswith(" FLAG"))
_REQUIRED_COLUMNS = tuple(
    dict.fromkeys([*COLUMN_MAP.values(), "ta_best_source", "ph_best_source", "ph_best_scale_norm"])
)


def _text(series: pd.Series) -> pd.Series:
    """Stripped text with -999 and blanks as missing (None)."""
    text = series.astype("string").str.strip()
    keep = text.notna() & text.ne("") & text.ne(_MISSING_TEXT)
    return text.astype(object).where(keep, None)


def _number(series: pd.Series) -> pd.Series:
    values = pd.to_numeric(series, errors="coerce").astype("float64")
    return values.where(values != _MISSING)


def build_sdg1431_sheet(export: pd.DataFrame) -> pd.DataFrame:
    """Build the SDG 14.3.1 data sheet from the Stage 4 QC-flag export.

    Returns one row per ``export`` row, in order, with the ``COLUMN_MAP`` columns.
    Missing values (``-999``, blank, not a number) are missing cells; flags pass
    through, except that a TA or pH value whose source is not measured is
    blanked and flagged 9. TIME_UTC is blank everywhere when every dated row is
    at 00:00:00 (the input carried dates only). Raises ``ValueError`` when a
    needed column is absent, or when an exported pH is not on the total scale.
    ``export`` is not changed.
    """
    missing = [name for name in _REQUIRED_COLUMNS if name not in export.columns]
    if missing:
        raise ValueError("QC-flag export is missing required column(s): " + ", ".join(missing))

    frame = export.reset_index(drop=True)
    out: dict[str, pd.Series] = {}
    for name, source in COLUMN_MAP.items():
        if name == "MOORING_NAME":
            out[name] = _text(frame[source])
        elif name in _FLAG_COLUMNS:
            out[name] = pd.to_numeric(frame[source]).astype("int64")
        elif name not in ("DATE_UTC", "TIME_UTC"):
            out[name] = _number(frame[source])

    stamps = pd.to_datetime(
        _text(frame["sample_date"]), format=_EXPORT_DATE_FORMAT, errors="coerce", utc=True
    )
    dated = stamps.notna()
    out["DATE_UTC"] = pd.Series(
        [ts.date() if ok else None for ts, ok in zip(stamps, dated, strict=True)], dtype=object
    )
    times_known = bool((stamps[dated] != stamps[dated].dt.normalize()).any())
    out["TIME_UTC"] = pd.Series(
        [ts.time() if ok and times_known else None for ts, ok in zip(stamps, dated, strict=True)],
        dtype=object,
    )

    for value_col, source_col, measured in (
        ("ALKALI", "ta_best_source", MEASURED_TA_SOURCES),
        ("PH_TOT", "ph_best_source", MEASURED_PH_SOURCES),
    ):
        not_measured = ~_text(frame[source_col]).isin(measured)
        out[value_col] = out[value_col].where(~not_measured)
        flag = out[value_col + " FLAG"].copy()
        flag[not_measured] = _MISSING_FLAG
        out[value_col + " FLAG"] = flag

    scale = _text(frame["ph_best_scale_norm"]).fillna("missing")
    off_scale = out["PH_TOT"].notna() & scale.ne(_TOTAL_SCALE)
    if off_scale.any():
        counts = scale[off_scale].value_counts().sort_index()
        detail = ", ".join(f"{label}: {count}" for label, count in counts.items())
        raise ValueError(
            f"The SDG 14.3.1 portal accepts total-scale pH only; {int(off_scale.sum())} rows "
            f"with a measured pH are on another scale ({detail})"
        )

    return pd.DataFrame({name: out[name] for name in COLUMN_MAP})


def write_sdg1431_xlsx(sheet: pd.DataFrame, path: Path, *, overwrite: bool = False) -> None:
    """Write ``sheet`` to ``path`` as worksheet ``data``: headers, units, data from row 3.

    Raises ``FileExistsError`` when ``path`` exists, unless ``overwrite``.
    """
    path = Path(path)
    if path.exists() and not overwrite:
        raise FileExistsError(f"{path} already exists; pass overwrite=True to replace it")

    workbook = openpyxl.Workbook()
    ws = workbook.active
    ws.title = "data"
    columns = list(sheet.columns)
    ws.append(columns)
    ws.append([UNITS.get(name) for name in columns])
    for record in sheet.itertuples(index=False):
        values = []
        for name, value in zip(columns, record, strict=True):
            if value is None or (not isinstance(value, (dt.date, dt.time, str)) and pd.isna(value)):
                values.append(None)
            elif name in _FLAG_COLUMNS:
                values.append(int(value))
            elif isinstance(value, (dt.date, dt.time, str)):
                values.append(value)
            else:
                values.append(float(value))
        ws.append(values)
        # openpyxl turns text starting with "=" into a formula; keep it text.
        for cell in ws[ws.max_row]:
            if isinstance(cell.value, str):
                cell.data_type = "s"
    for name, number_format in (("DATE_UTC", "yyyy-mm-dd"), ("TIME_UTC", "hh:mm:ss")):
        if name in columns:
            col = columns.index(name) + 1
            for row in range(3, ws.max_row + 1):
                ws.cell(row, col).number_format = number_format
    workbook.save(path)
