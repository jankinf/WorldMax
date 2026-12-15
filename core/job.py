"""Run layout: one directory per job, one area per stage.

    outputs/<job>/
      job.json                    the brief and a ledger of finished stages
      script/                     plot_chain.json, screenplay.json, screenplay.txt
      world/                      the one living world (case/, world.json, views/)
      storyboard/shots.json       the fixed-length shot list
      assets/                     reference library rendered from the world
      shots/shot_000/             proxy.mp4, reference.png, video.mp4, manifest.json
      final/                      final.mp4, final.png
      archive/<stamp>/            what `--from` moved aside

Stages read earlier stages only through these files, and every artifact that
already exists is reused, so re-running a job resumes it. ``archive`` is how a
stage is redone: its artifacts (and everything downstream) are moved, never
deleted, so a paid result can always be recovered.
"""

from __future__ import annotations

import os
import shutil
import time
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable

from filelock import FileLock, Timeout

from .config import ROOT
from .jsonutil import read_json, slug, write_json

STAGES = ("script", "storyboard", "world", "assets", "shots", "references", "video", "final")

# Per-shot artifacts moved when only the rendered media (not the proxy) is redone.
REFERENCE_FILES = (
    "reference.png", "reference_record.json", "reference_prompt.txt", "proxy_first.png",
    "reference_last.png", "reference_last_prompt.txt", "proxy_last.png", "sheet_*.png",
)
VIDEO_FILES = (
    "video.task.json", "last_frame.png", "video.download.mp4",
    "video.mp4", "video.json", "video_preview.png", "video.proxy_last.png",
)

MEDIA_FILES = REFERENCE_FILES + VIDEO_FILES

# Globs relative to the job root, per stage. Order inside STAGES is dependency order.
ARTIFACTS = {
    "script": ["script"],
    "world": ["world"],
    "storyboard": ["storyboard"],
    "assets": ["assets"],
    "shots": ["shots"],
    "references": [f"shots/*/{name}" for name in REFERENCE_FILES],
    "video": [f"shots/*/{name}" for name in VIDEO_FILES],
    "final": ["final"],
}


class JobBusyError(RuntimeError):
    """Another process is writing this job."""


@dataclass
class Job:
    root: Path

    @classmethod
    def create(cls, idea: str, *, title: str = "", params: dict | None = None,
               outputs: str | Path | None = None) -> "Job":
        base = Path(outputs) if outputs else ROOT / "outputs"
        stamp = time.strftime("%Y%m%d-%H%M%S")
        name = f"{stamp}-{slug(title or idea, 'world', 24)}"
        root = base / name
        suffix = 1
        while root.exists():
            root = base / f"{name}-{suffix}"
            suffix += 1
        root.mkdir(parents=True)
        write_json(root / "job.json", {"idea": idea, "title": title, "created": stamp,
                                       "params": params or {}, "stages": {}})
        return cls(root)

    @property
    def params(self) -> dict:
        return self.meta.get("params") or {}

    def update_params(self, params: dict) -> None:
        meta = self.meta
        if meta.get("params", {}).get("shots_limit") != params.get("shots_limit"):
            # A previous trial's completion only covered its own range. Retain
            # the files and upstream ledger, then let each consumer reuse them.
            for stage in STAGES[STAGES.index("shots"):]:
                meta.get("stages", {}).pop(stage, None)
        meta["params"] = params
        write_json(self.root / "job.json", meta)

    @classmethod
    def open(cls, path: str | Path) -> "Job":
        root = Path(path).expanduser().resolve()
        if not (root / "job.json").is_file():
            raise FileNotFoundError(f"{root} is not a WorldMax job (no job.json)")
        return cls(root)

    # -- paths

    @property
    def meta(self) -> dict:
        return read_json(self.root / "job.json")

    @property
    def idea(self) -> str:
        return self.meta["idea"]

    @property
    def script_dir(self) -> Path:
        return self.root / "script"

    @property
    def plot_chain_path(self) -> Path:
        return self.script_dir / "plot_chain.json"

    @property
    def screenplay_path(self) -> Path:
        return self.script_dir / "screenplay.json"

    @property
    def world_dir(self) -> Path:
        return self.root / "world"

    @property
    def world_manifest_path(self) -> Path:
        return self.world_dir / "world.json"

    @property
    def storyboard_dir(self) -> Path:
        return self.root / "storyboard"

    @property
    def shots_path(self) -> Path:
        return self.storyboard_dir / "shots.json"

    @property
    def assets_dir(self) -> Path:
        return self.root / "assets"

    @property
    def shots_dir(self) -> Path:
        return self.root / "shots"

    @property
    def final_dir(self) -> Path:
        return self.root / "final"

    @property
    def final_video_path(self) -> Path:
        return self.final_dir / "final.mp4"

    def shot_dir(self, idx: int) -> Path:
        return self.shots_dir / f"shot_{idx:03d}"

    # -- ledger

    def mark(self, stage: str, **fields) -> None:
        """Record a finished stage in ``job.json`` (last write wins)."""
        meta = self.meta
        started = ((meta.get("stages") or {}).get(stage) or {}).get("started")
        entry = {"finished": time.strftime("%Y-%m-%dT%H:%M:%S"), **fields}
        if started:
            entry["started"] = started
        meta.setdefault("stages", {})[stage] = entry
        _drop_stale(meta, stage)
        meta["status"] = {"state": "running", "stage": stage, "detail": f"{stage} done",
                          "updated": entry["finished"]}
        write_json(self.root / "job.json", meta)

    def done(self, stage: str) -> bool:
        """True only for a stage that finished; a started-but-failed stage is not done."""
        entry = (self.meta.get("stages") or {}).get(stage) or {}
        return bool(entry.get("finished") and not entry.get("error"))

    # -- edits that have not been rebuilt

    @property
    def stale(self) -> dict:
        """Stages whose on-disk artifacts no longer match an edit (advisory + run guard)."""
        return (self.meta.get("stale") or {})

    def mark_stale(self, stages: Iterable[str], reason: str, *, shots: Iterable[int] | None = None,
                   source: str = "") -> None:
        meta = self.meta
        table = meta.setdefault("stale", {})
        at = time.strftime("%Y-%m-%dT%H:%M:%S")
        shot_list = sorted({int(idx) for idx in shots}) if shots is not None else None
        for stage in stages:
            previous = table.get(stage) if isinstance(table.get(stage), dict) else {}
            if shot_list is not None and isinstance(previous, dict) and "shots" not in previous and previous.get("reason"):
                # An earlier edit already made this stage stale in full; do not narrow it.
                entry = {**previous, "reason": reason, "at": at}
                if source:
                    entry["source"] = source
            else:
                entry = {"reason": reason, "at": at}
                if shot_list is not None:
                    merged = set(previous.get("shots") or []) if isinstance(previous, dict) else set()
                    entry["shots"] = sorted(merged | set(shot_list))
                if source:
                    entry["source"] = source
            table[stage] = entry
        write_json(self.root / "job.json", meta)

    def clear_stale(self, *stages: str) -> None:
        if not self.stale:
            return
        meta = self.meta
        for stage in stages:
            _drop_stale(meta, stage)
        write_json(self.root / "job.json", meta)

    def update_meta(self, mutator: Callable[[dict], None]) -> dict:
        meta = self.meta
        mutator(meta)
        write_json(self.root / "job.json", meta)
        return meta

    # -- status

    @property
    def status(self) -> dict:
        return self.meta.get("status") or {}

    def set_status(self, state: str, *, stage: str = "", detail: str = "") -> None:
        meta = self.meta
        meta["status"] = {"state": state, "stage": stage, "detail": detail,
                          "updated": time.strftime("%Y-%m-%dT%H:%M:%S")}
        write_json(self.root / "job.json", meta)

    def stage_begin(self, stage: str) -> None:
        meta = self.meta
        entry = meta.setdefault("stages", {}).setdefault(stage, {})
        entry.pop("finished", None)
        entry.pop("error", None)
        entry.pop("progress", None)
        entry["started"] = time.strftime("%Y-%m-%dT%H:%M:%S")
        meta["status"] = {"state": "running", "stage": stage, "detail": "",
                          "updated": entry["started"]}
        write_json(self.root / "job.json", meta)

    def stage_failed(self, stage: str, error: str) -> None:
        meta = self.meta
        entry = meta.setdefault("stages", {}).setdefault(stage, {})
        entry.pop("finished", None)
        entry["error"] = error
        meta["status"] = {"state": "failed", "stage": stage, "detail": error,
                          "updated": time.strftime("%Y-%m-%dT%H:%M:%S")}
        write_json(self.root / "job.json", meta)

    def progress(self, stage: str, done: int, total: int | None = None, detail: str = "") -> None:
        """Per-work-item progress inside a stage, for the web's progress bar."""
        meta = self.meta
        entry = meta.setdefault("stages", {}).setdefault(stage, {})
        entry.pop("finished", None)
        entry.pop("error", None)
        entry["progress"] = {"done": done, "total": total, "detail": detail}
        meta["status"] = {"state": "running", "stage": stage,
                          "detail": detail or (f"{done}/{total}" if total else ""),
                          "updated": time.strftime("%Y-%m-%dT%H:%M:%S")}
        write_json(self.root / "job.json", meta)

    # -- run lock

    @property
    def lock_path(self) -> Path:
        return self.root / "run.lock"

    @contextmanager
    def exclusive(self):
        """Lock the job across processes. The PID file only reports activity to the UI."""
        # Keep the lock inode separate: write_json atomically replaces the PID file.
        guard = FileLock(self.root / ".run.guard", timeout=0)
        try:
            guard.acquire()
        except Timeout as exc:
            raise JobBusyError(f"job is already running or being edited: {self.root}") from exc
        try:
            write_json(self.lock_path, {"pid": os.getpid(), "started": time.strftime("%Y-%m-%dT%H:%M:%S")})
            try:
                yield
            finally:
                self.lock_path.unlink(missing_ok=True)
        finally:
            guard.release()

    @property
    def running_pid(self) -> int | None:
        """The pid of the process running this job, if that process is still alive."""
        try:
            pid = read_json(self.lock_path).get("pid")
        except (OSError, ValueError):
            return None
        if not isinstance(pid, int) or pid <= 0:
            return None
        try:
            os.kill(pid, 0)
        except OSError:
            return None
        return pid

    def check_pending_tasks(self, folders: Iterable[Path] | None = None) -> None:
        """Check the whole rebuild scope before moving even the first file."""
        if folders is None:
            folders = self.shots_dir.glob("shot_*")
        for folder in folders:
            task = folder / "video.task.json"
            if not task.exists():
                continue
            try:
                record = read_json(task)
            except (OSError, ValueError):
                record = None
            if not (isinstance(record, dict) and record.get("task_id") and record.get("url")):
                raise ValueError(
                    f"Cannot rebuild {folder.name} with an unresolved video.task.json. "
                    "Resume with --job or check the gateway task history first. See docs/gateway.md.")

    def archive(self, from_stage: str) -> Path | None:
        """Move ``from_stage``'s artifacts and everything downstream to ``archive/<stamp>/``."""
        if from_stage not in STAGES:
            raise ValueError(f"unknown stage {from_stage!r}; choose from {STAGES}")
        destination = self._archive_dir()
        moved = 0
        meta = self.meta
        removed = STAGES[STAGES.index(from_stage):]
        if "video" in removed:
            self.check_pending_tasks()
        for stage in removed:
            for pattern in ARTIFACTS[stage]:
                for path in sorted(self.root.glob(pattern)):
                    target = destination / path.relative_to(self.root)
                    target.parent.mkdir(parents=True, exist_ok=True)
                    self._archive_artifact(path, target)
                    moved += 1
            (meta.get("stages") or {}).pop(stage, None)
            _drop_stale(meta, stage)
        if "script" in removed:
            _drop_stale(meta, "screenplay")
        write_json(self.root / "job.json", meta)
        return destination if moved else None

    # -- scoped archive helpers for web edits (never stage-order-wide)

    def _archive_artifact(self, path: Path, target: Path) -> None:
        # Keep the last playable film at its public path until concat publishes
        # a validated replacement, even if the worker is killed in between.
        if path.resolve() == self.final_dir.resolve():
            shutil.copytree(path, target, symlinks=True)
        else:
            shutil.move(str(path), str(target))

    def _archive_dir(self, label: str = "") -> Path:
        base = self.root / "archive"
        stamp = time.strftime("%Y%m%d-%H%M%S")
        name = f"{stamp}-{slug(label, 'edit', 24)}" if label else stamp
        destination, suffix = base / name, 1
        while destination.exists():
            destination = base / f"{name}-{suffix}"
            suffix += 1
        return destination

    def archive_paths(self, paths: Iterable[str | Path], *, label: str = "edit",
                      stages: Iterable[str] = (), stale: Iterable[str] = ()) -> Path | None:
        """Move exactly these paths (files or dirs) aside. Stage marks are cleared only
        for ``stages``; stale keys are cleared for ``stale``. Nothing else is touched."""
        destination, moved = None, 0
        for raw in paths:
            path = Path(raw)
            if not path.is_absolute():
                path = self.root / path
            path = path.resolve()
            if path != self.root and self.root.resolve() not in path.parents:
                raise ValueError(f"refusing to archive {path}: outside the job")
            if not path.exists():
                continue
            if destination is None:
                destination = self._archive_dir(label)
            target = destination / path.relative_to(self.root.resolve())
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.exists():
                target = target.with_name(f"{target.name}-{time.time_ns()}")
            self._archive_artifact(path, target)
            moved += 1
        if not moved:
            if stages or stale:
                meta = self.meta
                for stage in stages:
                    (meta.get("stages") or {}).pop(stage, None)
                    _drop_stale(meta, stage)
                for key in stale:
                    _drop_stale(meta, key)
                write_json(self.root / "job.json", meta)
            return None
        meta = self.meta
        for stage in stages:
            (meta.get("stages") or {}).pop(stage, None)
            _drop_stale(meta, stage)
        for key in stale:
            _drop_stale(meta, key)
        write_json(self.root / "job.json", meta)
        return destination

    def archive_shots(self, indices: Iterable[int], *, media: bool = False,
                      label: str = "shots") -> Path | None:
        """Archive shot directories (``media=False``) or only their reference/video files.

        Whole-shot archiving also clears the shots stage; media archiving keeps the proxy.
        The final film is always moved aside so the next run reassembles it.
        """
        paths: list[Path] = []
        folders = [self.shot_dir(idx) for idx in sorted({int(value) for value in indices})]
        self.check_pending_tasks(folders)
        for folder in folders:
            if media:
                paths.extend(path for pattern in MEDIA_FILES for path in folder.glob(pattern))
            else:
                paths.append(folder)
        paths.append(self.final_dir)
        stages = ("references", "video", "final") if media else ("shots", "references", "video", "final")
        moved = [path for path in paths if path.exists()]
        if not moved:
            return self.archive_paths([], label=label, stages=stages, stale=stages)
        return self.archive_paths(moved, label=label, stages=stages, stale=stages)

    def __str__(self) -> str:
        return str(self.root)


def _drop_stale(meta: dict, key: str) -> None:
    table = meta.get("stale")
    if not isinstance(table, dict):
        return
    table.pop(key, None)
    if not table:
        meta.pop("stale", None)


__all__ = ["ARTIFACTS", "Job", "MEDIA_FILES", "STAGES", "JobBusyError"]
