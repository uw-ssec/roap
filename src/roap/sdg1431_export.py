"""SDG 14.3.1 data sheet from the Stage 4 QC-flag export (#20).

GOA-ON asks for discrete (bottle) data to go to IOC-UNESCO's SDG 14.3.1 Data
Portal (https://oa.iode.org). ``build_sdg1431_sheet`` turns the QC-flag export
(``data/analysis_ready_export.csv``, see ``roap.qc_flag_export``) into the
portal's data sheet: a subset of the columns of its ``Example
Template_discrete`` sheet, one row per Sample row, measured values only, pH on
the total scale only, and a blank cell for every missing value (the portal
defines no missing-value code). ``write_sdg1431_xlsx`` writes it as an Excel
sheet with the cell types the portal's upload rules ask for.
``build_sdg1431_metadata`` gives the values of the portal's metadata sheet that
the data sheet itself settles (dates, positions, cruise IDs, column names,
units, flag scheme), for the user to paste into the IOC metadata template. No
Stage calls this module.
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import openpyxl
import pandas as pd

__all__ = [
    "COLUMN_MAP",
    "FLAG_SCHEME_TEXT",
    "MEASURED_PH_SOURCES",
    "MEASURED_TA_SOURCES",
    "METADATA_ELEMENTS",
    "UNITS",
    "build_sdg1431_metadata",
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

# The rows of the IOC metadata template (v1) that build_sdg1431_metadata may
# fill: template row number -> the template's element name, verbatim.
METADATA_ELEMENTS: dict[int, str] = {
    41: "First day of measurement included in data file (YYYY-MM-DD or YYYY-MM-DDTHH:MM:SS)",
    42: "Last day of measurement included in data file (YYYY-MM-DD or YYYY-MM-DDTHH:MM:SS)",
    43: "Site specific measurement longitude",
    44: "Site specific measurement latitude",
    45: "Transect measurement longitude easternmost",
    46: "Transect measurement longitude westernmost",
    47: "Transect measurement latitude northernmost",
    48: "Transect measurement latitude southernmost",
    59: "Cruise ID",
    64: "Depth: Variable abbreviation in data files",
    65: "Depth: Variable unit",
    86: "TA: Variable abbreviation in data files",
    88: "TA: Variable unit",
    90: "TA: Measured or calculated",
    95: "TA: Abbreviation of data quality flag scheme",
    96: "TA: Data quality flag scheme",
    112: "pH: Variable abbreviation in data files",
    117: "pH: pH scale",
    119: "pH: Abbreviation of data quality flag scheme",
    120: "pH: Data quality flag scheme",
    122: "pH: Temperature of measurement",
    201: "Temperature: Variable abbreviation in data files",
    203: "Temperature: Variable unit",
    208: "Temperature: Abbreviation of data quality flag scheme",
    209: "Temperature: Data quality flag scheme",
    214: "Salinity: Variable abbreviation in data files",
    216: "Salinity: Variable unit",
    221: "Salinity: Abbreviation of data quality flag scheme",
    222: "Salinity: Data quality flag scheme",
    227: "Var1: Variable abbreviation in data files",
    228: "Var1: Full variable name",
    230: "Var1: Variable unit",
}

# What the FLAG columns' values mean (roap.qc_flag_export), for the template's
# "Data quality flag scheme" rows.
FLAG_SCHEME_TEXT = (
    "ROAP flags after Jiang et al. (2021) Table 2: "
    "1 not evaluated (the range check did not run on this variable), "
    "2 acceptable (the range check ran and no check set 3 or 4), "
    "3 questionable (a check that sets the row to REVIEW fired), "
    "4 known bad (a check that sets the row to FAIL fired), "
    "9 missing."
)

# Markers in _VARIABLE_BLOCKS for values looked up from the column itself.
_ABBREVIATION = object()  # the data-sheet column name
_UNIT = object()  # its unit text
_FLAG_NAME = object()  # the name of its FLAG column
_FLAG_SCHEME = object()  # FLAG_SCHEME_TEXT
_PH_TEMPERATURE = object()  # the PH_TMP value or range

# Per data-sheet column, the template rows its block fills. A block is left out
# when its column has no value.
_VARIABLE_BLOCKS: dict[str, dict[int, object]] = {
    "DEPTH_SAMPLING": {64: _ABBREVIATION, 65: _UNIT},
    "ALKALI": {86: _ABBREVIATION, 88: _UNIT, 90: "Measured", 95: _FLAG_NAME, 96: _FLAG_SCHEME},
    "PH_TOT": {
        112: _ABBREVIATION, 117: _UNIT, 119: _FLAG_NAME, 120: _FLAG_SCHEME, 122: _PH_TEMPERATURE
    },
    "CTDTMP": {201: _ABBREVIATION, 203: _UNIT, 208: _FLAG_NAME, 209: _FLAG_SCHEME},
    "CTDSAL": {214: _ABBREVIATION, 216: _UNIT, 221: _FLAG_NAME, 222: _FLAG_SCHEME},
    "PH_TMP": {227: _ABBREVIATION, 228: "Temperature at which pH was measured", 230: _UNIT},
}
# The template's unit list for depth offers cm and m, so the metadata says m
# where the data sheet's unit row says meters (UNITS). The only unit that differs.
_METADATA_UNITS: dict[str, str] = {**UNITS, "DEPTH_SAMPLING": "m"}
_METADATA_DECIMALS = 6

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
    """Return stripped text with -999 and blanks as missing (None)."""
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


def _plain(value: float) -> str:
    """``value`` rounded to 6 decimals, without trailing zeros or a minus zero."""
    text = f"{value:.{_METADATA_DECIMALS}f}".rstrip("0").rstrip(".")
    return "0" if text == "-0" else text


def build_sdg1431_metadata(sheet: pd.DataFrame) -> pd.DataFrame:
    """Return the metadata-sheet values that ``sheet`` (from ``build_sdg1431_sheet``) settles.

    Returns columns ``number`` (the IOC metadata template's row number),
    ``element`` (its element name, from ``METADATA_ELEMENTS``) and ``value``
    (text), sorted by ``number``, with only the rows that can be filled:

    - 41, 42: the first and last ``DATE_UTC``, as YYYY-MM-DD.
    - 43, 44: the longitude and latitude, when every row with both has the same
      position; otherwise 45 to 48: the largest and smallest ``LONGITUDE``
      (easternmost, westernmost) and ``LATITUDE`` (northernmost, southernmost).
      A row with only one of the two is not a position. A plain min and max is
      wrong for a transect that crosses the antimeridian; that is not handled.
    - 59: the distinct ``MOORING_NAME`` values, in order of first appearance,
      joined with "; ".
    - Per variable (Depth, TA, pH, Temperature, Salinity and ``PH_TMP`` as Var1):
      its column name, unit, flag column name and ``FLAG_SCHEME_TEXT``, as
      ``_VARIABLE_BLOCKS`` lists, and for pH the measurement temperature from
      ``PH_TMP`` on the rows with a ``PH_TOT`` value only (one value, or the
      range; left out when none of those rows has one). A block is left out
      when its column has no value; the same for the date, position and
      cruise rows.

    Numbers are rounded to 6 decimal places and written in fixed-point
    notation, without trailing zeros, a trailing decimal point, a thousands
    separator or a minus sign on zero: 5.500000001 is "5.5", 25.0 is "25".
    Positions are compared after that rounding. ``sheet`` is not changed.
    """
    values: dict[int, str] = {}

    dates = sheet["DATE_UTC"].dropna()
    if not dates.empty:
        values[41] = min(dates).isoformat()
        values[42] = max(dates).isoformat()

    positions = sheet[["LONGITUDE", "LATITUDE"]].dropna()
    if not positions.empty:
        lon = positions["LONGITUDE"].map(_plain)
        lat = positions["LATITUDE"].map(_plain)
        if lon.nunique() == 1 and lat.nunique() == 1:
            values[43], values[44] = lon.iloc[0], lat.iloc[0]
        else:
            values[45] = _plain(positions["LONGITUDE"].max())
            values[46] = _plain(positions["LONGITUDE"].min())
            values[47] = _plain(positions["LATITUDE"].max())
            values[48] = _plain(positions["LATITUDE"].min())

    cruises = sheet["MOORING_NAME"].dropna()
    if not cruises.empty:
        values[59] = "; ".join(dict.fromkeys(cruises))

    ph_temps = sheet.loc[sheet["PH_TOT"].notna(), "PH_TMP"].dropna()
    for column, block in _VARIABLE_BLOCKS.items():
        if sheet[column].isna().all():
            continue
        for number, fill in block.items():
            if fill is _ABBREVIATION:
                values[number] = column
            elif fill is _UNIT:
                values[number] = _METADATA_UNITS[column]
            elif fill is _FLAG_NAME:
                values[number] = column + " FLAG"
            elif fill is _FLAG_SCHEME:
                values[number] = FLAG_SCHEME_TEXT
            elif fill is _PH_TEMPERATURE:
                if ph_temps.empty:
                    continue
                low = _plain(ph_temps.min())
                high = _plain(ph_temps.max())
                values[number] = (
                    f"{low} C" if ph_temps.map(_plain).nunique() == 1
                    else f"{low} to {high} C (per sample in column PH_TMP)"
                )
            else:
                values[number] = fill

    numbers = sorted(values)
    return pd.DataFrame({
        "number": pd.Series(numbers, dtype="int64"),
        "element": [METADATA_ELEMENTS[n] for n in numbers],
        "value": [values[n] for n in numbers],
    })
