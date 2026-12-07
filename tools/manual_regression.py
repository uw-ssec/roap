#!/usr/bin/env python3
"""Manual regression check before a release (ADR-0008, docs/manual-regression.md).

Runs the whole pipeline on one workbook, counts Stage 4's verdicts in
``analysis_audit_status`` and compares PASS, REVIEW and FAIL with the
expected counts (default 22 / 16 / 0, the April 2026 dataset). Prints the
counts, the reason codes on the REVIEW and FAIL rows, and a JSON summary with
no sample identifiers or measured values, which it also writes to
``<output root>/manual_regression_summary.json``.

Exit codes: 0 counts match, 1 counts differ, 2 the run could not finish.

    pixi run manual-regression path/to/workbook.xlsx
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from roap import __version__
from roap.bundle import _current_git_commit
from roap.pipeline import run_pipeline

REPO_ROOT = Path(__file__).resolve().parent.parent
CHECKED = ("PASS", "REVIEW", "FAIL")
REASON_COL = "analysis_audit_reason_codes"


def tally_reasons(df: pd.DataFrame) -> dict[str, int]:
    """Count each reason code on the REVIEW and FAIL rows."""
    rows = df["analysis_audit_status"].isin(["REVIEW", "FAIL"])
    # An all-empty column is read as float, so make the cells text first.
    codes = df.loc[rows, REASON_COL].dropna().astype(str).str.split(";").explode()
    return {code: int(n) for code, n in sorted(codes.value_counts().items())}


def summary_config_dir(config_dir: Path) -> str:
    """The config folder relative to the repository, else absolute; forward slashes."""
    try:
        return config_dir.relative_to(REPO_ROOT).as_posix()
    except ValueError:
        return config_dir.as_posix()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("workbook", type=Path, help="Workbook to run (keep it outside the repository)")
    ap.add_argument(
        "--config-dir",
        type=Path,
        default=REPO_ROOT / "configs",
        help="Default: the repository's configs/",
    )
    ap.add_argument(
        "--output-root",
        type=Path,
        help="Default: a new manual_regression_<UTC time> folder next to the workbook",
    )
    ap.add_argument(
        "--expect",
        nargs=3,
        type=int,
        default=[22, 16, 0],
        metavar=("PASS", "REVIEW", "FAIL"),
        help="Expected PASS, REVIEW and FAIL counts (default: 22 16 0)",
    )
    args = ap.parse_args(argv)

    workbook = args.workbook.expanduser().resolve()
    if not workbook.is_file():
        print(f"Workbook not found: {workbook}", file=sys.stderr)
        return 2
    now = datetime.now(timezone.utc)
    out_root = args.output_root or workbook.parent / f"manual_regression_{now:%Y-%m-%dT%H-%M-%SZ}"
    config_dir = args.config_dir.expanduser().resolve()

    try:
        result = run_pipeline(workbook, out_root, config_dir)
    except (SystemExit, ValueError) as exc:
        print(f"Pipeline stopped: {exc}", file=sys.stderr)
        return 2
    if result["final"] is None:
        print("Pipeline stopped: Stage 4 wrote no analysis_ready.csv", file=sys.stderr)
        return 2

    df = pd.read_csv(result["final"])
    status = df["analysis_audit_status"]
    counts = {name: int(n) for name, n in status.value_counts().items()}
    actual = {name: counts.pop(name, 0) for name in CHECKED}
    actual.update(sorted(counts.items()))
    expected = dict(zip(CHECKED, args.expect, strict=True))
    differs = [name for name in CHECKED if actual[name] != expected[name]]

    reasons = tally_reasons(df)

    summary = {
        "run_utc": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "roap_version": __version__,
        "git_commit": _current_git_commit(),
        "workbook": {
            "name": workbook.name,
            "sha256": hashlib.sha256(workbook.read_bytes()).hexdigest(),
        },
        "config_dir": summary_config_dir(config_dir),
        "expected": expected,
        "actual": actual,
        "reason_codes_on_review_and_fail": reasons,
        "result": "MISMATCH" if differs else "MATCH",
    }
    summary_path = Path(result["out_root"]) / "manual_regression_summary.json"
    summary_path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")

    print("\nStage 4 verdicts on Samples")
    print("  status  expected  actual")
    for name in CHECKED:
        mark = "  differs" if name in differs else ""
        print(f"  {name:<8}{expected[name]:>8}{actual[name]:>9}{mark}")
    print("Other rows (information only)")
    for name, n in actual.items():
        if name not in CHECKED:
            print(f"  {name:<8}{n:>8}")
    print(f"Reason codes on REVIEW and FAIL rows ({REASON_COL})")
    for code, n in reasons.items():
        print(f"  {code:<40}{n:>4}")
    if not reasons:
        print("  (none)")
    print(f"\nSummary, also written to {summary_path}:")
    print(json.dumps(summary, indent=2))
    if differs:
        print(f"\nRESULT: MISMATCH ({', '.join(differs)} differ from expected)")
        return 1
    print("\nRESULT: MATCH")
    return 0


if __name__ == "__main__":
    sys.exit(main())
