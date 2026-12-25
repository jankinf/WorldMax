"""Shared clip results and failure categories."""

from dataclasses import dataclass
from pathlib import Path


class RetryableError(RuntimeError):
    """A billed task is still alive or the network failed: resuming is free."""


class SubmissionError(RuntimeError):
    """Creation failed or may have succeeded. Do not retry this request blindly."""


class TaskFailedError(RuntimeError):
    """The provider reported the render itself failed: a new task is allowed."""


@dataclass(slots=True)
class ClipResult:
    path: Path
    backend: str
    degraded: bool = False  # True when the proxy's in-between motion was not used
    detail: str = ""
