"""The storyboard agent: screenplay + the world's map in, a fixed-length shot list out."""

from __future__ import annotations

from typing import Callable

from core.config import Settings
from core.jsonutil import read_json, write_json
from core.llm import chat_json

from .models import ShotList, validate
from .prompts import messages, repair

STAGE = "storyboard"


def plan(settings: Settings, chain, screenplay, world: dict, *, target_shots: int,
         report: Callable[[str], None] = print) -> ShotList:
    beats = len(chain.plots)
    if target_shots < beats:
        raise ValueError(f"{beats} beats need at least {beats} shots; got target_shots={target_shots}")
    tolerance = max(2, target_shots // 5)

    def accept(payload: dict) -> ShotList:
        shots = validate(payload, chain, world)
        if abs(shots.count - target_shots) > tolerance:
            raise ValueError(f"{shots.count} shots; the target is {target_shots} (±{tolerance})")
        return shots

    report(f"[storyboard] planning ~{target_shots} shots for {beats} beats with {settings.text_model}")
    return chat_json(settings, messages(chain, screenplay, world, target_shots=target_shots), accept,
                     attempts=3, repair=repair,
                     on_attempt=lambda attempt, note: report(f"[storyboard] {note}"))


def run(job, chain, screenplay, world: dict, *, target_shots: int = 16, settings: Settings | None = None,
        report: Callable[[str], None] = print) -> ShotList:
    if job.shots_path.is_file():
        # Reuse the plan, but mark the stage: a crash between writing the file and
        # marking it must not leave the stage looking unfinished forever.
        shots = ShotList.from_dict(read_json(job.shots_path))
        report(f"[storyboard] kept: {job.shots_path}")
        job.mark(STAGE, shots=shots.count, seconds=round(shots.seconds, 3),
                 target=target_shots, kept=True)
        return shots
    settings = settings or Settings.load()
    shots = plan(settings, chain, screenplay, world, target_shots=target_shots, report=report)
    write_json(job.shots_path, shots.to_dict())
    for warning in shots.warnings:
        report(f"[storyboard] note: {warning}")
    job.mark(STAGE, shots=shots.count, seconds=round(shots.seconds, 3), target=target_shots)
    report(f"[storyboard] {shots.count} shots, {shots.seconds:.1f}s -> {job.shots_path}")
    return shots


def load(job) -> ShotList:
    if not job.shots_path.is_file():
        raise FileNotFoundError(f"{job.shots_path} is missing; run the storyboard stage first")
    return ShotList.from_dict(read_json(job.shots_path))


__all__ = ["STAGE", "load", "plan", "run"]
