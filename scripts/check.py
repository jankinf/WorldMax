"""Run the same offline checks locally and in CI."""

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def run(*command):
    print("+", *command, flush=True)
    subprocess.run(command, cwd=ROOT, check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--python", action="store_true", help="Python checks only")
    group.add_argument("--web", action="store_true", help="frontend and workspace checks only")
    args = parser.parse_args()
    if not args.web:
        run("ruff", "check")
        run("vulture")
        scoped = ["src/worldmax", "scripts"]
        run("ruff", "format", "--check", *scoped)
        run("ty", "check", *scoped)
        run(sys.executable, "-m", "pytest", "-q")
    if not args.python:
        for command in (["ci"], ["run", "typecheck"], ["run", "build"], ["test"]):
            run("npm", "--prefix", "web", *command)
        for check in ("web_contract", "web_i18n", "web_rebuild"):
            run(sys.executable, f"tests/{check}.py")


if __name__ == "__main__":
    main()
