"""Sphinx configuration of the API reference sub-site (#57).

Jupyter Book 2 has no autodoc, so ``pixi run docs-build`` builds the book
and then this project into ``_build/html/api``, which the book's API
reference page links to. No version is shown: it comes from git tags, which
a shallow checkout does not have.
"""

import sys
from pathlib import Path

from docutils import nodes
from docutils.statemachine import StringList
from sphinx.util.docutils import SphinxDirective
from sphinx.util.nodes import nested_parse_with_titles

sys.path.insert(0, str(Path(__file__).parent))
from cli_help import all_help  # noqa: E402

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


class RoapCliHelp(SphinxDirective):
    """Insert a section with the ``--help`` text of ``roap`` and of each command.

    The commands are read from the live Typer app, so a new command appears
    without an edit here.
    """

    def run(self) -> list[nodes.Node]:
        lines: list[str] = []
        for args, text in all_help():
            title = "``" + " ".join(["roap", *args]) + "``"
            lines += [title, "-" * len(title), "", ".. code-block:: text", ""]
            lines += ["   " + line if line else "" for line in text.splitlines()]
            lines.append("")
        container = nodes.section()
        nested_parse_with_titles(self.state, StringList(lines, source="roap --help"), container)
        return container.children


def setup(app):
    app.add_directive("roap-cli-help", RoapCliHelp)
