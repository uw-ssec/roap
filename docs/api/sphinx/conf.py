"""Sphinx configuration of the API reference sub-site (#57).

Jupyter Book 2 has no autodoc, so ``pixi run docs-build`` builds the book
and then this project into ``_build/html/api``, which the book's API
reference page links to. No version is shown: it comes from git tags, which
a shallow checkout does not have.
"""

import typer
from docutils import nodes
from docutils.statemachine import StringList
from sphinx.errors import ExtensionError
from sphinx.util.docutils import SphinxDirective
from sphinx.util.nodes import nested_parse_with_titles
from typer.testing import CliRunner

project = "ROAP"
html_title = "ROAP API reference"

extensions = [
    "sphinx.ext.autodoc",
    "sphinx.ext.autosummary",
    "sphinx.ext.napoleon",
    "sphinx.ext.viewcode",
]

napoleon_numpy_docstring = True
napoleon_google_docstring = False

# Width of the --help text on the CLI page.
CLI_HELP_WIDTH = 80


def cli_help(args: list[str]) -> str:
    """Return what ``roap <args> --help`` prints, without colour."""
    from roap.cli import app

    result = CliRunner().invoke(
        app,
        [*args, "--help"],
        prog_name="roap",
        color=False,
        terminal_width=CLI_HELP_WIDTH,
        env={"COLUMNS": str(CLI_HELP_WIDTH), "NO_COLOR": "1", "FORCE_COLOR": None},
    )
    if result.exit_code != 0 or "\x1b" in result.output:
        raise ExtensionError(
            f"roap {' '.join(args)} --help failed or printed colour codes:\n{result.output}"
        )
    return "\n".join(line.rstrip() for line in result.output.strip("\n").splitlines())


class RoapCliHelp(SphinxDirective):
    """Insert a section with the ``--help`` text of ``roap`` and of each command.

    The commands are read from the live Typer app, so a new command appears
    without an edit here.
    """

    def run(self) -> list[nodes.Node]:
        from roap.cli import app

        group = typer.main.get_command(app)
        lines: list[str] = []
        for args in [[], *([name] for name in group.commands)]:
            title = "``" + " ".join(["roap", *args]) + "``"
            lines += [title, "-" * len(title), "", ".. code-block:: text", ""]
            lines += ["   " + line if line else "" for line in cli_help(args).splitlines()]
            lines.append("")
        container = nodes.section()
        nested_parse_with_titles(self.state, StringList(lines, source="roap --help"), container)
        return container.children


def setup(app):
    app.add_directive("roap-cli-help", RoapCliHelp)
