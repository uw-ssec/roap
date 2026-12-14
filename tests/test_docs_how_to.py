"""The how-to guides of the documentation site (#60).

Offline and in the default environment: these tests read ``myst.yml``, the
guides under ``docs/how-to/``, ``GLOSSARY.md``, ``pixi.toml`` and
``run_pipeline.sh``, and inspect the ``roap`` Typer app without running it.

Two checks guard against the guides drifting from the code. Every command
line in a guide's ``bash`` block must name a Pixi task, a ``roap`` command or
a script that exists, and every ``--option`` on it must be one that command
accepts. Every repository path a guide gives in backticks under a tracked
top-level folder must exist. Neither check runs a command or checks what a
command prints.
"""

from __future__ import annotations

import re
import shlex
import tomllib
from pathlib import Path

import pytest
import typer
import yaml

from roap.cli import app

REPO_ROOT = Path(__file__).resolve().parent.parent
HOW_TO = "docs/how-to"
INDEX = f"{HOW_TO}/how-to-guides.md"
GUIDES = [
    f"{HOW_TO}/configure-a-stage.md",
    f"{HOW_TO}/use-your-own-workbook.md",
    f"{HOW_TO}/verify-a-run-bundle.md",
    f"{HOW_TO}/run-from-the-gui.md",
    f"{HOW_TO}/cut-a-release.md",
]

# A Markdown link from a page under docs/how-to/ to the glossary, with an
# optional heading anchor.
GLOSSARY_LINK = re.compile(r"\]\(\.\./\.\./GLOSSARY\.md(?:#(?P<anchor>[^)]*))?\)")
BASH_BLOCK = re.compile(r"^[ \t]*```bash\n(?P<body>.*?)^[ \t]*```", re.DOTALL | re.MULTILINE)
INLINE_CODE = re.compile(r"(?<!`)`([^`\n]+)`(?!`)")
TRACKED_DIRS = (".agents", ".github", "configs", "docs", "examples", "notebooks", "src", "tests", "tools")


def _toc_files(entries: list) -> list[str]:
    files = []
    for entry in entries:
        if "file" in entry:
            files.append(entry["file"])
        files.extend(_toc_files(entry.get("children", [])))
    return files


def _read(path: str) -> str:
    return (REPO_ROOT / path).read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def toc() -> list:
    return yaml.safe_load(_read("myst.yml"))["project"]["toc"]


def test_how_to_section_lists_the_index_then_the_five_guides(toc: list) -> None:
    section = next(e for e in toc if e.get("title") == "How-to guides")
    assert _toc_files([section]) == [INDEX, *GUIDES]


@pytest.mark.parametrize("path", [INDEX, *GUIDES])
def test_page_exists_and_has_a_title(path: str) -> None:
    text = _read(path)
    assert text.startswith("# "), f"{path} does not start with a level-1 heading"


def test_index_links_every_guide() -> None:
    text = _read(INDEX)
    for guide in GUIDES:
        assert f"]({Path(guide).name})" in text, f"{INDEX} does not link {guide}"


@pytest.mark.parametrize("path", GUIDES)
def test_guide_links_to_the_glossary(path: str) -> None:
    assert GLOSSARY_LINK.search(_read(path)), f"{path} has no link to GLOSSARY.md"


def test_glossary_links_name_existing_headings() -> None:
    # MyST gives each heading an id from its text: lower case, spaces to "-".
    headings = re.findall(r"^#{1,6} (.+)$", _read("GLOSSARY.md"), re.MULTILINE)
    anchors = {re.sub(r"[^a-z0-9]+", "-", h.strip().lower()).strip("-") for h in headings}
    for path in [INDEX, *GUIDES]:
        for match in GLOSSARY_LINK.finditer(_read(path)):
            anchor = match.group("anchor")
            assert anchor is None or anchor in anchors, f"{path}: no heading for #{anchor} in GLOSSARY.md"


# ---------------------------------------------------------------------------
# Drift: the commands and paths the guides name
# ---------------------------------------------------------------------------


def _pixi_tasks() -> dict[str, str]:
    pixi = tomllib.loads(_read("pixi.toml"))
    tasks = dict(pixi.get("tasks", {}))
    for feature in pixi.get("feature", {}).values():
        tasks.update(feature.get("tasks", {}))
    return {name: (task["cmd"] if isinstance(task, dict) else task) for name, task in tasks.items()}


def _run_pipeline_options() -> set[str]:
    # The case labels of run_pipeline.sh's argument loop, e.g. "-h|--help)".
    labels = re.findall(r"^\s+(-[-a-z|]+)\)$", _read("run_pipeline.sh"), re.MULTILINE)
    return {opt for label in labels for opt in label.split("|")}


def _roap_commands() -> dict[str, set[str]]:
    group = typer.main.get_command(app)
    commands = {"": {opt for p in group.params for opt in [*p.opts, *p.secondary_opts]}}
    for name, command in group.commands.items():
        commands[name] = {opt for p in command.params for opt in [*p.opts, *p.secondary_opts]}
    return commands


def _command_lines(path: str) -> list[list[str]]:
    lines = []
    for block in BASH_BLOCK.finditer(_read(path)):
        for line in block.group("body").splitlines():
            line = line.strip()
            if line and not line.startswith("#"):
                lines.append(shlex.split(line))
    return lines


def _check_roap(args: list[str], commands: dict[str, set[str]]) -> list[str]:
    name = "" if not args or args[0].startswith("-") else args[0]
    if name not in commands:
        return [f"roap has no command {name!r}"]
    return [f"roap {name} has no option {a}" for a in args if a.startswith("--") and a not in commands[name]]


def _check_script(script: str, args: list[str]) -> list[str]:
    path = REPO_ROOT / script
    if not path.is_file():
        return [f"no script {script}"]
    text = path.read_text(encoding="utf-8")
    return [f"{script} has no option {a}" for a in args if a.startswith("--") and f'"{a}"' not in text]


def _problems(tokens: list[str], tasks: dict[str, str], roap: dict[str, set[str]], shell: set[str]) -> list[str]:
    if tokens[:2] != ["pixi", "run"]:
        return []  # git, gh, mkdir, cp: not checked
    rest = tokens[2:]
    if rest[:1] == ["-e"]:
        rest = rest[2:]
    name, args = rest[0], rest[1:]
    if name == "roap":
        return _check_roap(args, roap)
    if name == "python":
        return _check_script(args[0], args[1:]) if args[0].endswith(".py") else []
    if name not in tasks:
        return [f"no Pixi task {name!r}"]
    cmd = tasks[name].split()
    if cmd[0] == "roap":
        return _check_roap(cmd[1:] + args, roap)
    if cmd[0] == "./run_pipeline.sh":
        return [f"run_pipeline.sh has no option {a}" for a in args if a.startswith("-") and a not in shell]
    if cmd[0] == "python" and cmd[1].endswith(".py"):
        return _check_script(cmd[1], args)
    return []


@pytest.mark.parametrize("path", GUIDES)
def test_guide_commands_and_options_exist(path: str) -> None:
    tasks, roap, shell = _pixi_tasks(), _roap_commands(), _run_pipeline_options()
    problems = [p for tokens in _command_lines(path) for p in _problems(tokens, tasks, roap, shell)]
    assert problems == []


def test_the_command_check_catches_a_wrong_option() -> None:
    tasks, roap, shell = _pixi_tasks(), _roap_commands(), _run_pipeline_options()
    assert _problems(["pixi", "run", "verify-bundle", "x", "--jsn"], tasks, roap, shell)
    assert _problems(["pixi", "run", "pipeline", "a.xlsx", "out", "--config-folder", "c"], tasks, roap, shell)
    assert _problems(["pixi", "run", "roap", "verify", "x"], tasks, roap, shell)
    assert _problems(["pixi", "run", "manual-regression", "a.xlsx", "--expected", "1"], tasks, roap, shell)
    assert not _problems(["pixi", "run", "pipeline", "a.xlsx", "out", "--config-dir", "c"], tasks, roap, shell)


@pytest.mark.parametrize("path", GUIDES)
def test_repository_paths_in_backticks_exist(path: str) -> None:
    missing = []
    for code in INLINE_CODE.findall(_read(path)):
        if " " in code or "<" in code or code.split("/")[0] not in TRACKED_DIRS or "/" not in code:
            continue
        if not (REPO_ROOT / code).exists():
            missing.append(code)
    assert missing == []
