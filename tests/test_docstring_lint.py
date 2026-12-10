"""The docstring lint (#58): ruff's pydocstyle rules pass on src/roap.

This runs the same command as ``pixi run docstring-lint``, so the suite, and
with it CI, fails when new public code has no docstring or a badly formed one.
The numpy convention comes from ``[tool.ruff.lint.pydocstyle]`` in
pyproject.toml.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

# Keep in step with the docstring-lint task in pixi.toml.
DOCSTRING_LINT = ["check", "--select", "D", "src/roap"]


def test_docstring_lint_passes() -> None:
    ruff = shutil.which("ruff")
    assert ruff is not None, "ruff is not on PATH; run the tests with `pixi run test`"
    result = subprocess.run(
        [ruff, *DOCSTRING_LINT], cwd=REPO_ROOT, capture_output=True, text=True
    )
    assert result.returncode == 0, (
        "`pixi run docstring-lint` found docstring problems:\n" + result.stdout + result.stderr
    )


def test_docstring_lint_matches_the_pixi_task() -> None:
    import tomllib

    tasks = tomllib.loads((REPO_ROOT / "pixi.toml").read_text(encoding="utf-8"))["tasks"]
    assert tasks["docstring-lint"]["cmd"] == "ruff " + " ".join(DOCSTRING_LINT)
