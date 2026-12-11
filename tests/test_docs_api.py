"""The API reference Sphinx sub-site (#57).

Reads the Sphinx sources, ``pixi.toml`` and ``myst.yml`` as files, without
importing Sphinx, so it runs offline in the default environment. The CLI help
capture, which needs only ``typer`` and ``roap``, is run in subprocesses.
"""

import ast
import json
import os
import re
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest
import yaml

from tests.test_interface_docstrings import CLASSES, CONSTANTS, FUNCTIONS

REPO_ROOT = Path(__file__).resolve().parent.parent
SPHINX_DIR = REPO_ROOT / "docs" / "api" / "sphinx"
BOOK_PAGE = REPO_ROOT / "docs" / "api" / "api-reference.md"
CLI_HELP = SPHINX_DIR / "cli_help.py"

# The modules the reference documents. roap.cli is covered by the CLI page,
# which prints the live `--help` of `roap` and of each of its commands.
DOCUMENTED_MODULES = {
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
}
# Modules documented with automodule :members:, which renders their __all__.
WHOLE_ALL = {"roap.pipeline", "roap.stage_result", "roap.row_roles", "roap.stage_config"}
STAGE_MODULES = [
    "roap.qc_ta_ph",
    "roap.stage1a",
    "roap.stage1b",
    "roap.stage2",
    "roap.stage3",
    "roap.stage4",
]

DIRECTIVE = re.compile(
    r"^\s*\.\. (?P<kind>auto\w+|roap-cli-help)::\s*(?P<target>\S*)", re.MULTILINE
)
DOTTED_ROAP_NAME = re.compile(r"\broap(?:\.\w+)+")


def _sources() -> str:
    return "\n".join(path.read_text(encoding="utf-8") for path in sorted(SPHINX_DIR.glob("*.rst")))


def _directives() -> list[tuple[str, str]]:
    return [(m["kind"], m["target"]) for m in DIRECTIVE.finditer(_sources())]


def _conf() -> ast.Module:
    return ast.parse((SPHINX_DIR / "conf.py").read_text(encoding="utf-8"))


def _assigned(name: str):
    for node in _conf().body:
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == name for t in node.targets
        ):
            return ast.literal_eval(node.value)
    raise AssertionError(f"conf.py does not assign {name}")


def _assigned_names() -> set[str]:
    return {
        target.id
        for node in _conf().body
        if isinstance(node, ast.Assign)
        for target in node.targets
        if isinstance(target, ast.Name)
    }


def test_conf_loads_the_four_extensions() -> None:
    assert _assigned("extensions") == [
        "sphinx.ext.autodoc",
        "sphinx.ext.autosummary",
        "sphinx.ext.napoleon",
        "sphinx.ext.viewcode",
    ]


def test_napoleon_reads_numpydoc_only() -> None:
    assert _assigned("napoleon_numpy_docstring") is True
    assert _assigned("napoleon_google_docstring") is False


def test_conf_shows_no_version() -> None:
    # The version comes from git tags, and the docs workflow checks out
    # without them, so a version shown there would be wrong.
    assert not {"version", "release"} & _assigned_names()


def test_every_interface_object_is_documented() -> None:
    directives = _directives()
    whole_modules = {target for kind, target in directives if kind == "automodule"}
    named = {target for kind, target in directives if kind != "automodule"}
    sources = _sources()
    missing = []
    for target in FUNCTIONS + CLASSES + CONSTANTS:
        module_name, _, qualname = target.partition(":")
        if module_name == "roap.cli":
            continue
        top = qualname.split(".")[0]
        if module_name in WHOLE_ALL:
            # automodule with :members: documents the whole __all__.
            if module_name not in whole_modules:
                missing.append(target)
        elif f"{module_name}.{top}" not in named and f"{module_name}.{top}" not in sources:
            missing.append(target)
    assert missing == []


def test_whole_all_modules_use_automodule_members() -> None:
    sources = _sources()
    for module_name in sorted(WHOLE_ALL):
        assert re.search(rf"\.\. automodule:: {re.escape(module_name)}\n\s+:members:", sources), (
            module_name
        )


def test_each_stage_shows_its_module_docstring_and_only_its_run() -> None:
    directives = _directives()
    for module_name in STAGE_MODULES:
        assert ("automodule", module_name) in directives, module_name
        assert ("autofunction", f"{module_name}.run") in directives, module_name
    # A Stage module is never documented with :members: (it holds many
    # other public functions that are not part of the reference).
    sources = _sources()
    for module_name in STAGE_MODULES:
        assert not re.search(
            rf"\.\. automodule:: {re.escape(module_name)}\n\s+:members:", sources
        ), module_name


def test_no_private_name_and_no_module_outside_the_interface() -> None:
    sources = _sources()
    named = set(DOTTED_ROAP_NAME.findall(sources))
    assert not [name for name in named if any(part.startswith("_") for part in name.split("."))]
    modules = {".".join(name.split(".")[:2]) for name in named}
    assert modules <= DOCUMENTED_MODULES | {"roap.cli"}, sorted(modules - DOCUMENTED_MODULES)
    # roap.cli appears only through the CLI page, never with autodoc.
    assert not [target for kind, target in _directives() if target.startswith("roap.cli")]


def test_cli_page_is_generated_from_the_live_app() -> None:
    cli_page = (SPHINX_DIR / "cli.rst").read_text(encoding="utf-8")
    assert ".. roap-cli-help::" in cli_page
    conf = (SPHINX_DIR / "conf.py").read_text(encoding="utf-8")
    assert "from cli_help import all_help" in conf
    module = CLI_HELP.read_text(encoding="utf-8")
    assert "from roap.cli import app" in module
    assert "typer.main.get_command(app)" in module
    assert "subprocess" not in conf + module
    assert "Usage:" not in cli_page, "help text is copied into the repository"


# Typer decides at import time whether rich styles its output, from these
# variables, so each environment is tried in a fresh process.
TERMINAL_VARS = (
    "GITHUB_ACTIONS",
    "FORCE_COLOR",
    "PY_COLORS",
    "NO_COLOR",
    "COLUMNS",
    "PYTHONIOENCODING",
)
HELP_ENVIRONMENTS = [
    {},
    {"GITHUB_ACTIONS": "true"},
    {"FORCE_COLOR": "1"},
    {"PY_COLORS": "1"},
    {"NO_COLOR": "1"},
    {"COLUMNS": "200"},
    {"COLUMNS": "40"},
    {"GITHUB_ACTIONS": "true", "FORCE_COLOR": "1", "COLUMNS": "200"},
    # The stdout encoding of the Windows runner; the help text has box characters.
    {"PYTHONIOENCODING": "cp1252"},
]


def _help_text(extra: dict[str, str]) -> str:
    env = {k: v for k, v in os.environ.items() if k not in TERMINAL_VARS}
    env.update(extra)
    result = subprocess.run(
        [sys.executable, str(CLI_HELP)],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        encoding="utf-8",
        timeout=120,
    )
    assert result.returncode == 0, f"{extra}: {result.stderr[-2000:]}"
    return result.stdout


def test_cli_help_text_is_the_same_in_every_terminal_environment() -> None:
    texts = {json.dumps(extra): _help_text(extra) for extra in HELP_ENVIRONMENTS}
    plain = texts[json.dumps({})]
    assert "Usage: roap run" in plain
    assert "--config-dir" in plain
    for name, text in texts.items():
        assert "\x1b" not in text, name
        assert text == plain, name


@pytest.fixture(scope="module")
def docs_build_cmd() -> str:
    pixi = tomllib.loads((REPO_ROOT / "pixi.toml").read_text(encoding="utf-8"))
    return pixi["feature"]["docs"]["tasks"]["docs-build"]["cmd"]


def test_docs_build_runs_sphinx_after_the_book(docs_build_cmd: str) -> None:
    pixi = tomllib.loads((REPO_ROOT / "pixi.toml").read_text(encoding="utf-8"))
    assert "sphinx" in pixi["feature"]["docs"]["dependencies"]
    book, _, api = docs_build_cmd.partition(" && ")
    # The book build empties _build/html, so Sphinx must run after it.
    assert book.startswith("jupyter book build --html")
    args = api.split()
    assert args[0] == "sphinx-build"
    assert "-W" in args
    assert args[-2:] == ["docs/api/sphinx", "_build/html/api"]
    # Doctrees go outside the published folder.
    doctrees = args[args.index("-d") + 1]
    assert doctrees.startswith("_build/") and not doctrees.startswith("_build/html")


def test_build_outputs_are_gitignored(docs_build_cmd: str) -> None:
    args = docs_build_cmd.partition(" && ")[2].split()
    paths = ["_build/html/api/index.html", args[args.index("-d") + 1] + "/environment.pickle"]
    result = subprocess.run(
        ["git", "check-ignore", *paths], cwd=REPO_ROOT, capture_output=True, text=True, timeout=60
    )
    assert result.stdout.split() == paths


def test_book_toc_keeps_the_api_reference_section() -> None:
    myst = yaml.safe_load((REPO_ROOT / "myst.yml").read_text(encoding="utf-8"))
    section = next(e for e in myst["project"]["toc"] if e.get("title") == "API reference")
    assert section["children"] == [{"file": "docs/api/api-reference.md"}]


def test_book_page_links_to_the_sub_site() -> None:
    # MyST prefixes a root-relative link with BASE_URL, so the same link works
    # locally and on GitHub Pages under /roap.
    assert "](/api/index.html)" in BOOK_PAGE.read_text(encoding="utf-8")


def test_sub_site_links_back_to_the_book() -> None:
    index = (SPHINX_DIR / "index.rst").read_text(encoding="utf-8")
    assert "<../index.html>`_" in index
    assert "<../glossary/index.html>`_" in index
