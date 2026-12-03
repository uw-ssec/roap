"""Excel formula round-trip safety (ADR-0005, issue #16).

Lab workbooks carry formula-driven columns. An openpyxl ``load_workbook()``
then ``save()`` keeps the formula text but drops the values Excel cached, and
openpyxl cannot recompute them, so every later reader sees blanks; that once
emptied a user's ``dic`` column. ADR-0005: read with pandas (which returns the
cached values), write with pandas, so formulas leave as static values.

openpyxl cannot write a cached value, so a fixture made with it would read as
NaN and prove nothing. ``_formula_workbook`` writes the sheet XML by hand, the
way Excel or LibreOffice saves it: each formula cell has an ``<f>`` and a
``<v>``. The tests check the fixture before relying on it.
"""

from __future__ import annotations

import ast
import importlib.util
import re
import zipfile
from pathlib import Path
from typing import Optional

import openpyxl
import pandas as pd
import pytest

from roap.common import read_excel_sheets

REPO_ROOT = Path(__file__).resolve().parent.parent
STAMP_SCRIPT = REPO_ROOT / "tools" / "stamp_carbonate_provenance.py"

# Column D (dic) is the formula column: D = C - 150.
ROWS = [("S001", "sample", 2200), ("S002", "sample", 2250), ("RM213_1", "crm", 2300)]
CACHED_DIC = [ta - 150 for _, _, ta in ROWS]

_CONTENT_TYPES = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
<Default Extension="xml" ContentType="application/xml"/>
<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>
<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>
<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>
</Types>"""

_ROOT_RELS = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>
</Relationships>"""

_WORKBOOK = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
<sheets><sheet name="oa_data" sheetId="1" r:id="rId1"/></sheets>
</workbook>"""

_WORKBOOK_RELS = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>
<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>
</Relationships>"""

_STYLES = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
<fonts count="1"><font><sz val="11"/><name val="Calibri"/></font></fonts>
<fills count="1"><fill><patternFill patternType="none"/></fill></fills>
<borders count="1"><border/></borders>
<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>
<cellXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/></cellXfs>
<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>
</styleSheet>"""


def _text_cell(ref: str, text: str) -> str:
    return f'<c r="{ref}" t="inlineStr"><is><t>{text}</t></is></c>'


def _formula_workbook(path: Path, cached: bool = True) -> Path:
    """Write a one-sheet workbook whose ``dic`` column is the formula ``=C-150``.

    With ``cached=True`` each formula cell also carries its value, as a
    workbook last saved by Excel or LibreOffice does. With ``cached=False`` it
    carries the formula only, as one saved by a tool that never calculated.
    """
    rows = ["".join(_text_cell(f"{col}1", name) for col, name in zip("ABCD", ("sample_tag", "sample_type", "ta", "dic")))]
    for i, ((tag, kind, ta), dic) in enumerate(zip(ROWS, CACHED_DIC), start=2):
        value = f"<v>{dic}</v>" if cached else ""
        rows.append(
            _text_cell(f"A{i}", tag)
            + _text_cell(f"B{i}", kind)
            + f'<c r="C{i}"><v>{ta}</v></c>'
            + f'<c r="D{i}"><f>C{i}-150</f>{value}</c>'
        )
    sheet_data = "".join(f'<row r="{n}">{cells}</row>' for n, cells in enumerate(rows, start=1))
    sheet = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f"<sheetData>{sheet_data}</sheetData></worksheet>"
    )
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", _CONTENT_TYPES)
        zf.writestr("_rels/.rels", _ROOT_RELS)
        zf.writestr("xl/workbook.xml", _WORKBOOK)
        zf.writestr("xl/_rels/workbook.xml.rels", _WORKBOOK_RELS)
        zf.writestr("xl/styles.xml", _STYLES)
        zf.writestr("xl/worksheets/sheet1.xml", sheet)
    return path


def _dic_cells(path: Path) -> list[tuple[Optional[str], Optional[str]]]:
    """(formula, cached value) of each dic cell, from the raw sheet XML."""
    with zipfile.ZipFile(path) as zf:
        xml = zf.read("xl/worksheets/sheet1.xml").decode()
    cells = []
    for i in range(2, len(ROWS) + 2):
        cell = re.search(rf'<c r="D{i}"[^>]*?(?:/>|>(.*?)</c>)', xml)
        assert cell is not None, f"no cell D{i} in sheet XML"
        body = cell.group(1) or ""
        formula = re.search(r"<f>(.*?)</f>", body)
        value = re.search(r"<v>(.*?)</v>", body)
        cells.append((formula and formula.group(1), value and value.group(1)))
    return cells


@pytest.fixture
def formula_book(tmp_path: Path) -> Path:
    path = _formula_workbook(tmp_path / "formula_book.xlsx")
    # The fixture must really hold formulas with cached values, or every
    # test below would pass on a workbook that has nothing to lose.
    assert _dic_cells(path) == [(f"C{i}-150", str(v)) for i, v in enumerate(CACHED_DIC, start=2)]
    sheet = openpyxl.load_workbook(path).active
    assert [sheet[f"D{i}"].value for i in range(2, 5)] == ["=C2-150", "=C3-150", "=C4-150"]
    return path


def test_pipeline_reader_returns_cached_formula_values(formula_book: Path) -> None:
    """Stage QC's reader (read_excel_sheets) sees the computed values."""
    ((name, df),) = read_excel_sheets(formula_book, 0).items()
    assert name == "oa_data"
    assert df["dic"].tolist() == CACHED_DIC


def _load_stamp():
    spec = importlib.util.spec_from_file_location("stamp_carbonate_provenance", STAMP_SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.stamp


def test_stamp_writes_formula_column_as_static_values(formula_book: Path, tmp_path: Path) -> None:
    """Read, pandas write, read: the formula column survives as static values."""
    out = tmp_path / "formula_book_provenance.xlsx"
    _load_stamp()(formula_book, out)

    # No formula left in the output, and each cell holds the cached value.
    assert _dic_cells(out) == [(None, str(v)) for v in CACHED_DIC]
    assert [c.value for c in openpyxl.load_workbook(out).active["D"][1:]] == CACHED_DIC

    ((_, df),) = read_excel_sheets(out, 0).items()
    assert df["dic"].tolist() == CACHED_DIC
    assert df["ta"].tolist() == [ta for _, _, ta in ROWS]
    assert df["carbonate_solver"].notna().tolist() == [True, True, False]


def test_formula_without_cached_value_reads_as_missing(tmp_path: Path) -> None:
    """Documented, not endorsed: an uncalculated formula reads as missing.

    A workbook last saved by a tool that does not calculate (openpyxl, some
    exporters) has formulas but no cached values. pandas cannot evaluate them,
    so the column reads as NaN and the pipeline treats it as absent data.
    Open and re-save such a workbook in Excel or LibreOffice first.
    """
    path = _formula_workbook(tmp_path / "uncached.xlsx", cached=False)
    assert _dic_cells(path) == [(f"C{i}-150", None) for i in range(2, 5)]

    ((_, df),) = read_excel_sheets(path, 0).items()
    assert df["dic"].isna().all()
    assert df["ta"].tolist() == [ta for _, _, ta in ROWS]


# --- guard: no openpyxl read-modify-write in production code ----------------

GUARDED_PY = sorted([*(REPO_ROOT / "src").rglob("*.py"), *(REPO_ROOT / "tools").rglob("*.py")])
GUARDED_SH = [REPO_ROOT / "run_pipeline.sh"]
GUARD_MESSAGE = (
    "{where}: openpyxl load_workbook. ADR-0005 (knowledge/decisions/adrs.md): never "
    "load a workbook with openpyxl and save it; formula columns come back blank. "
    "Read with pd.read_excel and write with DataFrame.to_excel instead."
)


def _openpyxl_uses(source: str) -> list[int]:
    """Lines whose code (not comments or docstrings) names ``load_workbook``.

    Catches ``load_workbook(...)``, ``openpyxl.load_workbook(...)`` and
    ``from openpyxl import load_workbook as lw``. Writing with openpyxl as a
    pandas engine is fine and not flagged.
    """
    found = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Name) and node.id == "load_workbook":
            found.append(node.lineno)
        elif isinstance(node, ast.Attribute) and node.attr == "load_workbook":
            found.append(node.lineno)
        elif isinstance(node, ast.ImportFrom) and any(a.name == "load_workbook" for a in node.names):
            found.append(node.lineno)
    return sorted(set(found))


def test_guard_detects_openpyxl_round_trip() -> None:
    """The guard's detector catches the patterns it exists for."""
    assert _openpyxl_uses("from openpyxl import load_workbook as lw\nwb = lw('a.xlsx')\nwb.save('a.xlsx')\n") == [1]
    assert _openpyxl_uses("import openpyxl\nwb = openpyxl.load_workbook('a.xlsx')\n") == [2]
    # Prose and the pandas engine name are allowed.
    assert _openpyxl_uses('"""load_workbook()+save() is unsafe"""\npd.ExcelFile(p, engine="openpyxl")\n') == []


@pytest.mark.parametrize("path", GUARDED_PY, ids=lambda p: str(p.relative_to(REPO_ROOT)))
def test_no_openpyxl_workbook_access_in_python(path: Path) -> None:
    uses = _openpyxl_uses(path.read_text(encoding="utf-8"))
    where = path.relative_to(REPO_ROOT)
    assert not uses, "\n".join(GUARD_MESSAGE.format(where=f"{where}:{n}") for n in uses)


@pytest.mark.parametrize("path", GUARDED_SH, ids=lambda p: str(p.relative_to(REPO_ROOT)))
def test_no_openpyxl_workbook_access_in_shell(path: Path) -> None:
    """run_pipeline.sh embeds Python heredocs; check its non-comment lines."""
    hits = [
        n
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1)
        if not line.lstrip().startswith("#") and "load_workbook" in line
    ]
    where = path.relative_to(REPO_ROOT)
    assert not hits, "\n".join(GUARD_MESSAGE.format(where=f"{where}:{n}") for n in hits)
