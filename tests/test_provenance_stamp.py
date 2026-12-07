"""Migration gate: the carbonate provenance stamping helper.

The plan accepted ``returncode in (0, 1, 2)`` for ``--help``, which also passes
when the script crashes on import. The script uses argparse, so ``--help`` must
exit 0 and print its usage.
"""

import hashlib
import subprocess
import sys
from pathlib import Path

import pandas as pd

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPT = REPO_ROOT / "tools" / "stamp_carbonate_provenance.py"


def test_stamp_script_exists() -> None:
    assert SCRIPT.exists(), f"Missing {SCRIPT}"


def test_stamp_script_help_succeeds() -> None:
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--help"],
        capture_output=True,
        text=True,
        cwd=REPO_ROOT,
        timeout=60,
    )
    assert result.returncode == 0, f"--help failed:\n{result.stderr}"
    assert "usage" in result.stdout.lower()
    assert "--in-place" in result.stdout


def test_stamp_script_errors_on_missing_file(tmp_path: Path) -> None:
    """A missing workbook exits non-zero rather than silently succeeding."""
    result = subprocess.run(
        [sys.executable, str(SCRIPT), str(tmp_path / "nope.xlsx")],
        capture_output=True,
        text=True,
        cwd=REPO_ROOT,
        timeout=60,
    )
    assert result.returncode != 0
    assert "not found" in (result.stdout + result.stderr).lower()


def test_stamp_requires_sample_type_column(tmp_path: Path) -> None:
    """Without sample_type the script cannot tell samples from reference rows."""
    src = tmp_path / "nocol.xlsx"
    pd.DataFrame({"sample_tag": ["S001"], "ta": [2200.0]}).to_excel(src, index=False)

    result = subprocess.run(
        [sys.executable, str(SCRIPT), str(src)],
        capture_output=True,
        text=True,
        cwd=REPO_ROOT,
        timeout=120,
    )
    assert result.returncode != 0
    assert "sample_type" in (result.stdout + result.stderr)


def test_stamp_adds_provenance_columns(tmp_path: Path) -> None:
    """Stamping writes *_provenance.xlsx, filling sample rows only.

    Reference rows (crm/std) are deliberately left blank: they carry no
    computed carbonate chemistry.
    """
    src = tmp_path / "book.xlsx"
    pd.DataFrame(
        {
            "sample_tag": ["S001", "S002", "RM213_1"],
            "sample_type": ["sample", "sample", "crm"],
            "ta": [2200.0, 2250.0, 2300.0],
        }
    ).to_excel(src, index=False)

    result = subprocess.run(
        [sys.executable, str(SCRIPT), str(src)],
        capture_output=True,
        text=True,
        cwd=REPO_ROOT,
        timeout=120,
    )
    assert result.returncode == 0, f"stamp failed:\n{result.stdout}\n{result.stderr}"

    out = src.with_name("book_provenance.xlsx")
    assert out.exists(), f"expected {out}; stdout:\n{result.stdout}"

    stamped = pd.read_excel(out)
    new_cols = set(stamped.columns) - {"sample_tag", "sample_type", "ta"}
    assert new_cols, "stamping added no columns"
    assert len(stamped) == 3, "stamping changed the row count"

    # Provenance lands on sample rows and is left blank on reference rows.
    col = "carbonate_ph_scale"
    assert col in stamped.columns
    by_tag = stamped.set_index("sample_tag")[col]
    assert by_tag["S001"] == "total"
    assert by_tag["S002"] == "total"
    assert pd.isna(by_tag["RM213_1"]), "CRM row should not be stamped"

    # Pre-existing chemistry survives the read/write round-trip.
    assert stamped["ta"].tolist() == [2200.0, 2250.0, 2300.0]


# --- issue #128: --in-place on a multi-sheet workbook ------------------------

STAMPED_COLS = [
    "carbonate_solver",
    "carbon_input_pair_used",
    "carbonate_constants",
    "carbonate_ph_scale",
    "carbonate_output_temperature",
]


def _samples() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "sample_tag": ["S001", "RM213_1"],
            "sample_type": ["sample", "crm"],
            "ta": [2200.0, 2300.0],
        }
    )


def _two_sheet_book(path: Path) -> Path:
    with pd.ExcelWriter(path) as writer:
        _samples().to_excel(writer, sheet_name="oa_data", index=False)
        pd.DataFrame({"note": ["keep me"]}).to_excel(writer, sheet_name="notes", index=False)
    return path


def _run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        capture_output=True,
        text=True,
        cwd=REPO_ROOT,
        timeout=120,
    )


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_in_place_refuses_multi_sheet_workbook(tmp_path: Path) -> None:
    """--in-place would drop the other sheets, so it stops before writing."""
    src = _two_sheet_book(tmp_path / "book.xlsx")
    before = _sha256(src)

    result = _run(str(src), "--in-place")

    assert result.returncode != 0
    output = result.stdout + result.stderr
    assert "has 2 sheets" in output
    assert "--in-place would keep only the stamped one" in output
    assert "without --in-place to write book_provenance.xlsx" in output
    assert "leave the source untouched" in output
    assert _sha256(src) == before
    assert not (tmp_path / "book.xlsx.bak").exists()
    assert sorted(p.name for p in tmp_path.iterdir()) == ["book.xlsx"]


def test_default_mode_stamps_multi_sheet_workbook(tmp_path: Path) -> None:
    """Without --in-place a multi-sheet source is left alone; one sheet is written."""
    src = _two_sheet_book(tmp_path / "book.xlsx")
    before = _sha256(src)

    result = _run(str(src))

    assert result.returncode == 0, f"stamp failed:\n{result.stdout}\n{result.stderr}"
    assert _sha256(src) == before
    stamped = pd.read_excel(tmp_path / "book_provenance.xlsx", sheet_name=None)
    assert len(stamped) == 1
    df = next(iter(stamped.values()))
    assert set(STAMPED_COLS) <= set(df.columns)
    assert df["carbonate_solver"].iloc[0] == "CO2Sys_v25b06"
    assert pd.isna(df["carbonate_solver"].iloc[1])
    assert df["ta"].tolist() == [2200.0, 2300.0]


def test_in_place_still_works_on_single_sheet_workbook(tmp_path: Path) -> None:
    """One sheet has nothing to lose: stamp in place and keep the .bak."""
    src = tmp_path / "book.xlsx"
    _samples().to_excel(src, index=False)
    original = src.read_bytes()

    result = _run(str(src), "--in-place")

    assert result.returncode == 0, f"stamp failed:\n{result.stdout}\n{result.stderr}"
    backup = tmp_path / "book.xlsx.bak"
    assert backup.read_bytes() == original
    assert f"Backup written: {backup}" in result.stdout
    df = pd.read_excel(src)
    assert set(STAMPED_COLS) <= set(df.columns)
    assert df["carbonate_ph_scale"].iloc[0] == "total"
    assert df["ta"].tolist() == [2200.0, 2300.0]
    assert not (tmp_path / "book_provenance.xlsx").exists()


def test_help_says_what_happens_to_other_sheets() -> None:
    result = _run("--help")
    assert result.returncode == 0
    help_text = " ".join(result.stdout.split())
    assert "refuses a workbook with more than one sheet" in help_text
    assert "other sheets" in help_text
