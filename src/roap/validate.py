"""Pre-flight validation: predict what ``roap run`` does on a workbook (#19).

:func:`validate_workbook` reads the raw workbook and the config dir the way
:func:`roap.pipeline.run_pipeline` does, runs no Stage and writes nothing.
Every rule is the engine's own code. An issue is an ``error`` when the run
would stop on it and a ``warning`` when the run completes but the value is
wrong or flagged. ``row`` is the Excel row number: the header is row 1.
"""

from __future__ import annotations

import contextlib
import io
import math
import re
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple, Union

import numpy as np
import pandas as pd

from . import qc_ta_ph, row_roles
from .common import read_excel_sheets
from .pipeline import _ALIASES_STEM, _crm_values_path, _qc_sheet, _stage_config_path
from .policy import _RANGE_MAP, _range_flags
from .schema import QC_RAW_SYNONYMS, build_numeric_candidates_for_canonical, coalesce_aliases_for_canonical
from .stage_config import StageConfig, load_stage_config

__all__ = ["format_report", "validate_workbook"]

# Stage 2 groups replicates by these keys, which it derives from a raw
# canonical column (stage2.add_time_and_depth_keys); other keys are canonicals.
_DERIVED_KEYS = {"depth_bin_m": "depth_m", "sample_day": "sample_date"}


def _attempt(call: Callable[[], Any]) -> Tuple[Any, Optional[str]]:
    """``(result, None)``, or ``(None, message)`` for a call that stops.

    ``common.die`` prints its message to stderr and raises ``SystemExit(2)``,
    so stderr is captured; nothing reaches the real stdout or stderr.
    """
    err = io.StringIO()
    try:
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
            return call(), None
    except SystemExit as exc:
        text = exc.code if isinstance(exc.code, str) else err.getvalue()
    except Exception as exc:  # e.g. a file that is not a workbook
        text = str(exc) or type(exc).__name__
    text = text.strip()
    return None, text[len("ERROR: "):] if text.startswith("ERROR: ") else text


def _issue(severity: str, check: str, message: str, sheet=None, row=None, column=None) -> Dict[str, Any]:
    return {"sheet": sheet, "row": row, "column": column, "severity": severity, "check": check, "message": message}


def validate_workbook(
    input_xlsx: Union[str, Path], config_dir: Optional[Union[str, Path]] = None, *, sheet: Union[int, str] = 0
) -> Dict[str, Any]:
    """Check a workbook against Stage QC and the later Stages' needs; return a report.

    The report is JSON-serialisable: ``valid`` (no error), ``file``,
    ``config_dir``, ``sheets`` checked, ``n_errors``, ``n_warnings`` and
    ``issues``. A problem with the file or the configs is an issue, not an
    exception. The QC config's ``SHEET`` wins over ``sheet``, as in the run.
    """
    issues: List[Dict[str, Any]] = []
    cfg_dir = Path(config_dir).expanduser().resolve() if config_dir is not None else None
    if cfg_dir is not None and not cfg_dir.is_dir():
        issues.append(_issue("error", "config_invalid", f"Config directory not found: {cfg_dir}"))
        sheets: List[str] = []
    else:
        sheets = _check_workbook(Path(input_xlsx).expanduser().resolve(), cfg_dir, sheet, issues)

    # A CRM TA error is not repeated as a non-numeric warning on the same cell.
    crm_ta = {(i["sheet"], i["row"], i["column"]) for i in issues if i["check"] == "crm_ta_missing"}
    issues = [i for i in issues if i["check"] != "non_numeric" or (i["sheet"], i["row"], i["column"]) not in crm_ta]
    unique = {tuple(i.values()): i for i in issues}.values()
    order = {name: pos for pos, name in enumerate(sheets)}
    issues = sorted(
        unique,
        key=lambda i: (order.get(i["sheet"], -1), i["row"] or 0, i["column"] or "", i["check"], i["message"]),
    )
    n_errors = sum(i["severity"] == "error" for i in issues)
    return {
        "valid": n_errors == 0,
        "file": str(input_xlsx),
        "config_dir": None if config_dir is None else str(config_dir),
        "sheets": sheets,
        "n_errors": n_errors,
        "n_warnings": len(issues) - n_errors,
        "issues": issues,
    }


def _check_workbook(xlsx: Path, cfg_dir: Optional[Path], sheet: Union[int, str], issues: List) -> List[str]:
    def config(stage: str, stem: str) -> Optional[StageConfig]:
        def path(name: str) -> Optional[str]:
            return _stage_config_path(cfg_dir, name, lambda _msg: None)

        cfg, err = _attempt(lambda: load_stage_config(stage, path(stem), path(_ALIASES_STEM)))
        if err:
            issues.append(_issue("error", "config_invalid", err))
        return cfg

    qc = config("qc", "02_ta_ph_qc")
    if qc is None:
        return []
    params = dict(qc.config.get("parameters") or {})
    p, err = _attempt(lambda: qc_ta_ph.qc_run_parameters(params))
    if err:
        issues.append(_issue("error", "config_invalid", err))
        return []

    if p["CRM_CORRECT_TA"]:
        crm_path = _crm_values_path(params, cfg_dir, xlsx)
        _, err = _attempt(lambda: crm_path is not None and qc.load_crm_values(crm_path))
        if err:
            issues.append(_issue("error", "config_invalid", err))
        else:
            _, err = _attempt(
                lambda: qc_ta_ph.certified_crm_ta(p["CRM_BATCH"], p["CRM_TA_OVERRIDE"], qc.crm_certified_values)
            )
            if err:
                issues.append(_issue("error", "unknown_crm_batch", err))
    stage1a, stage2 = config("stage1a", "04_stage1a"), config("stage2", "06_stage2")

    frames, err = _attempt(lambda: read_excel_sheets(xlsx, _qc_sheet(qc, sheet)))
    if err:
        issues.append(_issue("error", "workbook_unreadable", err))
        return []
    for name, df in frames.items():
        _, err = _attempt(lambda: _check_sheet(str(name), df, p, qc, stage1a, stage2, issues))
        if err:
            issues.append(_issue("error", "run_stops", err, sheet=str(name)))
    return [str(name) for name in frames]


def _check_sheet(name, df, p, qc: StageConfig, stage1a, stage2, issues: List) -> None:
    def add(severity: str, check: str, message: str, pos=None, column=None) -> None:
        row = None if pos is None else int(pos) + 2  # Excel row: header is row 1
        issues.append(_issue(severity, check, message, name, row, column))

    # Stage QC's columns, resolved as qc_ta_ph.run resolves them.
    cols = {}
    for param in qc_ta_ph.qc_column_params(p):
        col, err = _attempt(lambda: qc_ta_ph.resolve_qc_column(df, param, p[param], qc.schema_aliases))
        if err:
            add("error", "missing_column", err, column=str(p[param]))
        else:
            cols[param] = col

    tag_col = cols.get("SAMPLE_TAG_COL")
    if tag_col is not None:
        _check_row_roles(df, p, tag_col, cols.get("TA_COL"), qc.schema_aliases, add)
    if stage1a is not None:
        _check_canonicals(df, p, stage1a, stage2, add)


def _check_row_roles(df, p, tag_col: str, ta_col: Optional[str], aliases, add) -> None:
    prefixes = p["ROW_ROLE_PREFIXES"]
    for m in row_roles.declared_role_mismatches(df, prefixes, tag_col, qc_ta_ph.sample_type_columns(aliases)):
        role = "a CRM" if m.declared is row_roles.RowRole.CRM else "a Standard"
        add(
            "error",
            "role_mismatch",
            f"{m.column} {m.value!r} declares {role}, but Tag {m.tag!r} gives {m.tag_role}; "
            f"`roap run` stops at Stage QC. Correct the Tag prefix or the {m.column} value.",
            m.pos,
            m.column,
        )

    crm = (row_roles.assign_row_roles(df, prefixes, tag_col) == row_roles.RowRole.CRM.value).to_numpy(bool)
    tags = df[tag_col]
    if ta_col is not None and not p["NO_REQUIRE_TA_FOR_CRM"]:
        for pos in np.flatnonzero(crm & pd.to_numeric(df[ta_col], errors="coerce").isna().to_numpy()):
            value = df[ta_col].iloc[pos]
            what = "no TA" if pd.isna(value) else f"a non-numeric TA {value!r}"
            add(
                "error",
                "crm_ta_missing",
                f"CRM row (Tag {tags.iloc[pos]!r}) has {what}; "
                "`roap run` stops at Stage QC. Fill in the TA, or set NO_REQUIRE_TA_FOR_CRM.",
                pos,
                ta_col,
            )

    # The run takes the batch from CRM_BATCH, never from the Tag (advisory, D2).
    if p["CRM_CORRECT_TA"] and p["CRM_TA_OVERRIDE"] is None:
        batch = str(p["CRM_BATCH"]).strip()
        for pos in np.flatnonzero(crm):
            tag = str(tags.iloc[pos]).strip()
            found = re.match(r"\d+", tag[len(prefixes["CRM"]):])
            if found and found.group() != batch:
                add(
                    "warning",
                    "crm_batch_mismatch",
                    f"Tag {tag!r} names CRM batch {found.group()}, but CRM_BATCH is {batch}; "
                    f"the run corrects TA with batch {batch}'s certified value.",
                    pos,
                    tag_col,
                )


def _check_canonicals(df, p, stage1a: StageConfig, stage2: Optional[StageConfig], add) -> None:
    """Required and numeric canonical columns, coalesced from their aliases as Stage 1A does."""
    candidates = stage1a.config["canonical_candidates"]
    groups = stage1a.config.get("conflict_check_alias_groups", {})

    def coalesce(canonical: str) -> Tuple[pd.Series, pd.Series]:
        return coalesce_aliases_for_canonical(df, canonical, list(candidates[canonical]), groups)

    keys = [_DERIVED_KEYS.get(k, k) for k in stage2.config["replicate_group_keys"]] if stage2 else []
    required = stage1a.config.get("required_columns", {})
    required = [c for group in (required.values() if isinstance(required, dict) else [required]) for c in group]
    qc_columns = {QC_RAW_SYNONYMS[param][0] for param in qc_ta_ph.qc_column_params(p)}
    for canonical in dict.fromkeys(keys + required):
        if canonical in qc_columns or canonical not in candidates or coalesce(canonical)[1].notna().any():
            continue
        names = ", ".join(dict.fromkeys([canonical, *candidates[canonical]]))
        if canonical in keys:
            add(
                "error",
                "missing_column",
                f"No row has a value for {canonical} (read from: {names}); "
                "`roap run` stops at Stage 2, which groups replicates by it.",
                column=canonical,
            )
        else:
            add(
                "warning",
                "missing_column",
                f"No row has a value for {canonical} (read from: {names}); "
                "the run completes, but every row is flagged as missing it.",
                column=canonical,
            )

    policy = stage1a.range_policy
    for canonical in build_numeric_candidates_for_canonical():
        if canonical not in candidates:
            continue
        values, source = coalesce(canonical)
        low, high = (getattr(policy, a) for a in _RANGE_MAP[canonical][:2]) if canonical in _RANGE_MAP else (
            -math.inf,
            math.inf,
        )
        _, non_numeric, out_of_range = _range_flags(values, low, high)
        for pos in np.flatnonzero(non_numeric.to_numpy(bool)):
            add(
                "warning",
                "non_numeric",
                f"{values.iloc[pos]!r} is not a number; the run reads it as missing.",
                pos,
                str(source.iloc[pos]),
            )
        for pos in np.flatnonzero(out_of_range.to_numpy(bool)):
            add(
                "warning",
                "out_of_range",
                f"{values.iloc[pos]} is outside the plausible range {low} to {high} for {canonical}; "
                "the run flags it.",
                pos,
                str(source.iloc[pos]),
            )


def format_report(report: Dict[str, Any]) -> List[str]:
    """The report as lines: a summary, then one line per issue (for the CLI and the GUI)."""

    def count(n: int, word: str) -> str:
        return f"{n} {word}{'' if n == 1 else 's'}"

    lines = [
        f"{'VALID' if report['valid'] else 'INVALID'}: {report['file']} has "
        f"{count(report['n_errors'], 'error')} and {count(report['n_warnings'], 'warning')}."
    ]
    for issue in report["issues"]:
        where = ", ".join(f"{key} {issue[key]}" for key in ("sheet", "row", "column") if issue[key] is not None)
        head = " ".join(part for part in (issue["severity"].upper(), where, f"[{issue['check']}]") if part)
        lines.append(f"{head}: {issue['message']}")
    return lines
