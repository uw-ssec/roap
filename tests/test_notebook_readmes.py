"""The per-notebook README files are short pointers (#60).

Their content was merged into the notebooks and the documentation pages, so
each ``notebooks/0*_README.md`` only says what its notebook is and links to it
and to the pages that hold its documentation. These checks read files only.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
NOTEBOOKS = REPO_ROOT / "notebooks"

STEMS = [
    "01_excel_viewer",
    "02_ta_ph_qc",
    "03_qc_output_review",
    "04_stage1a",
    "05_stage1b",
    "06_stage2",
    "07_stage3",
    "08_stage4",
]
MAX_LINES = 25

# Folders whose files keep their history and are not maintained against the
# notebook READMEs.
UNMAINTAINED = ("docs/legacy/", "docs/superpowers/", "knowledge/", "references/")
TEXT_SUFFIXES = {".md", ".ipynb", ".py", ".yaml", ".yml", ".toml", ".txt", ".sh", ".cff", ".json", ".cfg"}

LINK = re.compile(r"\]\(([^)\s]+)\)")
README_REF = re.compile(r"(0\d_[A-Za-z0-9_]+?[._]README\.md)")


def _tracked_files() -> list[str]:
    out = subprocess.run(
        ["git", "ls-files"], capture_output=True, text=True, cwd=REPO_ROOT, timeout=120
    )
    assert out.returncode == 0, out.stderr
    return [line for line in out.stdout.splitlines() if line]


def _readme(stem: str) -> Path:
    return NOTEBOOKS / f"{stem}_README.md"


@pytest.mark.parametrize("stem", STEMS)
def test_readme_is_a_short_pointer_to_its_notebook(stem: str) -> None:
    path = _readme(stem)
    assert path.is_file(), f"{path.name} is missing"
    text = path.read_text(encoding="utf-8")
    assert len(text.splitlines()) <= MAX_LINES, f"{path.name} has more than {MAX_LINES} lines"
    targets = LINK.findall(text)
    assert f"{stem}.ipynb" in targets, f"{path.name} does not link to {stem}.ipynb"


@pytest.mark.parametrize("stem", STEMS)
def test_readme_relative_links_resolve(stem: str) -> None:
    path = _readme(stem)
    for target in LINK.findall(path.read_text(encoding="utf-8")):
        if re.match(r"^[a-z][a-z0-9+.-]*:", target) or target.startswith("#"):
            continue
        resolved = (path.parent / target.split("#", 1)[0]).resolve()
        assert resolved.exists(), f"{path.name}: link {target} does not resolve"


def test_no_github_io_link_in_the_notebooks_folder() -> None:
    files = [f for f in _tracked_files() if f.startswith("notebooks/")]
    files += [f"notebooks/{stem}_README.md" for stem in STEMS]
    offenders = sorted(
        {f for f in files if "github.io" in (REPO_ROOT / f).read_text(encoding="utf-8", errors="ignore")}
    )
    assert not offenders, f"github.io links in: {offenders}"


def _maintained_text_files() -> list[str]:
    return [
        f
        for f in _tracked_files()
        if Path(f).suffix in TEXT_SUFFIXES
        and not f.startswith(UNMAINTAINED)
        and not re.fullmatch(r"notebooks/0\d_\w+_README\.md", f)
        and (REPO_ROOT / f).is_file()
    ]


def test_references_to_notebook_readmes_point_at_existing_files() -> None:
    broken = []
    for f in _maintained_text_files():
        text = (REPO_ROOT / f).read_text(encoding="utf-8", errors="ignore")
        for name in README_REF.findall(text):
            if not (NOTEBOOKS / name).is_file():
                broken.append(f"{f}: {name}")
    assert not broken, f"references to missing README files: {broken}"


def test_nothing_refers_to_a_readme_section_number() -> None:
    offenders = []
    for f in _maintained_text_files():
        for number, line in enumerate(
            (REPO_ROOT / f).read_text(encoding="utf-8", errors="ignore").splitlines(), start=1
        ):
            if "§" in line and (README_REF.search(line) or f.startswith("notebooks/")):
                offenders.append(f"{f}:{number}")
    assert not offenders, f"README section references remain: {offenders}"
