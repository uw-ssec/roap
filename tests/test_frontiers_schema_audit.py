"""Frontiers 2021 schema audit (#15).

docs/schema-deviations.md classifies every ROAP canonical column against
Table 1 of Jiang et al. (2021), doi:10.3389/fmars.2021.705638. These tests
keep that page complete and stop it from naming headers Table 1 doesn't have.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from roap.schema import DEFAULT_CONFIG

REPO_ROOT = Path(__file__).resolve().parent.parent
DOC = REPO_ROOT / "docs" / "schema-deviations.md"

# Every header in Table 1, copied from the paper with the unit suffix
# (" [μmol/kg]" etc.) removed. Flag names are listed as the paper spells them;
# they don't follow a single "<header>_flag" rule (pH_T_measured -> pH_flag).
TABLE1_HEADERS = frozenset(
    {
        "EXPOCODE",
        "Cruise_ID",
        "Section_ID",
        "Station_ID",
        "Cast_number",
        "Rosette_position",
        "Niskin_ID",
        "Niskin_flag",
        "Sample_ID",
        "Year_UTC",
        "Month_UTC",
        "Day_UTC",
        "Time_UTC",
        "Yearday_UTC",
        "Latitude",
        "Longitude",
        "Depth_bottom",
        "CTDPRES",
        "Depth",
        "CTDTEMP_ITS90",
        "CTDTEMP_flag",
        "CTDSAL_PSS78",
        "CTDSAL_flag",
        "Salinity_PSS78",
        "Salinity_flag",
        "CTDOXY",
        "CTDOXY_flag",
        "Oxygen",
        "Oxygen_flag",
        "DIC",
        "DIC_flag",
        "TA",
        "TA_flag",
        "pH_T_measured",
        "TEMP_pH",
        "pH_flag",
        "Carbonate_measured",
        "TEMP_Carbonate",
        "Carbonate_flag",
        "fCO2_measured",
        "TEMP_fCO2",
        "fCO2_flag",
        "Silicate",
        "Silicate_flag",
        "Phosphate",
        "Phosphate_flag",
        "Nitrate",
        "Nitrate_flag",
        "Nitrite",
        "Nitrite_flag",
        "Nitrate_and_Nitrite",
        "Nitrate_and_Nitrite_flag",
        "Ammonium",
        "Ammonium_flag",
        "Chl_a",
        "Chl_a_flag",
        "DOC",
        "DOC_flag",
        "Delta_C13_DIC",
        "Delta_C13_DIC_flag",
        "Delta_C14_DIC",
        "Delta_C14_DIC_error",
        "Delta_C14_DIC_flag",
        "CFC11",
        "CFC11_flag",
        "CFC12",
        "CFC12_flag",
        "CFC113",
        "CFC113_flag",
        "SF6",
        "SF6_flag",
        "N2O",
        "N2O_flag",
    }
)

STATUSES = {"compatible", "conditional", "deviation", "roap-only"}
CLASSIFICATION = "## Canonical column classification"
NOT_CARRIED = "## Table 1 headers ROAP does not carry"


def _section_rows(text: str, heading: str) -> list[list[str]]:
    """Return the body cells of the first Markdown table under ``heading``."""
    start = text.index(heading) + len(heading)
    end = text.find("\n## ", start)
    rows = []
    for line in text[start : end if end != -1 else None].splitlines():
        line = line.strip()
        if not line.startswith("|"):
            if rows:
                break
            continue
        rows.append([cell.strip() for cell in line.strip("|").split("|")])
    # rows[0] is the header row and rows[1] the |---| separator.
    return rows[2:]


def _names(cell: str) -> list[str]:
    return re.findall(r"`([^`]+)`", cell)


@pytest.fixture(scope="module")
def doc_text() -> str:
    return DOC.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def classification(doc_text: str) -> dict[str, tuple[str, list[str]]]:
    out: dict[str, tuple[str, list[str]]] = {}
    for cells in _section_rows(doc_text, CLASSIFICATION):
        assert len(cells) == 4, f"expected 4 cells, got {cells}"
        (column,) = _names(cells[0])
        assert column not in out, f"{column} is classified twice"
        (status,) = _names(cells[1])
        out[column] = (status, _names(cells[2]))
    return out


def test_table1_header_count():
    # Table 1 has 73 header rows; a typo in the literal set would change this.
    assert len(TABLE1_HEADERS) == 73


def test_every_canonical_column_is_classified(classification):
    canonical = set(DEFAULT_CONFIG["canonical_candidates"])
    assert sorted(canonical - set(classification)) == []
    assert sorted(set(classification) - canonical) == []


def test_statuses_and_headers_are_valid(classification):
    for column, (status, headers) in classification.items():
        assert status in STATUSES, f"{column}: unknown status {status!r}"
        unknown = sorted(set(headers) - TABLE1_HEADERS)
        assert unknown == [], f"{column}: not Table 1 headers: {unknown}"
        if status in {"compatible", "conditional"}:
            assert headers, f"{column}: {status} needs a Table 1 header"
        if status == "roap-only":
            assert headers == [], f"{column}: roap-only can't name a header"


def test_every_table1_header_is_accounted_for(doc_text, classification):
    mapped = {h for _, headers in classification.values() for h in headers}
    not_carried = [_names(cells[0])[0] for cells in _section_rows(doc_text, NOT_CARRIED)]
    assert len(not_carried) == len(set(not_carried)), "duplicate not-carried row"
    assert sorted(set(not_carried) - TABLE1_HEADERS) == []
    assert sorted(set(not_carried) & mapped) == [], "header both mapped and not carried"
    assert sorted(TABLE1_HEADERS - mapped - set(not_carried)) == []


def test_known_semantic_deviations_are_not_marked_compatible(classification):
    # The cases the #15 design review called out: per-litre units, calculated
    # values, pCO2 versus fCO2, and pH needing scale and method.
    for column in (
        "oxygen_umol_l",
        "nitrate_nitrite_umol_l",
        "phosphate_umol_l",
        "silicate_umol_l",
        "chlorophyll",
        "dic_calculated_umol_kg",
        "pco2_calc_uatm",
        "ph_calculated",
    ):
        assert classification[column][0] == "deviation", column
    for column in ("ph_observed", "temperature_insitu_c", "pressure_output_dbar", "salinity"):
        assert classification[column][0] == "conditional", column
