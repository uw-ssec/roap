"""ROAP CLI — Typer-based command line interface.

The ``roap`` console script runs ``app``. Its commands are ``roap run``
(Stage QC and Stages 1A to 4 on one workbook, through
:func:`roap.pipeline.run_pipeline`), ``roap validate`` (check a workbook
before a run), ``roap export`` (write the SDG 14.3.1 Data Portal data sheet
from a finished run) and ``roap verify-bundle`` (check a run bundle's
SHA256 hashes). ``roap <command> --help`` describes each command's
arguments and options, from the command function's docstring and its
``typer.Option`` help texts.
"""

from __future__ import annotations

import json
from enum import Enum
from pathlib import Path
from typing import Optional

import typer

from . import __version__

app = typer.Typer(
    name="roap",
    help="Reproducible Ocean Acidification Pipeline (ROAP)",
    add_completion=False,
    no_args_is_help=True,
)


def version_callback(value: bool) -> None:
    """Print the version and exit when ``--version`` is given."""
    if value:
        typer.echo(f"roap {__version__}")
        raise typer.Exit()


@app.callback()
def main(
    version: Optional[bool] = typer.Option(
        None, "--version", "-v", callback=version_callback, is_eager=True, help="Show version and exit"
    ),
) -> None:
    """ROAP - Reproducible Ocean Acidification Pipeline."""


@app.command()
def run(
    input_xlsx: Path = typer.Argument(..., help="Path to the input Excel workbook"),
    output_root: Path = typer.Argument(..., help="Directory for every Stage's outputs"),
    config_dir: Optional[Path] = typer.Option(
        None, "--config-dir", "-c", help="Directory with per-Stage configs (02_ta_ph_qc.yaml ... 08_stage4.yaml)"
    ),
    sheet: int = typer.Option(0, "--sheet", min=0, help="Zero-based Excel sheet index"),
    start_from: str = typer.Option("02", "--start-from", help="Skip Stages before this one: 02, 04, 05, 06, 07 or 08"),
    no_parquet: bool = typer.Option(False, "--no-parquet", help="Write CSV only for Stages 1A to 4"),
    runs_dir: Optional[Path] = typer.Option(
        None, "--runs-dir", help="Where to write run_bundle_manifest.json (default: OUTPUT_ROOT/runs/<timestamp>)"
    ),
) -> None:
    """Run Stage QC and Stages 1A to 4 on one workbook, in process."""
    from .pipeline import run_pipeline

    try:
        result = run_pipeline(
            input_xlsx,
            output_root,
            config_dir,
            sheet=sheet,
            start_from=start_from,
            no_parquet=no_parquet,
            runs_dir=runs_dir,
            log=typer.echo,
        )
    except SystemExit as exc:
        if exc.code in (None, 0):
            raise
        if not isinstance(exc.code, int):
            typer.echo(f"Error: {exc.code}", err=True)
        raise typer.Exit(code=exc.code if isinstance(exc.code, int) else 2)

    typer.echo("Pipeline complete.")
    if result["final"] is not None:
        typer.echo(f"  Final deliverable : {result['final']}")
    typer.echo(f"  Run bundle        : {result['runs_dir'] / 'run_bundle_manifest.json'}")


@app.command()
def validate(
    input_xlsx: Path = typer.Argument(..., help="Path to input Excel workbook"),
    config_dir: Optional[Path] = typer.Option(None, "--config-dir", "-c", help="Directory containing stage config YAMLs"),
    sheet: int = typer.Option(0, "--sheet", min=0, help="Zero-based Excel sheet index"),
    json_output: bool = typer.Option(False, "--json", help="Output machine-readable JSON"),
) -> None:
    """Check a workbook before a run, without running a Stage or writing a file.

    Reports each issue with its sheet, Excel row and column. An error is
    something `roap run` would stop on; a warning is something the run
    completes with but flags or gets wrong. Exits 1 when there is an error, 0
    otherwise: warnings do not change the exit code.
    """
    from .validate import format_report, validate_workbook

    report = validate_workbook(input_xlsx, config_dir, sheet=sheet)
    if json_output:
        typer.echo(json.dumps(report, indent=2))
    else:
        for line in format_report(report):
            typer.echo(line)
    if not report["valid"]:
        raise typer.Exit(code=1)


class ExportFormat(str, Enum):
    """The formats ``roap export --format`` accepts: ``sdg1431``, the SDG 14.3.1 Data Portal data sheet."""

    sdg1431 = "sdg1431"


def _xlsx_path(value: Path) -> Path:
    if value.suffix.lower() != ".xlsx":
        raise typer.BadParameter(f"must end in .xlsx, got {value}")
    return value


def _csv_path(value: Optional[Path]) -> Optional[Path]:
    if value is not None and value.suffix.lower() != ".csv":
        raise typer.BadParameter(f"must end in .csv, got {value}")
    return value


@app.command()
def export(
    output_root: Path = typer.Argument(..., help="The OUTPUT_ROOT given to `roap run`"),
    out: Path = typer.Option(..., "--out", "-o", callback=_xlsx_path, help="Excel file to write (.xlsx)"),
    export_format: ExportFormat = typer.Option(
        ExportFormat.sdg1431, "--format", help="Output format: the SDG 14.3.1 Data Portal data sheet"
    ),
    overwrite: bool = typer.Option(
        False, "--overwrite", help="Replace OUT and the --metadata-values file if they exist"
    ),
    metadata_values: Optional[Path] = typer.Option(
        None,
        "--metadata-values",
        callback=_csv_path,
        help="Also write the metadata-sheet values the run settles to this CSV file (.csv)",
    ),
) -> None:
    """Write the SDG 14.3.1 Data Portal data sheet from a finished run.

    Reads the Stage 4 QC-flag export under OUTPUT_ROOT and runs no Stage.
    REVIEW and FAIL rows are included; see docs/sdg1431-export.md.
    """
    import pandas as pd

    from .pipeline import _STAGES
    from .sdg1431_export import build_sdg1431_metadata, build_sdg1431_sheet, write_sdg1431_xlsx

    def fail(message: str) -> None:
        typer.echo(f"Error: {message}", err=True)
        raise typer.Exit(code=1)

    if metadata_values is not None and metadata_values.resolve() == out.resolve():
        fail(f"--out and --metadata-values name the same file: {out}")
    csv = output_root / _STAGES["08"][1] / "data" / "analysis_ready_export.csv"
    if metadata_values is not None and metadata_values.resolve() == csv.resolve():
        fail(f"--metadata-values names the QC-flag export this command reads: {metadata_values}")
    if not csv.is_file():
        fail(f"QC-flag export not found: {csv}. `roap run` writes it; give the OUTPUT_ROOT of a finished run.")
    for path in (out, metadata_values):
        if path is not None and path.exists() and not overwrite:
            fail(f"{path} already exists; pass --overwrite to replace it")

    # All text, so a cruise ID like 007 or NA reaches the sheet unchanged.
    try:
        frame = pd.read_csv(csv, dtype=str, keep_default_na=False)
    except pd.errors.EmptyDataError:
        frame = pd.DataFrame()
    if frame.empty:
        fail(f"{csv} has no rows to export")
    if "analysis_audit_status" not in frame.columns:
        fail("QC-flag export is missing required column(s): analysis_audit_status")
    try:
        sheet = build_sdg1431_sheet(frame)
    except ValueError as exc:
        fail(str(exc))
    try:
        write_sdg1431_xlsx(sheet, out, overwrite=overwrite)
    except OSError as exc:
        fail(f"could not write {out}: {exc.strerror or exc}")
    if metadata_values is not None:
        metadata = build_sdg1431_metadata(sheet)
        try:
            metadata.to_csv(metadata_values, index=False, encoding="utf-8")
        except OSError as exc:
            fail(f"could not write {metadata_values}: {exc.strerror or exc}")

    rows = len(sheet)
    verdicts = frame["analysis_audit_status"].str.strip().value_counts()
    counts = {name: int(verdicts.get(name, 0)) for name in ("PASS", "REVIEW", "FAIL")}
    typer.echo(f"Wrote {rows} rows to {out}")
    typer.echo(f"  Stage 4 verdicts : {counts['PASS']} PASS, {counts['REVIEW']} REVIEW, {counts['FAIL']} FAIL")
    for name in ("ALKALI", "PH_TOT"):
        written = int(sheet[name].notna().sum())
        note = "" if written == rows else " (the rest are blank: not measured or missing)"
        typer.echo(f"  {name + ' values':<17}: {written} of {rows} rows{note}")
    if metadata_values is not None:
        typer.echo(f"  {'Metadata values':<17}: {len(metadata)} written to {metadata_values}")
    flagged = counts["REVIEW"] + counts["FAIL"]
    if flagged:
        typer.echo(
            f"{flagged} REVIEW or FAIL rows are included; the sheet has no verdict column, "
            "so read docs/sdg1431-export.md before you upload it."
        )


@app.command()
def verify_bundle(
    run_dir: Path = typer.Argument(..., help="Path to run directory (outputs/<run> or runs/<timestamp>)"),
    json_output: bool = typer.Option(False, "--json", help="Output machine-readable JSON"),
) -> None:
    """Verify run bundle integrity.

    Reads run_bundle_manifest.json and checks the SHA256 of the input file,
    every config file and every output file it records. Exits 0 when all
    match, 1 when any file is missing, changed or unreadable, or the manifest is
    missing or unreadable.
    """
    from .bundle import check_bundle

    report = check_bundle(run_dir)
    if report["error"]:
        typer.echo(f"Error: {report['error']}", err=True)
        if json_output:
            typer.echo(json.dumps(report, indent=2))
        raise typer.Exit(code=1)

    if json_output:
        typer.echo(json.dumps(report, indent=2))
    else:
        manifest = json.loads(Path(report["manifest"]).read_text(encoding="utf-8"))
        # Stage notebooks write the package version under
        # manifest["package_versions"]["roap"]; accept a flat "roap_version" too so
        # a future run-bundle manifest can use either shape.
        _pkg_versions = manifest.get("package_versions") or {}
        _version = _pkg_versions.get("roap") or manifest.get("roap_version") or "unknown"

        typer.echo(f"Verifying bundle: {run_dir}")
        typer.echo(f"  Pipeline version: {_version}")
        typer.echo(f"  Git commit: {manifest.get('git_commit', 'unknown')}")
        typer.echo(f"  Timestamp: {manifest.get('timestamp', 'unknown')}")
        for check in report["checks"]:
            if check["status"] != "ok":
                detail = f" [{check['reason']}]" if check["reason"] else ""
                typer.echo(f"  {check['status'].upper()} ({check['kind']}): {check['path']}{detail}")
        ok = sum(c["status"] == "ok" for c in report["checks"])
        typer.echo(f"  {ok}/{len(report['checks'])} files match")
        typer.echo("Bundle OK" if report["valid"] else "Bundle FAILED verification")

    if not report["valid"]:
        raise typer.Exit(code=1)
