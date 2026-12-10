"""The documented interface (#57) has numpydoc docstrings (#58).

ruff's pydocstyle rules check that a docstring exists and how it is laid
out, not what it says. This test checks the content of the interface the API
reference renders: every parameter of a function is documented under
``Parameters`` as ``name : type`` and nothing else is, a function that
returns something has a ``Returns`` section, and the main entry points have
``Examples``. A small parser stands in for the numpydoc package.
"""

from __future__ import annotations

import dataclasses
import importlib
import inspect
import re
from pathlib import Path

import pytest

SECTION_UNDERLINE = re.compile(r"^-{3,}$")
ENTRY = re.compile(r"^(?P<names>\*{0,2}\w+(?:\s*,\s*\*{0,2}\w+)*)\s*:\s*(?P<type>\S.*)$")

# Functions of the documented interface (#57), as "module:qualified name".
FUNCTIONS = [
    "roap.pipeline:run_pipeline",
    "roap.qc_ta_ph:run",
    "roap.stage1a:run",
    "roap.stage1b:run",
    "roap.stage2:run",
    "roap.stage3:run",
    "roap.stage4:run",
    "roap.stage_result:json_text",
    "roap.stage_result:package_versions",
    "roap.stage_result:render_stage_result",
    "roap.stage_result:write_stage_result",
    "roap.stage_result:write_stage_result_to_memory",
    "roap.row_roles:parse_prefixes",
    "roap.row_roles:assign_row_roles",
    "roap.row_roles:declared_role_mismatches",
    "roap.row_roles:check_declared_row_roles",
    "roap.row_roles:summarize_row_roles",
    "roap.row_roles:is_sample",
    "roap.row_roles:is_crm",
    "roap.row_roles:is_standard",
    "roap.row_roles:legacy_classification",
    "roap.stage_config:stage_defaults",
    "roap.stage_config:load_schema_aliases",
    "roap.stage_config:load_stage_config",
    "roap.stage_config:StageConfig.aliases_provenance",
    "roap.stage_config:StageConfig.load_crm_values",
    "roap.cli:run",
    "roap.cli:validate",
    "roap.cli:export",
    "roap.cli:verify_bundle",
]

# Typer prints a command function's docstring as its `--help` text, and the
# options are already described there by their typer.Option(help=...) texts.
# A Parameters section would repeat them in `roap <command> --help`.
CLI_COMMANDS = {"roap.cli:run", "roap.cli:validate", "roap.cli:export", "roap.cli:verify_bundle"}

# The entry points whose docstrings must show how to call them.
WITH_EXAMPLES = {
    "roap.pipeline:run_pipeline",
    "roap.qc_ta_ph:run",
    "roap.stage1a:run",
    "roap.stage1b:run",
    "roap.stage2:run",
    "roap.stage3:run",
    "roap.stage4:run",
}

CLASSES = [
    "roap.stage_result:StageResult",
    "roap.stage_config:StageConfig",
    "roap.row_roles:RowRole",
    "roap.row_roles:DeclaredRoleMismatch",
    "roap.row_roles:DeclaredRoleMismatchError",
    "roap.cli:ExportFormat",
]

# Module-level names, documented by a ``#:`` comment above the assignment,
# which Sphinx autodoc reads.
CONSTANTS = [
    "roap.pipeline:STAGE_ORDER",
    "roap.stage_result:MANIFEST_PATH",
    "roap.row_roles:ROW_ROLE_COL",
    "roap.row_roles:DEFAULT_PREFIXES",
    "roap.row_roles:MAX_LISTED_MISMATCHES",
    "roap.stage_config:QC_PARAMETERS",
    "roap.stage_config:STAGES",
]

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

# Modules whose whole __all__ is the documented interface.
WHOLE_ALL = ["roap.stage_result", "roap.row_roles", "roap.stage_config"]


def _resolve(target: str):
    module_name, _, qualname = target.partition(":")
    obj = importlib.import_module(module_name)
    for part in qualname.split("."):
        obj = getattr(obj, part)
    return obj


def parse_sections(doc: str) -> dict[str, list[str]]:
    """Split a numpydoc docstring into ``{section name: body lines}``.

    A section starts at a line followed by a dashed underline. The text
    before the first section is stored under ``""``.
    """
    lines = inspect.cleandoc(doc).splitlines()
    sections: dict[str, list[str]] = {"": []}
    current = ""
    i = 0
    while i < len(lines):
        line = lines[i]
        if (
            i + 1 < len(lines)
            and line.strip()
            and SECTION_UNDERLINE.match(lines[i + 1].strip())
        ):
            current = line.strip()
            if current in sections:
                raise AssertionError(f"section {current!r} appears twice")
            sections[current] = []
            i += 2
            continue
        sections[current].append(line)
        i += 1
    return sections


def parse_entries(body: list[str]) -> list[tuple[str, str | None]]:
    """``(name, type)`` for each unindented entry of a Parameters-like section."""
    entries: list[tuple[str, str | None]] = []
    for line in body:
        if not line.strip() or line[:1].isspace():
            continue
        match = ENTRY.match(line.strip())
        if match is None:
            entries.append((line.strip(), None))
            continue
        for name in match["names"].split(","):
            entries.append((name.strip().lstrip("*"), match["type"].strip()))
    return entries


def test_parser_reads_a_numpydoc_docstring() -> None:
    doc = """Do a thing.

    More words.

    Parameters
    ----------
    a, b : int
        The numbers.
    c : str, optional
        A label.

    Returns
    -------
    int
        The sum.
    """
    sections = parse_sections(doc)
    assert list(sections) == ["", "Parameters", "Returns"]
    assert parse_entries(sections["Parameters"]) == [("a", "int"), ("b", "int"), ("c", "str, optional")]


@pytest.mark.parametrize("module_name", MODULES)
def test_module_has_a_docstring(module_name: str) -> None:
    doc = importlib.import_module(module_name).__doc__
    assert doc and doc.strip(), f"{module_name} has no module docstring"


@pytest.mark.parametrize("module_name", WHOLE_ALL)
def test_every_public_name_is_checked(module_name: str) -> None:
    listed = {
        target.partition(":")[2].split(".")[0]
        for target in FUNCTIONS + CLASSES + CONSTANTS
        if target.startswith(module_name + ":")
    }
    missing = sorted(set(importlib.import_module(module_name).__all__) - listed)
    assert not missing, f"{module_name}.__all__ names not in this test's lists: {missing}"


@pytest.mark.parametrize("target", FUNCTIONS)
def test_function_docstring_is_numpydoc(target: str) -> None:
    func = _resolve(target)
    doc = inspect.getdoc(func)
    assert doc, f"{target} has no docstring"
    sections = parse_sections(doc)
    summary = [line for line in sections[""] if line.strip()]
    assert summary, f"{target} has no summary line"

    signature = inspect.signature(func)
    params = [name for name in signature.parameters if name not in ("self", "cls")]
    if target not in CLI_COMMANDS and params:
        assert "Parameters" in sections, f"{target} has no Parameters section"
        entries = parse_entries(sections["Parameters"])
        untyped = [name for name, type_ in entries if type_ is None]
        assert not untyped, f"{target}: Parameters entries without ' : type': {untyped}"
        assert [name for name, _ in entries] == params, (
            f"{target}: Parameters section names {[n for n, _ in entries]}, signature has {params}"
        )
    if target in CLI_COMMANDS:
        assert "Parameters" not in sections, f"{target}: Typer would print a Parameters section in --help"

    returns = signature.return_annotation
    if returns not in (None, "None"):
        assert "Returns" in sections, f"{target} returns {returns} but has no Returns section"
        assert any(line.strip() for line in sections["Returns"]), f"{target}: empty Returns section"

    if target in WITH_EXAMPLES:
        assert "Examples" in sections, f"{target} has no Examples section"
        assert any(line.lstrip().startswith(">>>") for line in sections["Examples"]), (
            f"{target}: Examples section has no >>> example"
        )


@pytest.mark.parametrize("target", CLASSES)
def test_class_docstring_is_numpydoc(target: str) -> None:
    cls = _resolve(target)
    doc = cls.__dict__.get("__doc__")
    assert doc and doc.strip(), f"{target} has no docstring of its own"
    sections = parse_sections(doc)

    if dataclasses.is_dataclass(cls):
        fields = [f.name for f in dataclasses.fields(cls)]
    elif hasattr(cls, "_fields"):
        fields = list(cls._fields)
    else:
        return
    assert "Attributes" in sections, f"{target} has no Attributes section"
    entries = parse_entries(sections["Attributes"])
    untyped = [name for name, type_ in entries if type_ is None]
    assert not untyped, f"{target}: Attributes entries without ' : type': {untyped}"
    assert [name for name, _ in entries] == fields, (
        f"{target}: Attributes section names {[n for n, _ in entries]}, fields are {fields}"
    )


@pytest.mark.parametrize("target", CONSTANTS)
def test_constant_has_a_doc_comment(target: str) -> None:
    module_name, _, name = target.partition(":")
    path = Path(importlib.import_module(module_name).__file__)
    lines = path.read_text(encoding="utf-8").splitlines()
    starts = [i for i, line in enumerate(lines) if re.match(rf"^{name}\s*(:[^=]*)?=", line)]
    assert len(starts) == 1, f"{target}: expected one assignment, found {len(starts)}"
    above = lines[starts[0] - 1] if starts[0] else ""
    assert above.startswith("#: "), f"{target} has no '#:' doc comment on the line above it"
