"""Verify local documentation links and both guides against the shipped CLI."""
import re
import shlex
from pathlib import Path
from urllib.parse import unquote, urlsplit

from worldmax.app.pipeline import _parse_args
from worldmax.core.workflow import STAGES

ROOT = Path(__file__).resolve().parents[1]


def test_documentation_links():
    pages = [ROOT / "AGENTS.md", ROOT / ".github/CONTRIBUTING.md", *ROOT.glob("README*.md"), ROOT / "web/README.md", *ROOT.glob("docs/**/*.md")]
    for page in pages:
        for link in re.findall(r"\]\(([^\s)]+)\)", page.read_text()):
            url = urlsplit(link)
            if url.scheme:
                continue
            target = (page.parent / unquote(url.path)).resolve() if url.path else page
            assert target.exists(), (page.name, link)
            if url.fragment and target.suffix == ".md":
                headings = re.findall(r"^#+ (.*)$", target.read_text(), re.M)
                anchors = {re.sub(r"[^\w -]", "", h.lower()).replace(" ", "-") for h in headings}
                assert unquote(url.fragment) in anchors, (page.name, link)


def test_guides_use_the_same_workflow_and_supported_flags():
    for language in ("en", "zh-CN"):
        guide = ROOT / "docs" / language
        architecture = (guide / "architecture.md").read_text()
        rows = re.findall(r"^\| `([a-z]+)` \|", architecture, re.M)
        assert rows == list(STAGES)
        cli = (guide / "cli.md").read_text()
        commands = re.findall(r"uv run --locked worldmax ((?:generate|resume) [^`\n]+)", cli)
        assert len(commands) >= 5
        for command in commands:
            _parse_args(shlex.split(command))


def test_example_arguments():
    for page in (ROOT / "docs/examples").glob("*.md"):
        flags = re.findall(r"`(--plots [^`]+)`", page.read_text())
        assert len(flags) == 2
        for line in flags:
            _parse_args(["generate", "idea", *shlex.split(line)])
