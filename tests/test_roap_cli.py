"""Tests for roap CLI (typer-based entry point)."""

import re
import subprocess
from pathlib import Path

import pytest


REPO_ROOT = Path(__file__).resolve().parent.parent


def test_roap_cli_exists() -> None:
    """roap console script is installed and runnable."""
    result = subprocess.run(
        ["roap", "--help"],
        capture_output=True,
        text=True,
        cwd=REPO_ROOT,
    )
    assert result.returncode == 0
    assert "usage" in result.stdout.lower() or "commands" in result.stdout.lower()


def test_roap_validate_help() -> None:
    """roap validate --help works."""
    result = subprocess.run(
        ["roap", "validate", "--help"],
        capture_output=True,
        text=True,
        cwd=REPO_ROOT,
    )
    assert result.returncode == 0
    assert "validate" in result.stdout.lower()


def test_roap_verify_bundle_help() -> None:
    """roap verify-bundle --help works."""
    result = subprocess.run(
        ["roap", "verify-bundle", "--help"],
        capture_output=True,
        text=True,
        cwd=REPO_ROOT,
    )
    assert result.returncode == 0
    assert "verify" in result.stdout.lower()


def test_roap_validate_missing_input() -> None:
    """roap validate fails cleanly on missing input file."""
    result = subprocess.run(
        ["roap", "validate", "nonexistent.xlsx"],
        capture_output=True,
        text=True,
        cwd=REPO_ROOT,
    )
    assert result.returncode != 0
    assert "error" in result.stderr.lower() or "error" in result.stdout.lower()


def test_roap_verify_bundle_missing_dir() -> None:
    """roap verify-bundle fails cleanly on missing directory."""
    result = subprocess.run(
        ["roap", "verify-bundle", "nonexistent_dir"],
        capture_output=True,
        text=True,
        cwd=REPO_ROOT,
    )
    assert result.returncode != 0
    assert "error" in result.stderr.lower() or "error" in result.stdout.lower()


# --- roap validate (#19) ----------------------------------------------------

WORKBOOK = REPO_ROOT / "examples" / "example_data.xlsx"
ROLE_MISMATCH_LINE = (
    "ERROR sheet oa_data, row 2, column crm_or_sample [role_mismatch]: "
    "crm_or_sample 'crm' declares a CRM, but Tag 'Batch213_1' gives SAMPLE; "
    "`roap run` stops at Stage QC. Correct the Tag prefix or the crm_or_sample value."
)


def _validate(*args: object) -> subprocess.CompletedProcess:
    result = subprocess.run(
        ["roap", "validate", *map(str, args)],
        capture_output=True,
        text=True,
        cwd=REPO_ROOT,
    )
    assert "[STUB]" not in result.stdout + result.stderr
    assert "stub" not in result.stdout + result.stderr
    return result


def _mistagged(tmp_path: Path, sheet_name: str = "oa_data") -> Path:
    """The example workbook with its first row marked crm on a non-RM Tag (Excel row 2)."""
    import pandas as pd

    df = pd.read_excel(WORKBOOK)
    df.loc[0, ["sample_tag", "crm_or_sample"]] = ["Batch213_1", "crm"]
    xlsx = tmp_path / "bench.xlsx"
    df.to_excel(xlsx, sheet_name=sheet_name, index=False)
    return xlsx


@pytest.mark.parametrize("extra", [[], ["--config-dir", "configs"]])
def test_roap_validate_example_is_valid(extra) -> None:
    result = _validate(WORKBOOK, *extra)
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.splitlines()[0].startswith("VALID:")


def test_roap_validate_warnings_only_exit_zero() -> None:
    # The example's one issue is a warning: S005 salinity 50 (Excel row 6).
    result = _validate(WORKBOOK)
    assert result.returncode == 0
    assert result.stdout.splitlines() == [
        f"VALID: {WORKBOOK} has 0 errors and 1 warning.",
        "WARNING sheet oa_data, row 6, column salinity [out_of_range]: "
        "50.0 is outside the plausible range 0.0 to 42.0 for salinity; the run flags it.",
    ]


def test_roap_validate_invalid_workbook(tmp_path) -> None:
    xlsx = _mistagged(tmp_path)
    result = _validate(xlsx)
    assert result.returncode == 1
    lines = result.stdout.splitlines()
    assert lines[0] == f"INVALID: {xlsx} has 1 error and 1 warning."
    assert lines[1] == ROLE_MISMATCH_LINE


def test_roap_validate_missing_config_dir(tmp_path) -> None:
    result = _validate(WORKBOOK, "--config-dir", tmp_path / "nope")
    assert result.returncode == 1
    assert result.stdout.splitlines()[0].startswith("INVALID:")
    assert "Config directory not found" in result.stdout


@pytest.mark.parametrize("invalid", [False, True])
def test_roap_validate_json(tmp_path, invalid) -> None:
    import json

    from roap.validate import validate_workbook

    xlsx = _mistagged(tmp_path) if invalid else WORKBOOK
    result = _validate(xlsx, "--json", "--config-dir", "configs")
    report = json.loads(result.stdout)
    assert report == validate_workbook(xlsx, "configs")
    assert report["valid"] is not invalid
    assert result.returncode == (1 if invalid else 0)


def test_roap_validate_sheet_reaches_engine(tmp_path) -> None:
    import pandas as pd

    good = pd.read_excel(WORKBOOK)
    bad = good.copy()
    bad.loc[0, ["sample_tag", "crm_or_sample"]] = ["Batch213_1", "crm"]
    xlsx = tmp_path / "legs.xlsx"
    with pd.ExcelWriter(xlsx) as writer:
        good.to_excel(writer, sheet_name="first", index=False)
        bad.to_excel(writer, sheet_name="second", index=False)

    assert _validate(xlsx).returncode == 0
    result = _validate(xlsx, "--sheet", "1")
    assert result.returncode == 1
    assert result.stdout.splitlines()[1] == ROLE_MISMATCH_LINE.replace("sheet oa_data", "sheet second")


def test_roap_validate_gui_is_rejected() -> None:
    result = _validate(WORKBOOK, "--gui")
    assert result.returncode == 2
    # Rich styles the usage error when it believes it has a terminal, for
    # example under GITHUB_ACTIONS or FORCE_COLOR, even with stderr piped.
    stderr = re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]", "", result.stderr)
    assert "No such option: --gui" in stderr
