"""The ``--help`` text of ``roap`` and its commands, for the CLI page (#57).

``conf.py`` builds the CLI page from :func:`all_help`. Run as a script, this
module prints the same text, which the tests compare across environments.
It needs only ``typer`` and ``roap``, not Sphinx.
"""

import re
import sys

import typer
from typer.testing import CliRunner

# Width of the --help text on the CLI page.
WIDTH = 80

# ANSI escape sequences: CSI (colours, bold) and OSC (hyperlinks).
ANSI_ESCAPE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)")


def command_args() -> list[list[str]]:
    """Return the arguments before ``--help``: none, then each command of the live app."""
    from roap.cli import app

    return [[], *([name] for name in typer.main.get_command(app).commands)]


def cli_help(args: list[str]) -> str:
    """Return what ``roap <args> --help`` prints, without colour."""
    from roap.cli import app

    result = CliRunner().invoke(
        app,
        [*args, "--help"],
        prog_name="roap",
        color=False,
        terminal_width=WIDTH,
        env={"COLUMNS": str(WIDTH)},
    )
    # Typer makes rich style its output, whatever is passed here, when
    # GITHUB_ACTIONS, FORCE_COLOR or PY_COLORS was set at import, so the
    # styling is removed from the text instead.
    text = ANSI_ESCAPE.sub("", result.output)
    if result.exit_code != 0 or "\x1b" in text:
        raise RuntimeError(f"roap {' '.join(args)} --help failed or kept an escape code:\n{text}")
    return "\n".join(line.rstrip() for line in text.strip("\n").splitlines())


def all_help() -> list[tuple[list[str], str]]:
    """Return ``(args, help text)`` for ``roap`` and for each of its commands."""
    return [(args, cli_help(args)) for args in command_args()]


if __name__ == "__main__":
    # The help text has box characters, which a cp1252 stdout (Windows) cannot encode.
    sys.stdout.reconfigure(encoding="utf-8")
    for args, text in all_help():
        print(" ".join(["$ roap", *args, "--help"]))
        print(text)
