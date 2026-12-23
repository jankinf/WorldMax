"""Command dispatch for the installed CLI and the source launcher."""

import sys
from importlib.metadata import version

HELP = """WorldMax
  worldmax setup               Initialize .env and install Chromium
  worldmax doctor              Check configuration and local tools
  worldmax web [--dev]         Start the workspace at http://127.0.0.1:4174
  worldmax generate "IDEA"     Generate a new film (may incur charges)
  worldmax resume DIR          Continue a job with its saved shot limit
  worldmax inspect DIR         Summarize the latest execution
  worldmax logs DIR            Show diagnostic events and errors
  worldmax --version           Print the project version

Use --help after any command for options."""


def main(args=None):
    args = sys.argv[1:] if args is None else args
    if not args or args[0] in ("-h", "--help"):
        print(HELP)
        return 0
    if args[0] in ("--version", "-V"):
        print("WorldMax", version("worldmax"))
        return 0
    if args[0] == "web":
        from .web import launch

        return launch.main(args[1:])
    if args[0] in ("inspect", "logs"):
        from .app import diagnostics

        return diagnostics.main(args[0], args[1:])
    if args[0] == "setup":
        from .app import setup

        return setup.main(args[1:])
    if args[0] == "doctor":
        from .app import doctor

        return doctor.main(args[1:])
    from .app import pipeline

    return pipeline.main(args)
