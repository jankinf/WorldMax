"""MiniMax-H3 ref2va over an SGLang ``/v1/videos`` service.

The gateway backend speaks ``/videos/generations`` with uploaded URLs; a local
checkpoint backend loads the model into this process. A served H3 is neither: it
has its own task id, its own ``conditions`` contract and its own content endpoint,
but it does not need a GPU in the WorldMax process.

The H3 service resolves each condition's ``uri`` at the model boundary. Besides
an absolute path on the server, it accepts ``data:``/``base64://`` and HTTP(S)
URIs and materializes them before encoding. That is what lets this backend run on
a laptop against a remote GPU node: the proxy clip and every appearance image go
inline in the request as base64, so no upload endpoint, shared filesystem or
reverse connection is needed. ``WORLDMAX_H3_MEDIA=path`` switches to absolute
paths for a WorldMax that runs on the same host as the service.

A shot is ``timing.windows`` model passes, as with the checkpoint backend. Each
window gets its own slice of the proxy, its own prompt and the real last frame of
the window before it. Every window is a separately billed service task with its
own task file, so a failed window resumes its existing task and finished windows
are never paid for twice.
"""

from __future__ import annotations

import base64
import json
import time
from pathlib import Path

import httpx

from worldmax.core import ffmpeg
from worldmax.core.config import CLIP_FRAMES, CLIP_SECONDS, Settings, check_video, shot_timing
from worldmax.core.fingerprint import fingerprint
from worldmax.core.jsonutil import write_json
from worldmax.core.runlog import event
from .types import ClipResult, RetryableError, SubmissionError, TaskFailedError

MIME = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".mp4": "video/mp4",
    ".mov": "video/quicktime",
}
POLL_INTERVAL = 5.0
POLL_ATTEMPTS = 720
REJECTED = {400, 401, 403, 404, 405, 413, 415, 422, 429}


def _uri(path: Path, media: str) -> str:
    """A condition URI the H3 service can localize: inline base64 or a local path."""
    path = Path(path)
    if media == "path":
        return str(path.resolve())
    mime = MIME.get(path.suffix.lower(), "image/png")
    return f"data:{mime};base64," + base64.b64encode(path.read_bytes()).decode("ascii")


def _condition(kind: str, uri: str) -> dict:
    return {"type": kind, "uri": uri, "role": "reference"}


def _valid_id(value) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _uncertain(task_file: Path) -> SubmissionError:
    event("task.unconfirmed")
    return SubmissionError(
        f"H3 submission unconfirmed ({task_file}). Check the service task history before "
        "retrying. Recover the video id or confirm no task was created."
    )


def _resume(task_file: Path, version: str) -> str | None:
    """The id of an in-flight task, or ``None`` when no task was submitted yet."""
    if not task_file.is_file():
        return None
    try:
        record = json.loads(task_file.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise SubmissionError(f"Cannot read {task_file.name}. Refusing to create a duplicate task.") from exc
    if not isinstance(record, dict):
        raise _uncertain(task_file)
    if record.get("inputVersion") != version:
        raise SubmissionError(
            "H3 task inputs changed. Restore the original inputs or check the service task "
            "history. No new request was submitted."
        )
    if not _valid_id(record.get("id")):
        raise _uncertain(task_file)
    event("task.resumed")
    return record["id"]


def _write_task(task_file: Path, vid: str, version: str) -> None:
    write_json(task_file, {"id": vid, "inputVersion": version})


def _submit(client: httpx.Client, payload: dict, task_file: Path, version: str) -> str:
    vid = _resume(task_file, version)
    if vid:
        return vid
    # Persist intent first: a timeout or invalid response may leave a billed task
    # on the service even though this process never saw its id.
    write_json(task_file, {"state": "unconfirmed", "inputVersion": version})
    event("task.submitting")
    try:
        response = client.post("/v1/videos", json=payload)
    except httpx.HTTPError as exc:
        raise _uncertain(task_file) from exc
    if response.status_code in REJECTED:
        task_file.unlink()
        event("task.rejected", http_status=response.status_code)
        raise SubmissionError(
            f"H3 request rejected (HTTP {response.status_code}): "
            f"{response.text[:300]}. Check the model path, conditions and target."
        )
    if not response.is_success:
        raise _uncertain(task_file)
    try:
        created = response.json()
    except ValueError as exc:
        raise _uncertain(task_file) from exc
    vid = created.get("id") if isinstance(created, dict) else None
    if not isinstance(vid, str) or not vid.strip():
        raise _uncertain(task_file)
    _write_task(task_file, vid, version)
    event("task.created")
    return vid


def _poll(client: httpx.Client, vid: str, task_file: Path) -> None:
    """Wait for one billed task. Only a provider-reported failure allows a new one."""
    network_errors = 0
    last = None
    for attempt in range(POLL_ATTEMPTS):
        if attempt:
            time.sleep(POLL_INTERVAL)
        try:
            response = client.get(f"/v1/videos/{vid}")
        except httpx.HTTPError as exc:
            network_errors += 1
            if network_errors > 30:
                raise RetryableError(
                    f"task {vid}: {network_errors} consecutive poll failures "
                    f"({type(exc).__name__}); the task is still billed"
                ) from exc
            event("task.poll_retry", error=type(exc).__name__, attempt=attempt + 1)
            continue
        if response.status_code >= 500:
            event("task.poll_retry", http_status=response.status_code, attempt=attempt + 1)
            network_errors += 1
            continue
        if response.status_code >= 400:
            raise RuntimeError(f"H3 poll failed with HTTP {response.status_code}: {response.text[:300]}")
        network_errors = 0
        body = response.json()
        if not isinstance(body, dict):
            raise RuntimeError(f"H3 poll returned {type(body).__name__}, expected an object")
        last = body.get("status")
        if last == "completed":
            event("task.succeeded")
            return
        if last in ("failed", "cancelled"):
            event("task.failed")
            task_file.unlink(missing_ok=True)
            raise TaskFailedError(f"task {vid} ended with {last}: {body.get('error')}")
    raise RetryableError(
        f"task {vid} did not finish within the poll window; last status {last}; "
        "it is still billed and is resumed from its task file"
    )


def _download(client: httpx.Client, vid: str, output: Path) -> None:
    """The service returns a JSON placeholder while a clip is still being written."""
    try:
        response = client.get(f"/v1/videos/{vid}/content")
        response.raise_for_status()
    except httpx.HTTPError as exc:
        raise RetryableError(f"cannot download task {vid} yet; it is still billed") from exc
    data = response.content
    if len(data) < 5000 or b"ftyp" not in data[:16]:
        raise RuntimeError(f"H3 returned {len(data)} bytes, not an mp4, for task {vid}")
    output.write_bytes(data)


def _render_window(
    client: httpx.Client,
    settings: Settings,
    *,
    text: str,
    seed: int,
    proxy_window: Path,
    images: list[Path],
    scratch: Path,
    window: int,
) -> Path:
    """Submit one window, wait for it, and bring its clip onto the render contract."""
    task_file = scratch / f"clip_{window}.task.json"
    version = fingerprint(
        [settings.h3_endpoint, settings.h3_model, settings.h3_media, settings.h3_steps, seed, text.strip()],
        [proxy_window, *images],
    )
    part = scratch / f"clip_{window}.mp4"
    receipt = part.with_suffix(".complete.json")
    if receipt.exists():
        try:
            completed = json.loads(receipt.read_text(encoding="utf-8"))
        except (ValueError, OSError) as exc:
            raise SubmissionError("Unreadable H3 window record. Check the service history.") from exc
        if completed != {"inputVersion": version} or not _usable(part):
            raise SubmissionError("H3 window or inputs changed. Review and rebuild the shot explicitly.")
        if task_file.exists():
            _resume(task_file, version)
            task_file.unlink()
        event("clip.window_reused", window=window)
        return part
    if part.exists() and not task_file.exists():
        raise SubmissionError("Missing H3 window record. Review and rebuild the shot explicitly.")
    conditions = [_condition("image", _uri(path, settings.h3_media)) for path in images]
    conditions.append(_condition("video", _uri(proxy_window, settings.h3_media)))
    payload = {
        "model": settings.h3_model,
        "task": "ref2va",
        "prompt": text.strip(),
        "seed": seed,
        "num_inference_steps": settings.h3_steps,
        "quality": "lossless",
        "output_quality": "default",
        "target": {"short_edge": 768, "aspect_ratio": "16:9", "duration_seconds": CLIP_SECONDS},
        "conditions": conditions,
    }
    vid = _submit(client, payload, task_file, version)
    _poll(client, vid, task_file)
    raw = scratch / f"raw_{window}.mp4"
    _download(client, vid, raw)
    # H3 aligns to a 17n+5 frame boundary (124 for a 121-frame window). Cut the
    # excess and normalise to 960x544/24fps with an audio stream, so the join and
    # check_video see exactly one window.
    ffmpeg.uniform(raw, part, frames=CLIP_FRAMES)
    write_json(receipt, {"inputVersion": version})
    task_file.unlink(missing_ok=True)
    return part


def _usable(part: Path) -> bool:
    if not part.is_file():
        return False
    try:
        check_video(part, frames=CLIP_FRAMES)
    except (ValueError, OSError):
        return False
    return True


def render(
    settings: Settings,
    proxy: Path,
    reference: Path,
    prompt: str,
    output: Path,
    seed: int | None = None,
    timing=None,
    window_prompts: list[str] | None = None,
    identity: list[Path] | None = None,
    anchor: Path | None = None,
) -> ClipResult:
    """Render the shot as ``timing.windows`` H3 tasks in order.

    ``images`` follows the picture numbering in ``prompt_for``: the predecessor's
    generated last frame first (when ordered), then this shot's own first frame,
    then the appearance sheets. The proxy window is a separate video condition;
    the prompt names the pictures, so their order must not drift from it.
    """
    timing = timing or shot_timing(settings.shot_seconds)
    if not settings.h3_model:
        raise ValueError("WORLDMAX_H3_MODEL is required for the h3 video backend")
    if not 1 <= settings.h3_steps <= 50:
        raise ValueError("WORLDMAX_H3_STEPS must be in [1, 50]")
    seed = settings.seed if seed is None else seed
    anchor = Path(anchor) if anchor and Path(anchor).is_file() else None
    evidence = [Path(path) for path in (identity or []) if Path(path).is_file()]
    start_reference = anchor or Path(reference)
    scratch = output.with_suffix(".h3windows")
    scratch.mkdir(exist_ok=True)
    expected = {f"clip_{i}.task.json" for i in range(timing.windows)}
    if any(t.name not in expected for t in scratch.glob("*.task.json")):
        raise SubmissionError(
            "H3 window count changed with a pending task. Restore the original shot length."
        )
    finished = False
    try:
        parts: list[Path] = []
        with httpx.Client(
            base_url=settings.h3_endpoint,
            timeout=httpx.Timeout(180.0, connect=60.0),
            transport=httpx.HTTPTransport(retries=4),
            trust_env=False,
        ) as client:
            for window in range(timing.windows):
                # Window 0 starts from the anchor when the scheduler ordered the
                # cut; later windows start from the real last frame of the one
                # before. The own-first-frame reference appears again only when
                # the windowed prompt's legend numbers it as Picture 2.
                images = [start_reference] + ([Path(reference)] if anchor else []) + evidence
                text = prompt
                if window_prompts and window < len(window_prompts):
                    text = window_prompts[window]
                proxy_window = ffmpeg.slice_frames(
                    proxy, scratch / f"proxy_{window}.mp4", window * CLIP_FRAMES, CLIP_FRAMES
                )
                check_video(proxy_window, frames=CLIP_FRAMES)
                part = _render_window(
                    client,
                    settings,
                    text=text,
                    seed=seed + window,
                    proxy_window=proxy_window,
                    images=images,
                    scratch=scratch,
                    window=window,
                )
                parts.append(part)
                start_reference = ffmpeg.last_frame(part, scratch / f"last_{window}.png")
                if not start_reference.is_file():
                    raise RuntimeError(f"window {window} produced no last frame for {output}")
        if timing.windows == 1:
            parts[0].replace(output)
        else:
            ffmpeg.concat(parts, output)
        check_video(output, frames=timing.frames)
        finished = True
    finally:
        # A failed window leaves billed tasks on the service. Keep the scratch
        # directory (task files and finished windows) so the next attempt resumes
        # them instead of paying again; only a completed shot can be cleaned.
        if finished:
            for leftover in scratch.glob("*"):
                leftover.unlink(missing_ok=True)
            scratch.rmdir()
    return ClipResult(
        output,
        "h3",
        degraded=False,
        detail=f"H3 ref2va via {settings.h3_endpoint}, {timing.windows} window(s), "
        f"{settings.h3_steps} steps, {settings.h3_media} media",
    )
