"""The storyboard agent: screenplay in, a shot list with two-second beats out.

The world does not exist yet when this runs: the shot list describes places by
name and positions in prose, and the world coder builds the world from it.
"""

from __future__ import annotations

from typing import Callable

from worldmax.core.runlog import event
from worldmax.core.config import Settings
from worldmax.core.jsonutil import read_json, write_json
from worldmax.backends.llm import chat_json

from .models import ShotList, validate
from .prompts import messages, repair

STAGE = "storyboard"


def plan(
    settings: Settings,
    chain,
    screenplay,
    *,
    target_shots: int,
    shot_seconds: int,
    report: Callable[[str], None] = print,
) -> ShotList:
    beats = len(chain.plots)
    if target_shots < beats:
        raise ValueError(f"{beats} beats need at least {beats} shots; got target_shots={target_shots}")
    tolerance = max(2, target_shots // 5)

    def accept(payload: dict) -> ShotList:
        shots = validate(payload, chain, shot_seconds)
        if abs(shots.count - target_shots) > tolerance:
            raise ValueError(f"{shots.count} shots; the target is {target_shots} (±{tolerance})")
        return shots

    report(
        f"[storyboard] planning ~{target_shots} shots of {shot_seconds}s "
        f"for {beats} beats with {settings.text_model}"
    )
    return chat_json(
        settings,
        messages(chain, screenplay, target_shots=target_shots, shot_seconds=shot_seconds),
        accept,
        attempts=3,
        repair=repair,
        on_attempt=lambda attempt, note: report(f"[storyboard] {note}"),
    )


def run(
    job,
    chain,
    screenplay,
    *,
    target_shots: int = 16,
    settings: Settings | None = None,
    report: Callable[[str], None] = print,
) -> ShotList:
    settings = settings or Settings.load()
    shot_seconds = int(settings.shot_seconds)
    if job.shots_path.is_file():
        # Reuse the plan, but mark the stage: a crash between writing the file and
        # marking it must not leave the stage looking unfinished forever.
        shots = ShotList.from_dict(read_json(job.shots_path))
        event("storyboard.reused")
        report(f"[storyboard] kept: {job.shots_path}")
        job.mark(STAGE, shots=shots.count, seconds=round(shots.seconds, 3), target=target_shots, kept=True)
        return shots
    shots = plan(
        settings, chain, screenplay, target_shots=target_shots, shot_seconds=shot_seconds, report=report
    )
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
