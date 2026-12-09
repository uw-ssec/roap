"""roap export: the SDG 14.3.1 data sheet from a finished run (#20)."""

from __future__ import annotations

import csv
import re
import subprocess
from pathlib import Path

import openpyxl
import pandas as pd
import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
EXAMPLE = REPO_ROOT / "examples" / "example_data.xlsx"
EXPORT_CSV = Path("oa_stage4_outputs") / "data" / "analysis_ready_export.csv"
ANSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
REVIEW_FAIL_LINE = (
    "{n} REVIEW or FAIL rows are included; the sheet has no verdict column, "
    "so read docs/sdg1431-export.md before you upload it."
)


def _row(**overrides) -> dict:
    """One QC-flag export row with every column the command reads."""
    row = {
        "record_id": "S001",
        "cruise_id": "CRUISE-1",
        "sample_date": "2024-03-01T00:00:00Z",
        "latitude_deg": 5.5,
        "longitude_deg": 0.5,
        "depth_m": 2.0,
        "temperature_insitu_c": 24.0,
        "temperature_insitu_c_qc_flag": 2,
        "salinity": 34.0,
        "salinity_qc_flag": 2,
        "ta_best_umolkg": 2250.0,
        "ta_best_umolkg_qc_flag": 2,
        "ta_best_source": "ta_corrected_umolkg",
        "ph_best": 8.0,
        "ph_best_qc_flag": 2,
        "ph_best_source": "ph_after_phstd_qc",
        "ph_best_scale_norm": "total",
        "temperature_measurement_c": 25.0,
        "analysis_audit_status": "PASS",
        "analysis_audit_reason_codes": -999,
    }
    row.update(overrides)
    return row


def _output_root(tmp_path: Path, *rows: dict, columns: list | None = None) -> Path:
    """An output root holding only a Stage 4 QC-flag export made of ``rows``."""
    root = tmp_path / "out"
    csv = root / EXPORT_CSV
    csv.parent.mkdir(parents=True)
    pd.DataFrame(list(rows), columns=columns).to_csv(csv, index=False)
    return root


def _export(*args: object) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["roap", "export", *map(str, args)],
        capture_output=True,
        text=True,
        cwd=REPO_ROOT,
    )


def _data_rows(path: Path) -> list[tuple]:
    ws = openpyxl.load_workbook(path)["data"]
    return list(ws.iter_rows(min_row=3, values_only=True))


def test_help_lists_the_options() -> None:
    result = _export("--help")
    assert result.returncode == 0
    text = ANSI.sub("", result.stdout)
    for option in ("--out", "--format", "--overwrite"):
        assert option in text


def test_success_prints_counts_and_writes_the_sheet(tmp_path) -> None:
    root = _output_root(
        tmp_path,
        _row(),
        _row(record_id="S002", analysis_audit_status="REVIEW", analysis_audit_reason_codes="range_flag"),
        _row(record_id="S003", analysis_audit_status="FAIL", ph_best_source="ph_calculated"),
    )
    out = tmp_path / "sdg.xlsx"
    result = _export(root, "--out", out)
    assert result.returncode == 0, result.stderr
    assert result.stderr == ""
    assert result.stdout.splitlines() == [
        f"Wrote 3 rows to {out}",
        "  Stage 4 verdicts : 1 PASS, 1 REVIEW, 1 FAIL",
        "  ALKALI values    : 3 of 3 rows",
        "  PH_TOT values    : 2 of 3 rows (the rest are blank: not measured or missing)",
        REVIEW_FAIL_LINE.format(n=2),
    ]
    rows = _data_rows(out)
    assert len(rows) == 3
    assert [row[12] for row in rows] == [8.0, 8.0, None]


def test_all_pass_prints_no_review_fail_sentence(tmp_path) -> None:
    root = _output_root(tmp_path, _row(), _row(record_id="S002"))
    out = tmp_path / "sdg.xlsx"
    result = _export(root, "-o", out, "--format", "sdg1431")
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == [
        f"Wrote 2 rows to {out}",
        "  Stage 4 verdicts : 2 PASS, 0 REVIEW, 0 FAIL",
        "  ALKALI values    : 2 of 2 rows",
        "  PH_TOT values    : 2 of 2 rows",
    ]


def test_cruise_id_text_survives(tmp_path) -> None:
    root = _output_root(tmp_path, _row(cruise_id="007"), _row(record_id="S002", cruise_id="NA"))
    out = tmp_path / "sdg.xlsx"
    result = _export(root, "--out", out)
    assert result.returncode == 0, result.stderr
    assert [row[0] for row in _data_rows(out)] == ["007", "NA"]


def test_uppercase_xlsx_suffix_is_accepted(tmp_path) -> None:
    root = _output_root(tmp_path, _row())
    out = tmp_path / "SDG.XLSX"
    result = _export(root, "--out", out)
    assert result.returncode == 0, result.stderr
    assert out.is_file()


@pytest.mark.parametrize("name", ["sdg.csv", "sdg.xls", "sdg"])
def test_out_must_end_in_xlsx(tmp_path, name) -> None:
    root = _output_root(tmp_path, _row())
    out = tmp_path / name
    result = _export(root, "--out", out)
    assert result.returncode == 2
    assert ".xlsx" in ANSI.sub("", result.stderr)
    assert not out.exists()


def test_out_is_required(tmp_path) -> None:
    root = _output_root(tmp_path, _row())
    result = _export(root)
    assert result.returncode == 2
    assert "--out" in ANSI.sub("", result.stderr)


def test_unknown_format_is_a_usage_error(tmp_path) -> None:
    root = _output_root(tmp_path, _row())
    out = tmp_path / "sdg.xlsx"
    result = _export(root, "--out", out, "--format", "netcdf")
    assert result.returncode == 2
    stderr = ANSI.sub("", result.stderr)
    assert "--format" in stderr
    assert "netcdf" in stderr
    assert not out.exists()


def test_missing_export_csv(tmp_path) -> None:
    out = tmp_path / "sdg.xlsx"
    result = _export(tmp_path / "nowhere", "--out", out)
    assert result.returncode == 1
    assert result.stdout == ""
    assert result.stderr.splitlines() == [
        f"Error: QC-flag export not found: {tmp_path / 'nowhere' / EXPORT_CSV}. "
        "`roap run` writes it; give the OUTPUT_ROOT of a finished run."
    ]
    assert not out.exists()


def test_existing_output_needs_overwrite(tmp_path) -> None:
    root = _output_root(tmp_path, _row())
    out = tmp_path / "sdg.xlsx"
    out.write_bytes(b"keep me")
    result = _export(root, "--out", out)
    assert result.returncode == 1
    assert result.stderr.splitlines() == [f"Error: {out} already exists; pass --overwrite to replace it"]
    assert "overwrite=True" not in result.stderr
    assert out.read_bytes() == b"keep me"

    result = _export(root, "--out", out, "--overwrite")
    assert result.returncode == 0, result.stderr
    assert len(_data_rows(out)) == 1


def test_missing_column_is_reported(tmp_path) -> None:
    row = _row()
    del row["ph_best_scale_norm"]
    root = _output_root(tmp_path, row)
    out = tmp_path / "sdg.xlsx"
    result = _export(root, "--out", out)
    assert result.returncode == 1
    assert result.stderr.splitlines() == [
        "Error: QC-flag export is missing required column(s): ph_best_scale_norm"
    ]
    assert not out.exists()


def test_missing_verdict_column_is_reported(tmp_path) -> None:
    row = _row()
    del row["analysis_audit_status"]
    root = _output_root(tmp_path, row)
    out = tmp_path / "sdg.xlsx"
    result = _export(root, "--out", out)
    assert result.returncode == 1
    assert result.stderr.splitlines() == [
        "Error: QC-flag export is missing required column(s): analysis_audit_status"
    ]
    assert not out.exists()


def test_ph_not_on_total_scale_is_reported(tmp_path) -> None:
    root = _output_root(tmp_path, _row(ph_best_scale_norm="nbs"))
    out = tmp_path / "sdg.xlsx"
    result = _export(root, "--out", out)
    assert result.returncode == 1
    assert result.stderr.splitlines() == [
        "Error: The SDG 14.3.1 portal accepts total-scale pH only; 1 rows "
        "with a measured pH are on another scale (nbs: 1)"
    ]
    assert not out.exists()


def test_zero_rows_is_an_error(tmp_path) -> None:
    root = _output_root(tmp_path, columns=list(_row()))
    out = tmp_path / "sdg.xlsx"
    result = _export(root, "--out", out)
    assert result.returncode == 1
    assert result.stderr.splitlines() == [f"Error: {root / EXPORT_CSV} has no rows to export"]
    assert not out.exists()


def test_empty_export_file_is_an_error(tmp_path) -> None:
    root = tmp_path / "out"
    csv = root / EXPORT_CSV
    csv.parent.mkdir(parents=True)
    csv.write_bytes(b"")
    out = tmp_path / "sdg.xlsx"
    result = _export(root, "--out", out)
    assert result.returncode == 1
    assert result.stderr.splitlines() == [f"Error: {csv} has no rows to export"]
    assert not out.exists()


def test_write_failure_is_reported(tmp_path) -> None:
    root = _output_root(tmp_path, _row())
    out = tmp_path / "nodir" / "sdg.xlsx"
    result = _export(root, "--out", out)
    assert result.returncode == 1
    lines = result.stderr.splitlines()
    assert len(lines) == 1
    assert lines[0].startswith(f"Error: could not write {out}: ")
    assert "Traceback" not in result.stderr
    assert not out.parent.exists()


@pytest.fixture(scope="module")
def example_run(tmp_path_factory) -> Path:
    """The example workbook run through the whole pipeline, in process."""
    from roap.pipeline import run_pipeline

    root = tmp_path_factory.mktemp("example_run")
    run_pipeline(EXAMPLE, root, None, log=lambda _msg: None)
    return root


def test_end_to_end_on_the_example_workbook(example_run, tmp_path) -> None:
    out = tmp_path / "sdg.xlsx"
    result = _export(example_run, "--out", out)
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == [
        f"Wrote 20 rows to {out}",
        "  Stage 4 verdicts : 16 PASS, 1 REVIEW, 3 FAIL",
        "  ALKALI values    : 20 of 20 rows",
        "  PH_TOT values    : 20 of 20 rows",
        REVIEW_FAIL_LINE.format(n=4),
    ]
    assert len(_data_rows(out)) == 20


# =============================================================================
# --metadata-values
# =============================================================================


def _meta_rows(path: Path) -> list[list[str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.reader(handle))


def test_help_lists_metadata_values() -> None:
    result = _export("--help")
    assert result.returncode == 0
    assert "--metadata-values" in ANSI.sub("", result.stdout)


def test_metadata_values_are_written_after_the_sheet(tmp_path) -> None:
    root = _output_root(tmp_path, _row(cruise_id="Café-1"))
    out = tmp_path / "sdg.xlsx"
    meta = tmp_path / "meta.csv"
    result = _export(root, "--out", out, "--metadata-values", meta)
    assert result.returncode == 0, result.stderr
    assert result.stderr == ""
    assert result.stdout.splitlines() == [
        f"Wrote 1 rows to {out}",
        "  Stage 4 verdicts : 1 PASS, 0 REVIEW, 0 FAIL",
        "  ALKALI values    : 1 of 1 rows",
        "  PH_TOT values    : 1 of 1 rows",
        f"  Metadata values  : 28 written to {meta}",
    ]
    assert len(_data_rows(out)) == 1
    rows = _meta_rows(meta)
    assert rows[0] == ["number", "element", "value"]
    assert len(rows) == 29
    by_number = {int(number): (element, value) for number, element, value in rows[1:]}
    assert by_number[59] == ("Cruise ID", "Café-1")
    assert by_number[41] == (
        "First day of measurement included in data file (YYYY-MM-DD or YYYY-MM-DDTHH:MM:SS)",
        "2024-03-01",
    )
    assert by_number[43][1] == "0.5"
    assert by_number[65] == ("Depth: Variable unit", "m")


def test_metadata_values_must_end_in_csv(tmp_path) -> None:
    root = _output_root(tmp_path, _row())
    out = tmp_path / "sdg.xlsx"
    meta = tmp_path / "meta.xlsx"
    result = _export(root, "--out", out, "--metadata-values", meta)
    assert result.returncode == 2
    assert ".csv" in ANSI.sub("", result.stderr)
    assert not out.exists()
    assert not meta.exists()


def test_existing_metadata_values_need_overwrite(tmp_path) -> None:
    root = _output_root(tmp_path, _row())
    out = tmp_path / "sdg.xlsx"
    meta = tmp_path / "meta.csv"
    meta.write_bytes(b"keep me")
    result = _export(root, "--out", out, "--metadata-values", meta)
    assert result.returncode == 1
    assert result.stdout == ""
    assert result.stderr.splitlines() == [
        f"Error: {meta} already exists; pass --overwrite to replace it"
    ]
    assert meta.read_bytes() == b"keep me"
    assert not out.exists()

    result = _export(root, "--out", out, "--metadata-values", meta, "--overwrite")
    assert result.returncode == 0, result.stderr
    assert _meta_rows(meta)[0] == ["number", "element", "value"]


def test_existing_out_refusal_writes_no_metadata_values(tmp_path) -> None:
    root = _output_root(tmp_path, _row())
    out = tmp_path / "sdg.xlsx"
    out.write_bytes(b"keep me")
    meta = tmp_path / "meta.csv"
    result = _export(root, "--out", out, "--metadata-values", meta)
    assert result.returncode == 1
    assert result.stderr.splitlines() == [
        f"Error: {out} already exists; pass --overwrite to replace it"
    ]
    assert out.read_bytes() == b"keep me"
    assert not meta.exists()


def test_out_and_metadata_values_naming_the_same_file_is_an_error(tmp_path) -> None:
    root = _output_root(tmp_path, _row())
    out = tmp_path / "sdg.xlsx"
    meta = tmp_path / "meta.csv"
    try:
        meta.symlink_to(out)
    except OSError as exc:
        pytest.skip(f"cannot create a symlink here: {exc}")
    result = _export(root, "--out", out, "--metadata-values", meta, "--overwrite")
    assert result.returncode == 1
    assert result.stdout == ""
    assert result.stderr.splitlines() == [
        f"Error: --out and --metadata-values name the same file: {out}"
    ]
    assert not out.exists()


def test_metadata_values_may_not_name_the_qc_flag_export(tmp_path) -> None:
    root = _output_root(tmp_path, _row())
    source = root / EXPORT_CSV
    before = source.read_bytes()
    out = tmp_path / "sdg.xlsx"
    result = _export(root, "--out", out, "--metadata-values", source, "--overwrite")
    assert result.returncode == 1
    assert result.stdout == ""
    assert result.stderr.splitlines() == [
        f"Error: --metadata-values names the QC-flag export this command reads: {source}"
    ]
    assert source.read_bytes() == before
    assert not out.exists()


def test_metadata_values_write_failure_is_reported(tmp_path) -> None:
    root = _output_root(tmp_path, _row())
    out = tmp_path / "sdg.xlsx"
    meta = tmp_path / "nodir" / "meta.csv"
    result = _export(root, "--out", out, "--metadata-values", meta)
    assert result.returncode == 1
    assert result.stdout == ""
    lines = result.stderr.splitlines()
    assert len(lines) == 1
    assert lines[0].startswith(f"Error: could not write {meta}: ")
    assert "Traceback" not in result.stderr
    assert not meta.parent.exists()
    # The data sheet was written first and stays.
    assert len(_data_rows(out)) == 1


def test_end_to_end_metadata_values_on_the_example_workbook(example_run, tmp_path) -> None:
    out = tmp_path / "sdg.xlsx"
    meta = tmp_path / "meta.csv"
    result = _export(example_run, "--out", out, "--metadata-values", meta)
    assert result.returncode == 0, result.stderr
    lines = result.stdout.splitlines()
    assert lines[4] == f"  Metadata values  : 30 written to {meta}"
    assert lines[5] == REVIEW_FAIL_LINE.format(n=4)
    rows = _meta_rows(meta)
    assert len(rows) == 31
    assert [row[0] for row in rows[1:8]] == ["41", "42", "45", "46", "47", "48", "59"]
