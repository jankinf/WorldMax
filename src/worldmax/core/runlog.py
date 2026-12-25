"""Per-execution diagnostics. Only pass machine fields to event(), never free text."""

from __future__ import annotations

import json
import re
import time
from collections.abc import Callable
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from pathlib import Path
from threading import RLock
from traceback import walk_tb
from uuid import uuid4

_sink: ContextVar[Callable[..., None] | None] = ContextVar("run_log", default=None)
_context = ContextVar("run_fields", default={})
_settings = ContextVar("run_settings", default=None)


def level(row):
    name = row["event"]
    if name.endswith((".failed", ".rejected", ".unconfirmed")):
        return "error"
    if "error" in row or name.endswith(("retry", ".invalid", ".interrupted", ".repair")):
        return "warning"
    return "info"


def event(name, **fields):
    sink = _sink.get()
    if sink:
        sink(name, **{**_context.get(), **fields})


def _source(filename):
    path = Path(filename)
    package = Path(__file__).resolve().parents[1]
    return path.relative_to(package).as_posix() if path.is_relative_to(package) else path.name


@contextmanager
def span(name, **fields):
    """Capture errors at their source, before a worker aggregates or wraps them."""
    token = _context.set({**_context.get(), **fields})
    start = time.monotonic()
    try:
        event(name + ".start")
        yield
    except BaseException as exc:
        frames = [
            {"file": _source(frame.f_code.co_filename), "line": line, "function": frame.f_code.co_name}
            for frame, line in walk_tb(exc.__traceback__)
        ]
        status = "interrupted" if isinstance(exc, KeyboardInterrupt) else "failed"
        event(
            name + "." + status,
            error=type(exc).__name__,
            frames=frames[-6:],
            elapsed_ms=round((time.monotonic() - start) * 1000),
        )
        raise
    else:
        event(name + ".done", elapsed_ms=round((time.monotonic() - start) * 1000))
    finally:
        _context.reset(token)


def redact(text, settings=None):
    settings = settings or _settings.get()
    if settings:
        for key in sorted(
            {
                settings.api_key,
                settings.video_api_key,
                settings.coder_api_key,
                *getattr(settings, "_profile_keys", ()),
            },
            key=len,
            reverse=True,
        ):
            if key:
                text = text.replace(key, "[redacted]")
    text = re.sub(r"(?i)Bearer\s+[^\s,]+", "Bearer [redacted]", text)
    return re.sub(r"(?i)https?://[^\s]+", "[url]", text)


@contextmanager
def recording(root: Path, operation: str, *, report=None, settings=None):
    """Append human progress to run.log and isolate each attempt in its own JSONL file."""
    logs = root / "logs"
    logs.mkdir(mode=0o700, exist_ok=True)
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ-") + uuid4().hex[:8]
    lock = RLock()
    with (
        (logs / f"{run_id}.jsonl").open("x", encoding="utf-8") as stream,
        (root / "run.log").open("a", encoding="utf-8") as history,
    ):

        def write(name, **fields):
            with lock:
                now = datetime.now(timezone.utc).isoformat(timespec="milliseconds")
                row = dict(time=now, run_id=run_id, event=name, **fields)
                row["level"] = level(row)
                stream.write(json.dumps(row, ensure_ascii=False) + "\n")
                stream.flush()
                if name.startswith("run."):
                    history.write(f"[{now}] {run_id} {operation} {name} {fields.get('error', '')}\n")
                    history.flush()

        def progress(line):
            with lock:
                safe = redact(line)
                history.write(safe + "\n")
                history.flush()
                if report is not None:
                    report(safe)

        config = _settings.set(settings)
        token = _sink.set(write)
        try:
            with span("run", operation=operation):
                yield progress
        finally:
            _sink.reset(token)
            _settings.reset(config)
