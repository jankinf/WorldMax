"""The video stage: proxy + reference in, a photoreal clip out, then the film.

The worker keeps the backbone loaded across clips — loading the checkpoint costs
minutes, and a long film has dozens of clips. Clips are rendered in order; the
local backend owns the GPU, so parallelism here buys nothing but memory pressure.
"""

from __future__ import annotations

from pathlib import Path
from typing import Callable

from core import ffmpeg, video
from core.config import DEFAULT_SHOT_SECONDS, FPS, Settings, check_video, shot_timing
from core.jsonutil import read_json, write_json

STAGE = "video"


class VideoWorker:
    """Renders clips one at a time, reusing the loaded backbone (local backend only)."""

    def __init__(self, settings: Settings, report: Callable[[str], None] = print):
        self.settings = settings
        self.report = report
        self.runner = None

    def __enter__(self) -> "VideoWorker":
        if self.settings.video_backend == "local":
            from core.backbone import H3
            self.report(f"[video] loading the backbone from {self.settings.model_root} "
                        f"(text on {self.settings.text_device}, generation on "
                        f"{self.settings.generation_device})")
            self.runner = H3(self.settings.text_device, self.settings.generation_device)
            self.runner.load(self.settings.model_root)
            self.report(f"[video] backbone ready: transformer on {self.runner.transformer_device}, "
                        f"text encoder on {self.runner.text_encoder_device}")
        return self

    def __exit__(self, *exc) -> None:
        if self.runner is not None:
            self.runner.close()
            self.runner = None

    def render(self, job, shot: dict, style: str = "", film_prompt: str = "") -> dict:
        """Render one shot's clip from its proxy and reference."""
        idx = shot["idx"]
        out = job.shot_dir(idx)
        proxy = out / "proxy.mp4"
        reference = out / "reference.png"
        clip = out / "video.mp4"
        if clip.is_file():
            self.report(f"[video] shot {idx:03d} kept")
            return read_json(out / "video.json") if (out / "video.json").is_file() else {"idx": idx}
        if not proxy.is_file():
            raise FileNotFoundError(f"shot {idx} has no proxy.mp4; run the shots stage first")
        if not reference.is_file():
            raise FileNotFoundError(f"shot {idx} has no reference.png; run the references stage first")

        prompt = prompt_for(shot, style, film_prompt)
        attempts = self.settings.clip_retries + 1
        last: Exception | None = None
        for attempt in range(1, attempts + 1):
            seed = self.settings.seed + attempt - 1  # a retry must not replay the same failure
            self.report(f"[video] shot {idx:03d}: rendering ({attempt}/{attempts}) via "
                        f"{self.settings.video_backend}, seed {seed}")
            try:
                result = video.generate(self.settings, proxy=proxy, reference=reference,
                                        prompt=prompt, output=clip, seed=seed, runner=self.runner)
            except video.RetryableError as exc:
                # A billed task is in flight or unrecoverable-but-alive: resuming it
                # costs nothing, so wait instead of paying for a new render.
                last = exc
                self.report(f"[video] shot {idx:03d}: {type(exc).__name__}: {exc}; resuming the "
                            f"same task (no new render)")
                continue
            except video.TaskFailedError as exc:
                # The provider itself reported the render failed; only here is a new
                # task justified, and the stale id must not be resumed.
                last = exc
                self.report(f"[video] shot {idx:03d}: the provider reported a failed render: {exc}")
                clip.with_suffix(".task.json").unlink(missing_ok=True)
                clip.unlink(missing_ok=True)
                continue
            except (RuntimeError, ValueError, TimeoutError) as exc:
                last = exc
                self.report(f"[video] shot {idx:03d}: {type(exc).__name__}: {exc}")
                clip.unlink(missing_ok=True)
                continue
            check_video(clip, frames=shot_timing(self.settings.shot_seconds).frames)  # length drift breaks the join
            record = {"idx": idx, "clip": str(clip), "backend": result.backend,
                      "degraded": result.degraded, "detail": result.detail,
                      "frames": shot_timing(self.settings.shot_seconds).frames, "fps": FPS,
                      "seconds": shot_timing(self.settings.shot_seconds).duration,
                      "prompt": prompt, "seed": seed, "attempts": attempt}
            write_json(out / "video.json", record)
            ffmpeg.contact_sheet(clip, out / "video_preview.png")
            self.report(f"[video] shot {idx:03d}: done ({result.backend}"
                        + (", degraded" if result.degraded else "") + ")")
            return record
        raise RuntimeError(f"shot {idx:03d} failed after {attempts} attempts: {last}")


SHOT_SIZE_NAMES = {"extreme_wide": "extreme wide", "wide": "wide", "full": "full",
                   "medium": "medium", "medium_close": "medium close", "close_up": "close-up",
                   "extreme_close_up": "extreme close-up", "over_the_shoulder": "over-the-shoulder"}
CAMERA_MOVE_NAMES = {"static": "static", "dolly_in": "dolly in", "dolly_out": "dolly out",
                     "pan": "pan", "tilt": "tilt", "track": "tracking", "arc": "arc",
                     "crane": "crane", "handheld": "handheld"}


def prompt_for(shot: dict, style: str = "", film_prompt: str = "") -> str:
    """The text the video model reads: the film's own description, this shot's grammar,
    then each two-second beat with its time codes, then sound and the fixed conditions."""
    lines: list[str] = []
    if film_prompt:
        lines.append(film_prompt.strip())
    if style:
        lines.append(f"Visual style: {style}")
    if shot.get("timeOfDay") or shot.get("locationState"):
        lines.append("Setting: " + "; ".join(p for p in (shot.get("timeOfDay"), shot.get("locationState")) if p))
    size = SHOT_SIZE_NAMES.get(shot.get("shotSize", ""), shot.get("shotSize", ""))
    move = CAMERA_MOVE_NAMES.get(shot.get("cameraMove", ""), shot.get("cameraMove", ""))
    grammar = f"Shot: {size}; camera: {move}"
    if shot.get("lens"):
        grammar += f"; {shot['lens']}mm"
    if shot.get("cameraNote"):
        grammar += f" — {shot['cameraNote']}"
    lines.append(grammar)
    beats = shot.get("beats") or []
    if beats:
        for beat in beats:
            text = f"{beat['t0']:.2f}-{beat['t1']:.2f}s: {beat['action']}"
            if beat.get("camera"):
                text += f" (camera: {beat['camera']})"
            lines.append(text)
    elif shot.get("motionDesc"):
        lines.append(shot["motionDesc"].strip())
    if shot.get("audioDesc"):
        lines.append(f"Audio: {shot['audioDesc']}")
    if shot.get("dialogue"):
        spoken = " ".join(f"{line['character']}: {line['line']}" for line in shot["dialogue"])
        lines.append(f"Dialogue: {spoken}")
    lines.append(
        "Follow the provided motion reference exactly for camera movement, subject motion, "
        "occlusion, timing and spatial layout. Use the provided image for appearance only: "
        "keep every person's face, hair and clothing identical to it for the whole clip.")
    return "\n".join(lines)


def run(settings: Settings, job, chain, shot_list, *, partial: bool = False,
        report: Callable[[str], None] = print) -> list[dict]:
    """Render every shot that has a proxy and a reference; fail if any is left without a clip.

    Clips already on disk are kept, so resuming after a failure renders only the
    missing ones — and a shot that failed once is retried on its own.
    ``partial`` is a ``--shots-limit`` run: shots past the limit were never
    staged, so they are skipped rather than counted as failures.
    """
    style = chain.script.get("stylePrompt", "")
    total = len(shot_list.shots)
    records, failed = [], []
    with VideoWorker(settings, report) as worker:
        for index, shot in enumerate(shot_list.shots, start=1):
            out = job.shot_dir(shot["idx"])
            job.progress(STAGE, index - 1, total, f"shot {shot['idx']:03d}: {index}/{total}")
            if not (out / "proxy.mp4").is_file():
                if partial:
                    report(f"[video] shot {shot['idx']:03d} was not staged (shots-limit); skipped")
                    continue
                report(f"[video] shot {shot['idx']:03d} has no proxy; skipped")
                failed.append(shot["idx"])
                continue
            if not (out / "reference.png").is_file():
                report(f"[video] shot {shot['idx']:03d} has no reference.png; skipped")
                failed.append(shot["idx"])
                continue
            try:
                records.append(worker.render(job, shot, style,
                                            getattr(shot_list, "film_prompt", "")))
            except Exception as exc:
                report(f"[video] shot {shot['idx']:03d} failed: {type(exc).__name__}: {exc}")
                failed.append(shot["idx"])
    job.progress(STAGE, total, total)
    if failed:
        raise RuntimeError(f"{len(failed)} shot(s) have no clip: {failed}; "
                           f"resume to render only these")
    job.mark(STAGE, done=len(records), total=total, backend=settings.video_backend,
             degraded=sum(bool(r.get("degraded")) for r in records))
    return records


def assemble(job, shot_list, *, partial: bool = False, report: Callable[[str], None] = print) -> Path:
    """Concatenate the clips in shot order into ``final/final.mp4``.

    ``partial`` joins the leading run of finished clips (a ``--shots-limit`` run);
    otherwise every shot must have its clip.
    """
    clips, missing = [], []
    for shot in shot_list.shots:
        clip = job.shot_dir(shot["idx"]) / "video.mp4"
        if not clip.is_file():
            if partial and clips and not missing:
                break
            missing.append(shot["idx"])
            continue
        clips.append(clip)
    if missing:
        raise FileNotFoundError(
            f"no clip for shot(s) {missing}; render them first (resume the job)")
    report(f"[final] joining {len(clips)} of {len(shot_list.shots)} clips")
    final = ffmpeg.concat(clips, job.final_video_path, report=report)
    ffmpeg.contact_sheet(final, job.final_dir / "final.png", count=8)
    timing = shot_timing(int((job.params or {}).get("shot_seconds") or DEFAULT_SHOT_SECONDS))
    job.mark("final", clips=len(clips), total=len(shot_list.shots), frames=len(clips) * timing.frames,
             seconds=round(len(clips) * timing.duration, 3), path=str(final))
    return final


__all__ = ["STAGE", "VideoWorker", "assemble", "prompt_for", "run"]
