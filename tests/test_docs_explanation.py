"""The explanation pages of the documentation site (#60).

Reads files only, so it runs offline in the default environment. It checks
that the pages are in the table of contents, that each links to the
glossary, and a few facts the pages state that could drift from the code.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

from roap.carbonate_calc import CARBONATE_CALC_DEFAULTS

REPO_ROOT = Path(__file__).resolve().parent.parent
EXPLANATION = "docs/explanation"
INDEX = f"{EXPLANATION}/explanation.md"
PAGES = [
    f"{EXPLANATION}/pipeline-architecture.md",
    f"{EXPLANATION}/row-roles.md",
    f"{EXPLANATION}/data-standard-and-qc-flags.md",
    f"{EXPLANATION}/carbonate-chemistry.md",
    f"{EXPLANATION}/adr-index.md",
]
ALL_PAGES = [INDEX, *PAGES]
CARBONATE_PAGE = f"{EXPLANATION}/carbonate-chemistry.md"
ADR_PAGE = f"{EXPLANATION}/adr-index.md"
ADR_SOURCE = "knowledge/decisions/adrs.md"
PYCO2SYS_OPTIONS = ("opt_k_carbonic", "opt_k_bisulfate", "opt_total_borate", "opt_k_fluoride", "opt_pH_scale")

GLOSSARY_LINK = re.compile(r"\]\((?:\.\./)+GLOSSARY\.md(?:#(?P<anchor>[^)]+))?\)")
REPO_URL = "https://github.com/uw-ssec/roap/blob/main/"
# Paths a page names in backticks that should exist in the repository.
REPO_PREFIXES = ("src/", "tests/", "tools/", "configs/", "docs/", "notebooks/", "examples/", "knowledge/")


def _text(path: str) -> str:
    return (REPO_ROOT / path).read_text(encoding="utf-8")


def _explanation_files() -> list[str]:
    toc = yaml.safe_load(_text("myst.yml"))["project"]["toc"]
    section = next(entry for entry in toc if entry.get("title") == "Explanation")
    return [child["file"] for child in section["children"]]


def _heading_anchors(markdown: str) -> set[str]:
    """The anchors MyST gives the headings of a page: lower case, spaces to dashes."""
    anchors = set()
    for line in markdown.splitlines():
        match = re.match(r"#{1,6}\s+(.*)", line)
        if match:
            slug = re.sub(r"[^\w\s-]", "", match.group(1).strip().lower())
            anchors.add(re.sub(r"\s+", "-", slug))
    return anchors


def test_explanation_section_lists_index_pages_then_glossary() -> None:
    assert _explanation_files() == [INDEX, *PAGES, "GLOSSARY.md"]


@pytest.mark.parametrize("page", ALL_PAGES)
def test_page_exists(page: str) -> None:
    assert (REPO_ROOT / page).is_file()


@pytest.mark.parametrize("page", ALL_PAGES)
def test_page_links_to_the_glossary_and_its_anchors_exist(page: str) -> None:
    links = list(GLOSSARY_LINK.finditer(_text(page)))
    assert links, f"{page} has no link to GLOSSARY.md"
    anchors = _heading_anchors(_text("GLOSSARY.md"))
    unknown = {m["anchor"] for m in links if m["anchor"] and m["anchor"] not in anchors}
    assert unknown == set(), f"{page} links to glossary anchors that are not headings: {unknown}"


def test_index_page_links_each_explanation_page() -> None:
    text = _text(INDEX)
    missing = [p for p in PAGES if f"]({Path(p).name})" not in text]
    assert missing == []


def test_carbonate_page_states_the_pyco2sys_options_the_code_passes() -> None:
    # The options table on the page: | `opt_k_carbonic` | 10 | ...
    stated = {
        name: int(value)
        for name, value in re.findall(r"^\|\s*`(opt_\w+)`\s*\|\s*(\d+)\s*\|", _text(CARBONATE_PAGE), re.M)
    }
    assert stated == {name: CARBONATE_CALC_DEFAULTS[name] for name in PYCO2SYS_OPTIONS}


def test_adr_index_lists_every_adr_of_the_knowledge_bundle() -> None:
    numbers = re.findall(r"^\|\s*(\d{4})\s*\|", _text(ADR_SOURCE), re.M)
    assert numbers, f"no ADR numbers found in {ADR_SOURCE}"
    page = _text(ADR_PAGE)
    missing = [n for n in numbers if f"ADR-{n}" not in page]
    assert missing == []


@pytest.mark.parametrize("page", ALL_PAGES)
def test_repository_paths_named_on_the_page_exist(page: str) -> None:
    text = _text(page)
    named = [p for p in re.findall(r"`([^`\s]+)`", text) if p.startswith(REPO_PREFIXES)]
    linked = re.findall(re.escape(REPO_URL) + r"([^)#\s]+)", text)
    missing = sorted({p.rstrip("/") for p in named + linked if not (REPO_ROOT / p).exists()})
    assert missing == []


@pytest.mark.parametrize("page", ALL_PAGES)
def test_page_has_no_local_absolute_path(page: str) -> None:
    assert not re.search(r"/Users/|/home/|[A-Z]:\\", _text(page))
