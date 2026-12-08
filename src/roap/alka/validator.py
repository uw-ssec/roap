"""
alka.validator — the "Validate only" button's logic, without any window.

Checks the chosen workbook with roap.validate, in process, against the same
config dir and sheet a run would use, and returns the lines for the log box.
Writes nothing. GUI-free so it is unit-tested without a display.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Optional

from roap.validate import format_report, validate_workbook

from .config_writer import run_config_dir


def check_inputs(input_xlsx: Optional[Path], sheet: str) -> Optional[str]:
    """One line saying why validation cannot start, or None when it can."""
    if input_xlsx is None or not Path(input_xlsx).exists():
        return "Cannot validate: choose an input workbook that exists."
    # run_pipeline.sh refuses any other --sheet, so the run never reads it.
    if not re.fullmatch(r"[0-9]+", sheet):
        return "Cannot validate: the sheet index must be a zero based integer such as 0, 1, or 2."
    return None


def validation_lines(input_xlsx: Path, sheet: str, project_root: Optional[Path]) -> list[str]:
    """format_report's lines for the workbook, or one line if the validator itself fails."""
    try:
        config_dir = run_config_dir(project_root) if project_root is not None else None
        report = validate_workbook(input_xlsx, config_dir, sheet=int(sheet))
        return format_report(report)
    except Exception as exc:  # noqa: BLE001 - a validator bug, reported in the log
        return [
            f"Validation itself failed ({type(exc).__name__}: {exc}). "
            "This is a bug in the validation tool, not a problem in your workbook."
        ]
