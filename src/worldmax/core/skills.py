"""Reading a skill file's body, for the stages whose channel is a single model call.

The world coder is an agentic session, so its skill is installed as a file it reads.
The storyboard and asset stages are one prompt each, so the same normative text is
embedded in the prompt instead. Both read the same file, so the two cannot drift.
"""

from __future__ import annotations

from pathlib import Path


def body(path: str | Path) -> str:
    """The markdown body of a ``SKILL.md``, without its YAML front matter."""
    text = Path(path).read_text(encoding="utf-8")
    if text.startswith("---"):
        end = text.find("\n---", 3)
        if end != -1:
            text = text[end + 4 :]
    return text.strip()


__all__ = ["body"]
