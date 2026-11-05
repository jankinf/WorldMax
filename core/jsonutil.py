"""Small helpers shared by the stages: JSON files, slugs, hashes, model replies."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
import re
from pathlib import Path
from typing import Any

_PATH_UNSAFE = re.compile(r'[\\/:*?"<>|\x00-\x1f]')


def read_json(path: str | Path) -> Any:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _atomic_write(path: Path, text: str) -> Path:
    """Write via a sibling temp file + rename, so a reader never sees a torn file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        os.replace(temp, path)
    except BaseException:
        Path(temp).unlink(missing_ok=True)
        raise
    return path


def write_json(path: str | Path, payload: Any) -> Path:
    path = Path(path)
    return _atomic_write(path, json.dumps(payload, ensure_ascii=False, indent=2) + "\n")


def write_json_atomic(path: str | Path, payload: Any) -> Path:
    """Alias kept for callers that want the intent to be obvious."""
    return write_json(path, payload)


def write_text(path: str | Path, text: str) -> Path:
    path = Path(path)
    return _atomic_write(path, text)


def slug(text: str, fallback: str = "item", max_length: int = 40) -> str:
    """Filesystem-safe stem. Keeps CJK readable — the title stays the title."""
    cleaned = _PATH_UNSAFE.sub("", str(text)).strip().replace(" ", "_")
    return cleaned[:max_length] or fallback


def digest(path: str | Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def tree_hashes(root: str | Path, *, suffixes: tuple[str, ...] | None = None) -> dict[str, str]:
    """``{relative path: sha256}`` for every file under ``root``, for provenance."""
    root = Path(root)
    hashes = {}
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        if suffixes is not None and path.suffix not in suffixes:
            continue
        hashes[str(path.relative_to(root))] = digest(path)
    return hashes


def extract_json_object(text: str) -> dict:
    """The first JSON object in a model reply, tolerating fences and thinking blocks."""
    if not text or not text.strip():
        raise ValueError("model returned an empty reply")
    cleaned = re.sub(r"<thinking>.*?</thinking>", "", text, flags=re.DOTALL).strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
    decoder = json.JSONDecoder()
    for index, char in enumerate(cleaned):
        if char != "{":
            continue
        try:
            payload, _ = decoder.raw_decode(cleaned[index:])
        except json.JSONDecodeError:
            continue
        if isinstance(payload, dict):
            return payload
    raise ValueError(f"no JSON object in the model reply; first 400 chars: {cleaned[:400]}")


def require(mapping: dict, key: str, where: str):
    if key not in mapping:
        raise ValueError(f"{where} is missing `{key}`")
    return mapping[key]


def require_text(value: Any, where: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{where} must be a non-empty string")
    return value.strip()


def require_list(value: Any, where: str, *, min_length: int = 0) -> list:
    if not isinstance(value, list):
        raise ValueError(f"{where} must be a list, got {type(value).__name__}")
    if len(value) < min_length:
        raise ValueError(f"{where} must have at least {min_length} entries")
    return value


def require_int(value: Any, where: str, *, minimum: int | None = None, maximum: int | None = None) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{where} must be an integer, got {value!r}")
    if minimum is not None and value < minimum:
        raise ValueError(f"{where} must be >= {minimum}, got {value}")
    if maximum is not None and value > maximum:
        raise ValueError(f"{where} must be <= {maximum}, got {value}")
    return value
