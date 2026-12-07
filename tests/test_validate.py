"""Pre-flight validation of a raw workbook (#19).

``validate_workbook`` predicts what ``roap run`` would do on a workbook and a
config dir without running a Stage: an error is something the run stops on,
a warning something it flags. Each error class here is paired with a test
that the engine really stops on the same input.
"""

from __future__ import annotations

import json
import shutil
import time
from pathlib import Path

import pandas as pd
import pytest
import yaml

from roap import pipeline, qc_ta_ph, stage1a, stage1b, stage2, stage3, stage4
from roap.row_roles import assign_row_roles
from roap import schema, validate
from roap.common import read_excel_sheets
from roap.row_roles import DeclaredRoleMismatchError
from roap.stage_config import load_stage_config
from roap.validate import format_report, validate_workbook

REPO_ROOT = Path(__file__).resolve().parent.parent
WORKBOOK = REPO_ROOT / "examples" / "example_data.xlsx"
CRM_VALUES = REPO_ROOT / "configs" / "crm_certified_values.yaml"

# In the example workbook, frame index i is Excel row i + 2 (header is row 1).
CRM_ROW = 20  # RM213_1, Excel row 22


@pytest.fixture
def example() -> pd.DataFrame:
    return pd.read_excel(WORKBOOK)


def _write(path: Path, frames: dict) -> Path:
    with pd.ExcelWriter(path) as writer:
        for name, df in frames.items():
            df.to_excel(writer, sheet_name=name, index=False)
    return path


def _workbook(tmp_path: Path, df: pd.DataFrame) -> Path:
    return _write(tmp_path / "bench.xlsx", {"oa_data": df})


def _config_dir(tmp_path: Path, params: dict | None = None, aliases: dict | None = None) -> Path:
    cfg = tmp_path / "cfg"
    cfg.mkdir(parents=True)
    shutil.copy(CRM_VALUES, cfg / CRM_VALUES.name)
    if params is not None:
        (cfg / "02_ta_ph_qc.yaml").write_text(yaml.safe_dump({"parameters": params}))
    if aliases is not None:
        (cfg / "schema_aliases.yaml").write_text(yaml.safe_dump({"aliases": aliases}))
    return cfg


def _issues(report: dict, check: str) -> list:
    return [issue for issue in report["issues"] if issue["check"] == check]


def _run_qc(xlsx: Path, cfg_dir: Path | None = None) -> None:
    """Run Stage QC in process the way run_pipeline does, for the engine-side proof."""
    path = lambda stem: pipeline._stage_config_path(cfg_dir, stem, lambda _m: None)  # noqa: E731
    cfg = load_stage_config("qc", path("02_ta_ph_qc"), path("schema_aliases"))
    params = qc_ta_ph.qc_run_parameters(cfg.config.get("parameters") or {})
    cfg.load_crm_values(CRM_VALUES)
    qc_ta_ph.run(read_excel_sheets(xlsx, 0), cfg, params)


# --- the example workbook -------------------------------------------------


def test_example_workbook_has_no_errors() -> None:
    report = validate_workbook(WORKBOOK)
    assert report["valid"] is True
    # The one warning is the example's deliberate defect: S005 salinity 50.
    assert [(i["row"], i["column"], i["check"]) for i in report["issues"]] == [(6, "salinity", "out_of_range")]
    assert report["sheets"] == ["oa_data"]
    assert report["file"] == str(WORKBOOK)
    assert report["config_dir"] is None


def test_example_workbook_with_repo_configs_has_no_errors() -> None:
    report = validate_workbook(WORKBOOK, REPO_ROOT / "configs")
    assert report["n_errors"] == 0, report["issues"]


# --- missing columns ------------------------------------------------------


def test_missing_qc_column_is_an_error(tmp_path, example, capsys) -> None:
    xlsx = _workbook(tmp_path, example.drop(columns=["ta"]))
    report = validate_workbook(xlsx)
    [issue] = _issues(report, "missing_column")
    assert issue["sheet"] == "oa_data"
    assert issue["row"] is None
    assert issue["column"] == "ta"
    assert issue["severity"] == "error"
    assert "TA_COL column 'ta' not found" in issue["message"]
    assert report["valid"] is False
    assert capsys.readouterr() == ("", "")
    with pytest.raises(SystemExit, match="TA_COL column 'ta' not found"):
        _run_qc(xlsx)


def test_ambiguous_qc_column_is_an_error(tmp_path, example) -> None:
    # Configured TA_COL is absent and two raw synonyms are present.
    xlsx = _workbook(tmp_path, example.rename(columns={"ta": "ta_umol_kg"}).assign(ta_umolkg=example["ta"]))
    report = validate_workbook(xlsx)
    [issue] = _issues(report, "missing_column")
    assert (issue["column"], issue["severity"], issue["row"]) == ("ta", "error", None)
    assert "several raw synonyms are present" in issue["message"]
    with pytest.raises(SystemExit, match="several raw synonyms"):
        _run_qc(xlsx)


def test_missing_replicate_key_column_is_an_error(tmp_path, example) -> None:
    xlsx = _workbook(tmp_path, example.drop(columns=["station_id"]))
    report = validate_workbook(xlsx)
    [issue] = _issues(report, "missing_column")
    assert issue == {
        "sheet": "oa_data",
        "row": None,
        "column": "station_id",
        "severity": "error",
        "check": "missing_column",
        "message": (
            "No row has a value for station_id (read from: station_id, Station, station); "
            "`roap run` stops at Stage 2, which groups replicates by it."
        ),
    }
    # The engine: the whole run stops at Stage 2 on the same workbook.
    with pytest.raises(SystemExit):
        pipeline.run_pipeline(xlsx, tmp_path / "out", log=lambda _m: None)


def test_missing_schema_column_that_does_not_stop_is_a_warning(tmp_path, example) -> None:
    xlsx = _workbook(tmp_path, example.drop(columns=["latitude_deg"]))
    report = validate_workbook(xlsx)
    [issue] = _issues(report, "missing_column")
    assert issue == {
        "sheet": "oa_data",
        "row": None,
        "column": "latitude_deg",
        "severity": "warning",
        "check": "missing_column",
        "message": (
            "No row has a value for latitude_deg (read from: latitude_deg, latitude, lattitude, lat); "
            "the run completes, but every row is flagged as missing it."
        ),
    }
    assert report["valid"] is True


def test_engine_stop_in_a_sheet_check_is_an_error(tmp_path, example, capsys) -> None:
    # Two pH synonyms in one conflict group disagree: Stage 1A stops.
    example.loc[3, "ph_calculated"] = 9.6  # checked after ph_observed
    xlsx = _workbook(tmp_path, example.assign(ph_observed=example["pH_lab"] + 0.1))
    report = validate_workbook(xlsx)
    [issue] = _issues(report, "run_stops")
    # The stop on ph_observed does not end the checks of the other columns.
    assert (5, "ph_calculated") in [(i["row"], i["column"]) for i in _issues(report, "out_of_range")]
    assert (issue["sheet"], issue["row"], issue["column"], issue["severity"]) == ("oa_data", None, None, "error")
    assert issue["message"].startswith("Conflicting aliases for canonical column 'ph_observed'")
    assert capsys.readouterr() == ("", "")
    with pytest.raises(SystemExit):
        pipeline.run_pipeline(xlsx, tmp_path / "out", log=lambda _m: None)
    assert "Conflicting aliases for canonical column 'ph_observed'" in capsys.readouterr().err


# --- dtypes and ranges ----------------------------------------------------


def test_non_numeric_cell_is_a_warning(tmp_path, example) -> None:
    example["salinity"] = example["salinity"].astype(object)
    example.loc[2, "salinity"] = "34,1"
    report = validate_workbook(_workbook(tmp_path, example))
    assert _issues(report, "non_numeric") == [
        {
            "sheet": "oa_data",
            "row": 4,
            "column": "salinity",
            "severity": "warning",
            "check": "non_numeric",
            "message": "'34,1' is not a number; the run reads it as missing.",
        }
    ]


def test_out_of_range_value_is_a_warning(tmp_path, example) -> None:
    example.loc[3, "ph_calculated"] = 9.6
    report = validate_workbook(_workbook(tmp_path, example))
    assert _issues(report, "out_of_range") == [
        {
            "sheet": "oa_data",
            "row": 5,
            "column": "ph_calculated",
            "severity": "warning",
            "check": "out_of_range",
            "message": "9.6 is outside the plausible range 7.0 to 9.0 for ph_calculated; the run flags it.",
        },
        {
            "sheet": "oa_data",
            "row": 6,  # S005, the example's deliberate salinity defect
            "column": "salinity",
            "severity": "warning",
            "check": "out_of_range",
            "message": "50.0 is outside the plausible range 0.0 to 42.0 for salinity; the run flags it.",
        }
    ]


def test_missing_sentinel_is_not_reported(tmp_path, example) -> None:
    example["salinity"] = example["salinity"].astype(object)
    example.loc[1, "salinity"] = -999
    example.loc[2, "salinity"] = " -999.0 "
    report = validate_workbook(_workbook(tmp_path, example))
    assert [i for i in report["issues"] if i["row"] in (3, 4)] == []


# --- CRM batch ------------------------------------------------------------


def test_unknown_crm_batch_is_an_error(tmp_path, example) -> None:
    xlsx = _workbook(tmp_path, example)
    cfg = _config_dir(tmp_path, {"CRM_BATCH": "999"})
    report = validate_workbook(xlsx, cfg)
    [issue] = _issues(report, "unknown_crm_batch")
    assert (issue["sheet"], issue["row"], issue["column"], issue["severity"]) == (None, None, None, "error")
    assert issue["message"].startswith("Unknown CRM batch '999'. Known batches: ['180', ")
    with pytest.raises(SystemExit):
        _run_qc(xlsx, cfg)


def test_unknown_crm_batch_is_not_checked_with_an_override(tmp_path, example) -> None:
    cfg = _config_dir(tmp_path, {"CRM_BATCH": "999", "CRM_TA_OVERRIDE": 2200.0})
    report = validate_workbook(_workbook(tmp_path, example), cfg)
    assert _issues(report, "unknown_crm_batch") == []


def test_tag_batch_differing_from_crm_batch_is_a_warning(tmp_path, example) -> None:
    example.loc[CRM_ROW, "sample_tag"] = "RM220_1"
    example.loc[CRM_ROW + 1, "sample_tag"] = "RM_2"  # no batch number: not checked
    report = validate_workbook(_workbook(tmp_path, example))
    assert _issues(report, "crm_batch_mismatch") == [
        {
            "sheet": "oa_data",
            "row": 22,
            "column": "sample_tag",
            "severity": "warning",
            "check": "crm_batch_mismatch",
            "message": (
                "Tag 'RM220_1' names CRM batch 220, but CRM_BATCH is 213; "
                "the run corrects TA with batch 213's certified value."
            ),
        }
    ]
    assert report["valid"] is True


@pytest.mark.parametrize("params", [{"CRM_TA_OVERRIDE": 2200.0}, {"CRM_CORRECT_TA": False}])
def test_tag_batch_check_is_skipped(tmp_path, example, params) -> None:
    example.loc[CRM_ROW, "sample_tag"] = "RM220_1"
    report = validate_workbook(_workbook(tmp_path, example), _config_dir(tmp_path, params))
    assert _issues(report, "crm_batch_mismatch") == []


# --- CRM TA ---------------------------------------------------------------


def test_crm_row_without_numeric_ta_is_an_error(tmp_path, example) -> None:
    example["ta"] = example["ta"].astype(object)
    example.loc[CRM_ROW, "ta"] = None
    example.loc[CRM_ROW + 2, "ta"] = "pending"
    xlsx = _workbook(tmp_path, example)
    report = validate_workbook(xlsx)
    assert [(i["row"], i["column"], i["severity"]) for i in _issues(report, "crm_ta_missing")] == [
        (22, "ta", "error"),
        (24, "ta", "error"),
    ]
    assert _issues(report, "crm_ta_missing")[1]["message"] == (
        "CRM row (Tag 'RM213_3') has a non-numeric TA 'pending'; `roap run` stops at Stage QC. "
        "Fill in the TA, or set NO_REQUIRE_TA_FOR_CRM."
    )
    # The CRM TA error is not repeated as a non-numeric warning.
    assert _issues(report, "non_numeric") == []
    with pytest.raises(SystemExit):
        _run_qc(xlsx)


def test_crm_ta_is_not_required_when_configured_off(tmp_path, example) -> None:
    example.loc[CRM_ROW, "ta"] = None
    cfg = _config_dir(tmp_path, {"NO_REQUIRE_TA_FOR_CRM": True})
    report = validate_workbook(_workbook(tmp_path, example), cfg)
    assert _issues(report, "crm_ta_missing") == []


# --- mis-tagged rows ------------------------------------------------------


def test_mistagged_reference_row_is_an_error(tmp_path, example) -> None:
    example.loc[0, ["sample_tag", "crm_or_sample"]] = ["Batch213_1", "crm"]
    xlsx = _workbook(tmp_path, example)
    report = validate_workbook(xlsx)
    assert _issues(report, "role_mismatch") == [
        {
            "sheet": "oa_data",
            "row": 2,
            "column": "crm_or_sample",
            "severity": "error",
            "check": "role_mismatch",
            "message": (
                "crm_or_sample 'crm' declares a CRM, but Tag 'Batch213_1' gives SAMPLE; "
                "`roap run` stops at Stage QC. Correct the Tag prefix or the crm_or_sample value."
            ),
        }
    ]
    with pytest.raises(DeclaredRoleMismatchError):
        _run_qc(xlsx)


# --- configs, aliases and sheets ------------------------------------------


def test_user_alias_file_is_honoured(tmp_path, example) -> None:
    example = example.rename(columns={"ta": "Alk_Total"})
    example["Alk_Total"] = example["Alk_Total"].astype(object)
    example.loc[0, "Alk_Total"] = "high"
    xlsx = _workbook(tmp_path, example)
    without = validate_workbook(xlsx, _config_dir(tmp_path / "a"))
    assert [i["column"] for i in _issues(without, "missing_column")] == ["ta"]

    report = validate_workbook(xlsx, _config_dir(tmp_path / "b", aliases={"ta_umol_kg": ["Alk_Total"]}))
    assert report["n_errors"] == 0, report["issues"]
    assert [(i["row"], i["column"]) for i in _issues(report, "non_numeric")] == [(2, "Alk_Total")]


def test_all_sheets_report_their_sheet_name(tmp_path, example) -> None:
    leg1 = example.copy()
    leg2 = example.drop(columns=["latitude_deg"])
    xlsx = _write(tmp_path / "legs.xlsx", {"leg1": leg1, "leg2": leg2})
    report = validate_workbook(xlsx, _config_dir(tmp_path, {"SHEET": "all"}))
    assert report["sheets"] == ["leg1", "leg2"]
    assert [(i["sheet"], i["row"], i["check"]) for i in report["issues"]] == [
        (None, None, "multiple_sheets"),
        ("leg1", 6, "out_of_range"),
        ("leg2", None, "missing_column"),
        ("leg2", 6, "out_of_range"),
    ]


def test_config_sheet_wins_over_argument(tmp_path, example) -> None:
    xlsx = _write(tmp_path / "legs.xlsx", {"first": example, "second": example})
    report = validate_workbook(xlsx, _config_dir(tmp_path, {"SHEET": "second"}), sheet=0)
    assert report["sheets"] == ["second"]


# --- ordinary problems are issues, never exceptions or output -------------


def _only_issue(report: dict) -> dict:
    assert report["valid"] is False
    [issue] = report["issues"]
    assert (issue["sheet"], issue["row"], issue["column"], issue["severity"]) == (None, None, None, "error")
    return issue


def test_missing_file(tmp_path, capsys) -> None:
    issue = _only_issue(validate_workbook(tmp_path / "nope.xlsx"))
    assert issue["check"] == "workbook_unreadable"
    assert "Excel file not found" in issue["message"]
    assert capsys.readouterr() == ("", "")


def test_not_a_workbook(tmp_path, capsys) -> None:
    bad = tmp_path / "bench.xlsx"
    bad.write_text("not a workbook")
    issue = _only_issue(validate_workbook(bad))
    assert issue["check"] == "workbook_unreadable"
    assert capsys.readouterr() == ("", "")


def test_missing_sheet(capsys) -> None:
    issue = _only_issue(validate_workbook(WORKBOOK, sheet="nope"))
    assert issue["check"] == "workbook_unreadable"
    assert "Sheet 'nope' not found" in issue["message"]
    assert capsys.readouterr() == ("", "")


@pytest.mark.parametrize(
    ("params", "expected"),
    [
        ({"NOT_A_PARAMETER": 1}, "unknown parameter(s) ['NOT_A_PARAMETER']"),
        ({"MIN_CRM_N": 0}, "MIN_CRM_N must be >= 1"),
        ({"CRM_CORRECT_TA": "maybe"}, "Cannot interpret boolean parameter value: 'maybe'"),
    ],
)
def test_unusable_qc_config(tmp_path, capsys, params, expected) -> None:
    issue = _only_issue(validate_workbook(WORKBOOK, _config_dir(tmp_path, params)))
    assert issue["check"] == "config_invalid"
    assert expected in issue["message"]
    assert capsys.readouterr() == ("", "")


def test_unusable_alias_file(tmp_path) -> None:
    issue = _only_issue(validate_workbook(WORKBOOK, _config_dir(tmp_path, aliases={"not_canonical": ["x"]})))
    assert issue["check"] == "config_invalid"
    assert "unknown canonical column 'not_canonical'" in issue["message"]


def test_missing_crm_values_file(tmp_path, capsys) -> None:
    cfg = tmp_path / "cfg"
    cfg.mkdir()  # a config dir without crm_certified_values.yaml
    report = validate_workbook(WORKBOOK, cfg)
    [issue] = _issues(report, "config_invalid")
    assert issue["severity"] == "error"
    assert "CRM certified-values file not found" in issue["message"]
    assert capsys.readouterr() == ("", "")


def test_missing_config_dir(tmp_path) -> None:
    issue = _only_issue(validate_workbook(WORKBOOK, tmp_path / "nope"))
    assert issue["check"] == "config_invalid"
    assert "Config directory not found" in issue["message"]


# --- no pipeline, no files, fast ------------------------------------------


def test_runs_no_stage_and_writes_no_file(tmp_path, monkeypatch, example) -> None:
    def forbidden(*_a, **_k):
        raise AssertionError("validate must not run a Stage")

    for module in (qc_ta_ph, stage1a, stage1b, stage2, stage3, stage4):
        monkeypatch.setattr(module, "run", forbidden)
    monkeypatch.setattr(pipeline, "run_pipeline", forbidden)
    example.loc[0, ["sample_tag", "crm_or_sample"]] = ["Batch213_1", "crm"]
    xlsx = _workbook(tmp_path, example)
    cfg = _config_dir(tmp_path)
    (tmp_path / "work").mkdir()
    monkeypatch.chdir(tmp_path / "work")
    before = sorted(tmp_path.rglob("*"))
    report = validate_workbook(xlsx, cfg)
    assert report["n_errors"] == 1
    assert sorted(tmp_path.rglob("*")) == before


def test_example_validates_in_under_five_seconds() -> None:
    start = time.perf_counter()
    validate_workbook(WORKBOOK, REPO_ROOT / "configs")
    assert time.perf_counter() - start < 5.0


# --- report format --------------------------------------------------------


def test_report_is_json_serialisable(tmp_path, example) -> None:
    example.loc[0, ["sample_tag", "crm_or_sample"]] = [None, "crm"]
    example.loc[CRM_ROW, "ta"] = None
    example.loc[CRM_ROW + 1, "sample_tag"] = "RM220_2"
    report = validate_workbook(_workbook(tmp_path, example))
    assert {i["check"] for i in report["issues"]} == {
        "role_mismatch",
        "crm_ta_missing",
        "crm_batch_mismatch",
        "out_of_range",
    }
    assert json.loads(json.dumps(report)) == report


def test_format_report(tmp_path, example) -> None:
    example.loc[0, ["sample_tag", "crm_or_sample"]] = ["Batch213_1", "crm"]
    report = validate_workbook(_workbook(tmp_path, example))
    assert format_report(report) == [
        f"INVALID: {tmp_path / 'bench.xlsx'} has 1 error and 1 warning.",
        "ERROR sheet oa_data, row 2, column crm_or_sample [role_mismatch]: "
        "crm_or_sample 'crm' declares a CRM, but Tag 'Batch213_1' gives SAMPLE; "
        "`roap run` stops at Stage QC. Correct the Tag prefix or the crm_or_sample value.",
        "WARNING sheet oa_data, row 6, column salinity [out_of_range]: "
        "50.0 is outside the plausible range 0.0 to 42.0 for salinity; the run flags it.",
    ]


def test_format_report_valid() -> None:
    report = {"valid": True, "file": "bench.xlsx", "n_errors": 0, "n_warnings": 0, "issues": []}
    assert format_report(report) == ["VALID: bench.xlsx has 0 errors and 0 warnings."]


# --- cases where the run stops after Stage QC (#19 review) -----------------


@pytest.mark.parametrize(("stage", "stem"), [("stage1b", "05_stage1b"), ("stage3", "07_stage3"), ("stage4", "08_stage4")])
def test_unusable_later_stage_config(tmp_path, stage, stem) -> None:
    cfg = _config_dir(tmp_path)
    (cfg / f"{stem}.yaml").write_text('compatible_pipeline_version: ">=9999.0"\n')
    report = validate_workbook(WORKBOOK, cfg)
    [issue] = _issues(report, "config_invalid")
    assert (issue["sheet"], issue["row"], issue["column"], issue["severity"]) == (None, None, None, "error")
    assert f"{stem}.yaml' requires pipeline version >=9999.0" in issue["message"]
    with pytest.raises(SystemExit, match="requires pipeline version >=9999.0"):
        load_stage_config(stage, cfg / f"{stem}.yaml")


def test_no_sample_row_with_every_replicate_key_is_an_error(tmp_path, example) -> None:
    # Each key column has values, but no Sample row has all of them.
    example.loc[0:9, "cruise_id"] = None
    example.loc[10:19, "station_id"] = None
    xlsx = _workbook(tmp_path, example)
    report = validate_workbook(xlsx)
    assert _issues(report, "missing_column") == []
    assert _issues(report, "replicate_keys_incomplete") == [
        {
            "sheet": "oa_data",
            "row": None,
            "column": None,
            "severity": "error",
            "check": "replicate_keys_incomplete",
            "message": (
                "No Sample row has a value for every replicate group key "
                "(cruise_id, transect_id, station_id, sample_id, depth_bin_m, sample_day); "
                "`roap run` stops at Stage 2, which groups replicates by them."
            ),
        }
    ]
    with pytest.raises(SystemExit):
        pipeline.run_pipeline(xlsx, tmp_path / "out", log=lambda _m: None)


def test_unparseable_replicate_key_counts_as_missing(tmp_path, example) -> None:
    # Stage 2 derives sample_day from sample_date; text that is not a date is missing.
    example["sample_date"] = example["sample_date"].astype(object)
    example.loc[0:19, "sample_date"] = "soon"
    report = validate_workbook(_workbook(tmp_path, example))
    assert [i["check"] for i in report["issues"] if i["severity"] == "error"] == ["replicate_keys_incomplete"]


def test_user_alias_conflict_is_an_error(tmp_path, example) -> None:
    example["Sal_PSS78"] = example["salinity"] + 1.0
    xlsx = _workbook(tmp_path, example)
    cfg = _config_dir(tmp_path, aliases={"salinity": ["Sal_PSS78"]})
    report = validate_workbook(xlsx, cfg)
    [issue] = _issues(report, "alias_conflict")
    assert (issue["sheet"], issue["row"], issue["column"], issue["severity"]) == ("oa_data", None, None, "error")
    assert issue["message"].startswith(
        "Conflicting aliases for canonical column 'salinity': 'Sal_PSS78' and 'salinity' hold different values."
    )
    # The engine: Stage 1A's call on the same frame and aliases stops.
    aliases = load_stage_config("stage1a", None, cfg / "schema_aliases.yaml").schema_aliases
    with pytest.raises(SystemExit, match="Conflicting aliases for canonical column 'salinity'"):
        schema.check_user_alias_conflicts(read_excel_sheets(xlsx, 0)["oa_data"], aliases, after_stage1a=False)


def test_all_with_several_sheets_is_an_error(tmp_path, example) -> None:
    xlsx = _write(tmp_path / "legs.xlsx", {"leg1": example, "leg2": example})
    report = validate_workbook(xlsx, _config_dir(tmp_path, {"SHEET": "all"}))
    assert report["sheets"] == ["leg1", "leg2"]
    assert _issues(report, "multiple_sheets") == [
        {
            "sheet": None,
            "row": None,
            "column": None,
            "severity": "error",
            "check": "multiple_sheets",
            "message": (
                "SHEET is 'all' and the workbook has 2 sheets; `roap run` stops at the Stage 1A "
                "handoff, which reads one sheet's Stage QC output. Set SHEET to one sheet name."
            ),
        }
    ]
    # The engine: the Stage 1A handoff stops on Stage QC's output for two sheets.
    for name in ("leg1", "leg2"):
        (tmp_path / "qc" / f"sheet_{name}" / "data").mkdir(parents=True)
        (tmp_path / "qc" / f"sheet_{name}" / "data" / "derived.csv").write_text("a\n1\n")
    with pytest.raises(SystemExit, match="Multiple derived.csv files found"):
        pipeline._qc_derived_csv(tmp_path / "qc", xlsx, "all")


def test_all_with_one_sheet_is_fine(tmp_path, example) -> None:
    report = validate_workbook(_workbook(tmp_path, example), _config_dir(tmp_path, {"SHEET": "all"}))
    assert report["n_errors"] == 0


def test_validator_bug_in_a_sheet_check_is_not_an_issue(monkeypatch) -> None:
    def bug(*_a, **_k):
        raise KeyError("validator bug")

    monkeypatch.setattr(validate, "_check_canonicals", bug)
    with pytest.raises(KeyError, match="validator bug"):
        validate_workbook(WORKBOOK)


def _stage2_config(cfg: Path, keys) -> Path:
    (cfg / "06_stage2.yaml").write_text(yaml.safe_dump({"replicate_group_keys": keys}))
    return cfg


def _harmonise(df: pd.DataFrame, keys) -> None:
    """Stage 2's replicate grouping, the step that stops on unusable keys."""
    defaults = load_stage_config("stage2").config
    stage2.replicate_harmonise(
        df.assign(row_role=assign_row_roles(df)),
        requested_keys=keys,
        mean_whitelist=defaults["replicate_mean_vars"],
        consistency_cols=defaults["replicate_consistency_check_columns"],
        sd_thresholds=defaults["replicate_sd_thresholds"],
        conflict_class_map=defaults["replicate_conflict_field_classes"],
    )


@pytest.mark.parametrize(
    "keys", [["cruise_id", "station_id", "sample_month"], ["cruise_id", "station_id", "depth_round_m"]]
)
def test_other_derived_replicate_keys_are_derived(tmp_path, keys) -> None:
    report = validate_workbook(WORKBOOK, _stage2_config(_config_dir(tmp_path), keys))
    assert report["n_errors"] == 0, report["issues"]
    # The engine: Stage 2's own key derivation finds complete Sample rows on the same data.
    df = stage2.add_time_and_depth_keys(read_excel_sheets(WORKBOOK, 0)["oa_data"], [])
    sample = assign_row_roles(df) == "SAMPLE"
    assert (stage2._complete_key_mask(df, keys) & sample).any()


@pytest.mark.parametrize(("keys", "engine_error"), [(None, TypeError), ([], SystemExit)])
def test_null_or_empty_replicate_keys_are_a_config_error(tmp_path, keys, engine_error) -> None:
    report = validate_workbook(WORKBOOK, _stage2_config(_config_dir(tmp_path), keys))
    [issue] = [i for i in report["issues"] if i["severity"] == "error"]
    assert (issue["sheet"], issue["row"], issue["column"], issue["check"]) == (None, None, None, "config_invalid")
    assert f"replicate_group_keys must be a non-empty list of columns, got {keys!r}" in issue["message"]
    with pytest.raises(engine_error):
        _harmonise(read_excel_sheets(WORKBOOK, 0)["oa_data"], keys)


def test_replicate_keys_that_are_not_columns_are_an_error(tmp_path) -> None:
    report = validate_workbook(WORKBOOK, _stage2_config(_config_dir(tmp_path), ["not_a_column"]))
    assert _issues(report, "replicate_keys_incomplete") == [
        {
            "sheet": "oa_data",
            "row": None,
            "column": None,
            "severity": "error",
            "check": "replicate_keys_incomplete",
            "message": (
                "None of the replicate group keys ['not_a_column'] is a column; "
                "`roap run` stops at Stage 2, which groups replicates by them."
            ),
        }
    ]
    with pytest.raises(SystemExit):
        _harmonise(read_excel_sheets(WORKBOOK, 0)["oa_data"], ["not_a_column"])
