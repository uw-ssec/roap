"""The ``Examples`` sections of the documented interface run as doctests (#58).

Each interface module's doctests run with the standard library's doctest,
from the repository root so the examples can use repository-relative paths
such as ``examples/example_data.xlsx``. An example that should not run is
marked ``# doctest: +SKIP`` in the docstring itself. No example may leave a
file in the repository tree.
"""

from __future__ import annotations

import doctest
import importlib
import os
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent

MODULES = [
    "roap.pipeline",
    "roap.qc_ta_ph",
    "roap.stage1a",
    "roap.stage1b",
    "roap.stage2",
    "roap.stage3",
    "roap.stage4",
    "roap.stage_result",
    "roap.row_roles",
    "roap.stage_config",
    "roap.cli",
]

# Modules holding run_pipeline or a Stage's run, which must have examples.
MUST_HAVE_EXAMPLES = {
    "roap.pipeline",
    "roap.qc_ta_ph",
    "roap.stage1a",
    "roap.stage1b",
    "roap.stage2",
    "roap.stage3",
    "roap.stage4",
}

# Directories an example run does not write to but that change on their own
# while tests run, or that are too large to list.
_SKIP_DIRS = {".git", ".pixi", "__pycache__", ".pytest_cache", ".hypothesis", ".ruff_cache", ".mypy_cache"}


def _tree() -> set[str]:
    paths: set[str] = set()
    for root, dirs, files in os.walk(REPO_ROOT):
        dirs[:] = [d for d in dirs if d not in _SKIP_DIRS]
        rel = Path(root).relative_to(REPO_ROOT)
        paths.update(str(rel / name) for name in files)
    return paths


@pytest.mark.parametrize("module_name", MODULES)
def test_examples_run(module_name: str, monkeypatch: pytest.MonkeyPatch) -> None:
    import matplotlib.pyplot as plt

    monkeypatch.chdir(REPO_ROOT)
    module = importlib.import_module(module_name)
    before = _tree()
    runner = doctest.DocTestRunner(optionflags=doctest.ELLIPSIS | doctest.NORMALIZE_WHITESPACE)
    failures = []
    attempted = 0
    try:
        for test in doctest.DocTestFinder(exclude_empty=True).find(module, module_name):
            # Doctest's default report goes to stdout; collect it for the assert.
            out: list[str] = []
            result = runner.run(test, out=out.append)
            attempted += result.attempted
            if result.failed:
                failures.append("".join(out))
    finally:
        plt.close("all")
    assert not failures, "\n".join(failures)
    if module_name in MUST_HAVE_EXAMPLES:
        assert attempted, f"{module_name} has no doctest examples"
    assert _tree() == before, f"examples in {module_name} left files: {sorted(_tree() - before)}"
