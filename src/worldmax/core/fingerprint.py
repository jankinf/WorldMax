"""Content identifiers for local artifacts and in-flight gateway requests."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Iterable

SHOT_FIELDS = (
    "plotId",
    "location",
    "shotSize",
    "cameraMove",
    "lens",
    "cameraNote",
    "ffDesc",
    "beats",
    "cast",
    "props",
    "dialogue",
    "audioDesc",
)


def shot_inputs(shot: dict) -> dict:
    """Exclude derived state IDs, paths and UI fields from edit comparisons."""
    return {
        name: shot.get(name, [] if name in ("cast", "props", "dialogue") else None) for name in SHOT_FIELDS
    }


def fingerprint(data: object, files: Iterable[Path] = ()) -> str:
    """Paths are deliberately excluded so moving a job preserves its identity."""
    digest = hashlib.sha256(json.dumps(data, sort_keys=True, separators=(",", ":")).encode())
    for path in files:
        part = hashlib.sha256()
        with Path(path).open("rb") as stream:
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                part.update(block)
        digest.update(part.digest())
    return "v1:" + digest.hexdigest()
