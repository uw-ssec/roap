"""The Jupyter Book 2 documentation site scaffold (#61).

Checks the site configuration without building the book, so it runs offline
in the default environment.
"""

import subprocess
import tomllib
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent

SECTIONS = ["Getting started", "Tutorials", "How-to guides", "Explanation", "API reference"]

EXCLUDED_DIRS = ("knowledge/", "references/", "docs/legacy/", "docs/superpowers/")


@pytest.fixture(scope="module")
def myst() -> dict:
    return yaml.safe_load((REPO_ROOT / "myst.yml").read_text(encoding="utf-8"))


def _toc_files(entries: list) -> list[str]:
    files = []
    for entry in entries:
        if "file" in entry:
            files.append(entry["file"])
        files.extend(_toc_files(entry.get("children", [])))
    return files


def test_myst_yml_project_metadata(myst: dict) -> None:
    assert myst["version"] == 1
    project = myst["project"]
    assert project["title"] == "ROAP — Reproducible Ocean Acidification Pipeline"
    assert project["github"] == "uw-ssec/roap"
    assert project["license"] == "BSD-3-Clause"


def test_toc_has_the_five_sections_in_order(myst: dict) -> None:
    toc = myst["project"]["toc"]
    titles = [entry["title"] for entry in toc if "title" in entry]
    assert titles == SECTIONS


def test_toc_files_exist_and_include_glossary(myst: dict) -> None:
    files = _toc_files(myst["project"]["toc"])
    missing = [f for f in files if not (REPO_ROOT / f).is_file()]
    assert missing == []
    assert "GLOSSARY.md" in files


def test_glossary_is_under_explanation(myst: dict) -> None:
    explanation = next(e for e in myst["project"]["toc"] if e.get("title") == "Explanation")
    assert "GLOSSARY.md" in _toc_files([explanation])


def test_toc_excludes_knowledge_references_and_legacy_docs(myst: dict) -> None:
    files = _toc_files(myst["project"]["toc"])
    offenders = [f for f in files if f.startswith(EXCLUDED_DIRS)]
    assert offenders == []


def test_toc_file_stems_are_unique_and_not_api(myst: dict) -> None:
    # A page's URL comes from its file stem: repeated stems get -1, -2 ...
    # suffixes, and _build/html/api is kept for the API reference sub-site.
    stems = [Path(f).stem.lower() for f in _toc_files(myst["project"]["toc"])]
    assert len(stems) == len(set(stems)), stems
    assert "api" not in stems


def test_authors_match_pyproject(myst: dict) -> None:
    pyproject = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    expected = [a["name"] for a in pyproject["project"]["authors"]]
    assert [a["name"] for a in myst["project"]["authors"]] == expected


def test_pixi_docs_environment_and_tasks() -> None:
    pixi = tomllib.loads((REPO_ROOT / "pixi.toml").read_text(encoding="utf-8"))
    docs_env = pixi["environments"]["docs"]
    assert docs_env["features"] == ["docs"]
    assert docs_env["solve-group"] == "default"
    assert "jupyter-book" in pixi["feature"]["docs"]["dependencies"]
    tasks = pixi["feature"]["docs"]["tasks"]
    assert "jupyter book build --html" in tasks["docs-build"]["cmd"]
    assert "jupyter book start" in tasks["docs-serve"]["cmd"]


def test_build_output_is_gitignored() -> None:
    result = subprocess.run(
        ["git", "check-ignore", "-q", "_build/"],
        cwd=REPO_ROOT,
        timeout=60,
    )
    assert result.returncode == 0, "_build/ is not gitignored"
