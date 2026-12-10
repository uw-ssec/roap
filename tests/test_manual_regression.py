"""tools/manual_regression.py: the pre-release check of ADR-0008.

The real check runs on the unpublished April 2026 workbook, which never enters
this repository, so these tests run the script on the synthetic example
workbook instead. Its Stage 4 verdicts with the shipped configs are
16 PASS, 1 REVIEW, 3 FAIL, plus 4 CRM_QC and 3 STD_QC rows.
"""

import hashlib
import importlib.util
import io
import json
import os
import subprocess
import sys
from pathlib import Path

import pandas as pd
import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPT = REPO_ROOT / "tools" / "manual_regression.py"
EXAMPLE = REPO_ROOT / "examples" / "example_data.xlsx"

_spec = importlib.util.spec_from_file_location("manual_regression", SCRIPT)
mr = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mr)


def _run(*args: str) -> subprocess.CompletedProcess:
    env = {k: v for k, v in os.environ.items() if k != "GIT_COMMIT"}
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        capture_output=True,
        text=True,
        cwd=REPO_ROOT,
        env=env,
        timeout=600,
    )


@pytest.fixture(scope="module")
def matching(tmp_path_factory):
    out = tmp_path_factory.mktemp("match")
    result = _run(str(EXAMPLE), "--output-root", str(out), "--expect", "16", "1", "3")
    return result, out


def test_matching_counts_exit_zero(matching) -> None:
    result, _ = matching
    assert result.returncode == 0, result.stdout + result.stderr
    assert "RESULT: MATCH" in result.stdout


def test_summary_holds_counts_and_no_sample_data(matching) -> None:
    _, out = matching
    text = (out / "manual_regression_summary.json").read_text(encoding="utf-8")
    summary = json.loads(text)

    assert summary["expected"] == {"PASS": 16, "REVIEW": 1, "FAIL": 3}
    assert summary["actual"] == {"PASS": 16, "REVIEW": 1, "FAIL": 3, "CRM_QC": 4, "STD_QC": 3}
    # The REVIEW row is out of range; the three FAIL rows are one missing key
    # and two Stage 3 strict failures. CRM and Standard rows are not counted.
    assert summary["reason_codes_on_review_and_fail"] == {
        "missing_key": 1,
        "range_flag": 1,
        "stage3_issue": 2,
        "stage3_strict_issue": 2,
    }
    assert summary["result"] == "MATCH"
    assert summary["workbook"] == {
        "name": "example_data.xlsx",
        "sha256": hashlib.sha256(EXAMPLE.read_bytes()).hexdigest(),
    }
    head = subprocess.run(
        ["git", "rev-parse", "HEAD"], capture_output=True, text=True, cwd=REPO_ROOT
    ).stdout.strip()
    assert summary["git_commit"] == head
    assert summary["config_dir"] == "configs"

    tags = pd.read_excel(EXAMPLE)["sample_tag"].dropna().astype(str)
    leaked = [tag for tag in tags if tag in text]
    assert not leaked, f"summary names sample tags: {leaked}"


def test_default_expectation_mismatches_on_example(tmp_path: Path) -> None:
    result = _run(str(EXAMPLE), "--output-root", str(tmp_path))

    assert result.returncode == 1, result.stdout + result.stderr
    assert "RESULT: MISMATCH" in result.stdout
    for line in (
        "PASS          22       16  differs",
        "REVIEW        16        1  differs",
        "FAIL           0        3  differs",
    ):
        assert line in result.stdout
    summary = json.loads((tmp_path / "manual_regression_summary.json").read_text(encoding="utf-8"))
    assert summary["expected"] == {"PASS": 22, "REVIEW": 16, "FAIL": 0}
    assert summary["result"] == "MISMATCH"


def test_missing_workbook_is_a_clean_error(tmp_path: Path) -> None:
    result = _run(str(tmp_path / "nope.xlsx"))

    assert result.returncode == 2
    assert "Workbook not found" in result.stderr
    assert "Traceback" not in result.stderr
    assert list(tmp_path.iterdir()) == []


def test_reason_tally_without_any_code() -> None:
    """An all-empty reason-code column is read as float; that is no codes."""
    df = pd.read_csv(io.StringIO("analysis_audit_status,analysis_audit_reason_codes\nPASS,\nPASS,\n"))
    assert mr.tally_reasons(df) == {}


def test_reason_tally_counts_review_and_fail_rows_only() -> None:
    df = pd.DataFrame(
        {
            "analysis_audit_status": ["PASS", "REVIEW", "FAIL", "FAIL", "CRM_QC"],
            "analysis_audit_reason_codes": [
                None,
                "range_flag",
                "missing_key;range_flag",
                "stage3_issue",
                "missing_key",
            ],
        }
    )
    assert mr.tally_reasons(df) == {"missing_key": 1, "range_flag": 2, "stage3_issue": 1}


def test_config_dir_is_relative_inside_the_repository(tmp_path: Path) -> None:
    assert mr.summary_config_dir(REPO_ROOT / "configs") == "configs"
    assert mr.summary_config_dir(REPO_ROOT / "tests" / "golden") == "tests/golden"
    assert mr.summary_config_dir(tmp_path) == tmp_path.as_posix()


def test_pipeline_stop_is_a_clean_error(tmp_path: Path) -> None:
    """run_pipeline checks the config dir before any Stage runs."""
    out = tmp_path / "out"
    result = _run(
        str(EXAMPLE), "--config-dir", str(tmp_path / "no_configs"), "--output-root", str(out)
    )

    assert result.returncode == 2
    assert "Pipeline stopped:" in result.stderr
    assert "Config directory not found" in result.stderr
    assert "Traceback" not in result.stderr
    assert not (out / "manual_regression_summary.json").exists()


def test_release_skill_runs_the_check_before_the_tag() -> None:
    """ADR-0008: the release skill sends the releaser to this check before tagging."""
    skill = (REPO_ROOT / ".agents" / "skills" / "release" / "SKILL.md").read_text(encoding="utf-8")

    assert "docs/manual-regression.md" in skill
    assert skill.index("docs/manual-regression.md") < skill.index("git tag -a")
