"""Alka's "Validate only" button, without a display (#19).

``roap.alka.validator`` holds the button's logic: which config dir the run
would use, the call to ``roap.validate``, and the lines the log box shows.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from roap import validate
from roap.alka import validator
from roap.alka.config_writer import run_config_dir, write_stage_configs

REPO_ROOT = Path(__file__).resolve().parent.parent
WORKBOOK = REPO_ROOT / "examples" / "example_data.xlsx"


def _invalid_workbook(tmp_path: Path) -> Path:
    """The example with row 2 declared a CRM while its Tag says Sample."""
    df = pd.read_excel(WORKBOOK)
    df.loc[0, ["sample_tag", "crm_or_sample"]] = ["Batch213_1", "crm"]
    path = tmp_path / "bench.xlsx"
    with pd.ExcelWriter(path) as writer:
        df.to_excel(writer, sheet_name="oa_data", index=False)
    return path


@pytest.fixture
def calls(monkeypatch) -> list:
    """Record the arguments the button passes to the engine."""
    seen = []
    real = validate.validate_workbook

    def spy(input_xlsx, config_dir=None, *, sheet=0):
        seen.append((input_xlsx, config_dir, sheet))
        return real(input_xlsx, config_dir, sheet=sheet)

    monkeypatch.setattr(validator, "validate_workbook", spy)
    return seen


def _files(root: Path) -> set:
    return {p for p in root.rglob("*")}


# --- the lines the log box shows -------------------------------------------


def test_example_workbook_is_valid() -> None:
    lines = validator.validation_lines(WORKBOOK, "0", REPO_ROOT)
    assert lines[0].startswith(f"VALID: {WORKBOOK} has 0 errors")
    assert lines == validate.format_report(validate.validate_workbook(WORKBOOK, REPO_ROOT / "configs"))


def test_invalid_workbook_shows_the_issue_row(tmp_path) -> None:
    xlsx = _invalid_workbook(tmp_path)
    assert validator.validation_lines(xlsx, "0", tmp_path) == [
        f"INVALID: {xlsx} has 1 error and 1 warning.",
        "ERROR sheet oa_data, row 2, column crm_or_sample [role_mismatch]: "
        "crm_or_sample 'crm' declares a CRM, but Tag 'Batch213_1' gives SAMPLE; "
        "`roap run` stops at Stage QC. Correct the Tag prefix or the crm_or_sample value.",
        "WARNING sheet oa_data, row 6, column salinity [out_of_range]: "
        "50.0 is outside the plausible range 0.0 to 42.0 for salinity; the run flags it.",
    ]


def test_unexpected_engine_exception_is_a_line_not_a_crash(monkeypatch) -> None:
    def broken(*_args, **_kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(validator, "validate_workbook", broken)
    assert validator.validation_lines(WORKBOOK, "0", REPO_ROOT) == [
        "Validation itself failed (RuntimeError: boom). "
        "This is a bug in the validation tool, not a problem in your workbook."
    ]


# --- what the button passes to the engine ----------------------------------


def test_project_with_configs_passes_that_dir(tmp_path, calls) -> None:
    (tmp_path / "configs").mkdir()
    (tmp_path / "configs" / "schema_aliases.yaml").write_text("aliases: {}\n", encoding="utf-8")
    validator.validation_lines(WORKBOOK, "0", tmp_path)
    assert calls == [(WORKBOOK, tmp_path / "configs", 0)]


@pytest.mark.parametrize("make", [lambda root: None, lambda root: (root / "configs").mkdir()])
def test_project_without_config_files_passes_none(tmp_path, calls, make) -> None:
    make(tmp_path)
    validator.validation_lines(WORKBOOK, "0", tmp_path)
    assert calls == [(WORKBOOK, None, 0)]


def test_no_project_root_passes_none(calls) -> None:
    validator.validation_lines(WORKBOOK, "0", None)
    assert calls == [(WORKBOOK, None, 0)]


def test_sheet_is_passed_as_the_integer_the_run_uses(tmp_path, calls) -> None:
    validator.validation_lines(WORKBOOK, "1", tmp_path)
    assert calls == [(WORKBOOK, None, 1)]


def test_writes_nothing(tmp_path) -> None:
    project = tmp_path / "project"
    (project / "configs").mkdir(parents=True)
    (project / "configs" / "schema_aliases.yaml").write_text("aliases: {}\n", encoding="utf-8")
    xlsx = _invalid_workbook(tmp_path)
    before = _files(tmp_path)
    validator.validation_lines(xlsx, "0", project)
    assert _files(tmp_path) == before


# --- the checks before validation starts -----------------------------------


@pytest.mark.parametrize("make", [lambda tmp: None, lambda tmp: tmp / "missing.xlsx"])
def test_no_workbook_is_one_line(tmp_path, make) -> None:
    assert validator.check_inputs(make(tmp_path), "0") == "Cannot validate: choose an input workbook that exists."


@pytest.mark.parametrize("sheet", ["", "x", "-1", "1.0", " 0"])
def test_sheet_that_the_run_refuses_is_one_line(sheet) -> None:
    assert validator.check_inputs(WORKBOOK, sheet) == (
        "Cannot validate: the sheet index must be a zero based integer such as 0, 1, or 2."
    )


def test_ready_to_validate() -> None:
    assert validator.check_inputs(WORKBOOK, "0") is None


# --- the config dir rule, shared with write_stage_configs ------------------


@pytest.mark.parametrize("name", ["08_stage4.yaml", "08_stage4.yml"])
def test_run_config_dir_with_a_config_file(tmp_path, name) -> None:
    (tmp_path / "configs").mkdir()
    (tmp_path / "configs" / name).write_text("{}\n", encoding="utf-8")
    assert run_config_dir(tmp_path) == tmp_path / "configs"


def test_run_config_dir_without_config_files(tmp_path) -> None:
    assert run_config_dir(tmp_path) is None
    (tmp_path / "configs").mkdir()
    (tmp_path / "configs" / "notes.txt").write_text("", encoding="utf-8")
    assert run_config_dir(tmp_path) is None


def test_write_stage_configs_config_dir_is_unchanged(tmp_path) -> None:
    # No configs folder and the toggle off: nothing written, no config dir.
    assert write_stage_configs(tmp_path, compute_carbonate_internally=False).config_dir is None
    assert not (tmp_path / "configs").exists()
    # The toggle on writes 08_stage4.yaml, so the run passes the folder.
    assert write_stage_configs(tmp_path, compute_carbonate_internally=True).config_dir == tmp_path / "configs"
