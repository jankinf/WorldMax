"""Video gateway submission, polling and download recovery."""

from __future__ import annotations

import json
import time
from pathlib import Path

import httpx

from worldmax.core import ffmpeg
from worldmax.core.config import Settings, Timing, shot_timing
from worldmax.core.fingerprint import fingerprint
from worldmax.core.jsonutil import write_json
from worldmax.core.runlog import event
from .types import ClipResult, RetryableError, SubmissionError, TaskFailedError


def _upload(client: httpx.Client, path: Path, mime: str = "video/mp4") -> str:
    """Upload a local file and return the public URL the gateway hands back.

    The gateway expects URLs for both the proxy and the appearance sheets.
    """
    response = client.post(
        "/files",
        data={"purpose": "file-url", "format": "text"},
        files={"file": (path.name, path.read_bytes(), mime)},
    )
    if response.status_code >= 400:
        raise RuntimeError(
            f"upload of {path.name} failed with HTTP {response.status_code}: {response.text[:300]}"
        )
    url = (response.json() or {}).get("url")
    if not url:
        raise RuntimeError(f"upload of {path.name} returned no url: {response.text[:300]}")
    return url


def render(
    settings: Settings,
    proxy: Path,
    reference: Path,
    prompt: str,
    output: Path,
    timing: Timing | None = None,
    identity: list[Path] | None = None,
    anchor: Path | None = None,
) -> ClipResult:
    """Gateway backend. ``settings.video_reference`` picks the conditioning:

    ``"keyframes"`` sends the photoreal first frame (and tail when the reference
    stage drew one); any other value sends the proxy *video* as a reference clip,
    preserving the world's motion. The proxy is uploaded first because the gateway takes
    URLs, not inline bytes. Both ordered modes attach the predecessor frame the same
    way; the prompt says whether it is a strict opening-frame target or an appearance
    reference.
    """

    timing = timing or shot_timing(settings.shot_seconds)
    anchor = Path(anchor) if anchor and Path(anchor).is_file() else None
    base_url, api_key = settings.video_endpoint
    # connect retries fire before a task exists, so a flaky TLS handshake costs
    # nothing; a full task retry would pay for the clip again.
    with httpx.Client(
        base_url=base_url.rstrip("/"),
        headers={"Authorization": f"Bearer {api_key}"},
        timeout=httpx.Timeout(180.0, connect=60.0),
        transport=httpx.HTTPTransport(retries=4),
        trust_env=False,
    ) as client:
        motion = settings.video_reference != "keyframes"
        # Creating a task is what gets billed. Its id is written beside the output
        # *before* anything else can fail, so a crash, a poll timeout or an outer
        # retry resumes that task instead of paying for a second render.
        task_file = output.with_suffix(".task.json")
        tail = reference.with_name("reference_last.png")
        inputs = [reference]
        if motion:
            inputs.extend([proxy, *(identity or [])])
            if anchor:
                inputs.append(anchor)
        elif tail.is_file():
            inputs.append(tail)
        version = fingerprint(
            [
                base_url,
                settings.video_model,
                settings.video_reference,
                settings.video_resolution,
                timing.frames,
                prompt.strip(),
            ],
            inputs,
        )
        task_id, task_url = _resume_task(task_file, version)
        if task_url:
            event("task.download_resumed")
            url = task_url
        elif task_id:
            event("task.resumed")
            url = _poll(client, task_id, settings)
            _write_task(task_file, task_id, settings.video_model, output, version, url=url)
        else:
            payload = {
                "model": settings.video_model,
                "prompt": prompt.strip(),
                "duration": max(1, int(round(timing.duration))),
                "aspect_ratio": "16:9",
                "async": True,
            }
            if settings.video_resolution:
                payload["resolution"] = settings.video_resolution
            if motion:
                # Reference mode sends a proxy for motion and up to nine images
                # for appearance. Uploading media keeps the JSON body small.
                # The order is exactly the order the prompt numbers its pictures: the
                # anchor first (when the scheduler supplied one), then the shot's own first
                # frame, then the appearance sheets. Any other order makes the prompt name
                # one picture while the model looks at another.
                images = (
                    ([anchor] if anchor is not None else [])
                    + [Path(reference)]
                    + [Path(p) for p in (identity or [])]
                )
                payload["images"] = [_upload(client, path, "image/png") for path in images]
                payload["video"] = [_upload(client, Path(proxy))]
            else:
                payload["image"] = _upload(client, Path(reference), "image/png")
                if tail.is_file():
                    payload["image_tail"] = _upload(client, tail, "image/png")
            # Persist intent before sending: a timeout, crash or invalid response may
            # leave a billed job on the gateway even if we never receive its ID.
            write_json(
                task_file, {"state": "unconfirmed", "model": settings.video_model, "inputVersion": version}
            )
            event("task.submitting")
            try:
                response = client.post("/videos/generations", json=payload)
            except httpx.HTTPError as exc:
                raise _uncertain(task_file) from exc
            if response.status_code in {400, 401, 403, 404, 405, 413, 415, 422, 429}:
                task_file.unlink()
                event("task.rejected", http_status=response.status_code)
                hint = "Check model permissions and request options."
                if "first_frame cannot be combined" in response.text:
                    hint = "Choose a video-reference model or set WORLDMAX_VIDEO_REFERENCE=keyframes."
                raise SubmissionError(f"Video request rejected (HTTP {response.status_code}). {hint}")
            if not response.is_success:
                raise _uncertain(task_file)
            try:
                created = response.json()
            except ValueError as exc:
                raise _uncertain(task_file) from exc
            task_id = (created.get("task_id") or created.get("id")) if isinstance(created, dict) else None
            if not _valid_id(task_id):
                raise _uncertain(task_file)
            task_id = str(task_id)
            _write_task(task_file, task_id, settings.video_model, output, version)
            event("task.created")
            url = _poll(client, task_id, settings)
            _write_task(task_file, task_id, settings.video_model, output, version, url=url)

    with httpx.Client(timeout=600.0, follow_redirects=True) as client:
        download = client.get(url)
        download.raise_for_status()
        temporary = output.with_suffix(".download.mp4")
        temporary.write_bytes(download.content)
    try:
        ffmpeg.uniform(temporary, output, frames=timing.frames)  # exactly the shot length
    finally:
        temporary.unlink(missing_ok=True)
    task_file.unlink(missing_ok=True)
    detail = (
        f"reference-video conditioned ({settings.video_model}); the proxy clip carries the motion"
        if motion
        else "keyframe-conditioned: proxy motion was not used"
    )
    return ClipResult(output, "api", degraded=not motion, detail=detail)


def _valid_id(value) -> bool:
    return isinstance(value, (str, int)) and not isinstance(value, bool) and bool(str(value).strip())


def _uncertain(task_file: Path) -> SubmissionError:
    event("task.unconfirmed")
    return SubmissionError(
        f"Video submission unconfirmed ({task_file}). Check the gateway task history before "
        "retrying. Recover the task_id or confirm no task was created. See docs/gateway.md."
    )


def _resume_task(task_file: Path, version: str) -> tuple[str | None, str | None]:
    """``(task_id, url)`` from a previous run: the url if the render already finished."""
    if not task_file.is_file():
        return None, None
    try:
        record = json.loads(task_file.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise SubmissionError(f"Cannot read {task_file.name}. Refusing to create a duplicate task.") from exc
    if not isinstance(record, dict) or not _valid_id(record.get("task_id")):
        raise _uncertain(task_file)
    if record.get("inputVersion", version) != version:
        raise SubmissionError(
            "Video task inputs changed. Restore the original inputs or check the gateway task history. "
            "No new request was submitted."
        )
    return str(record["task_id"]), record.get("url")


def _write_task(
    task_file: Path, task_id: str, model: str, output: Path, version: str, *, url: str | None = None
) -> None:
    record = {"task_id": task_id, "model": model, "output": str(output), "inputVersion": version}
    if url:
        record["url"] = url
    write_json(task_file, record)


def _poll(
    client: httpx.Client, task_id: str, settings: Settings, *, interval: float = 5.0, attempts: int = 720
) -> str:
    """Wait for one billed task. Network trouble is retried here and costs nothing;
    only ``task_status == failed`` may end the wait with an error, which is the one
    case where the caller is allowed to create a new task."""
    last_status = None
    network_errors = 0
    for attempt in range(attempts):
        if attempt:
            time.sleep(interval)
        try:
            response = client.get(f"/videos/{task_id}")
        except httpx.HTTPError as exc:  # timeout, TLS handshake, connection reset
            network_errors += 1
            if network_errors > 30:
                raise RetryableError(
                    f"task {task_id}: {network_errors} consecutive poll failures "
                    f"({type(exc).__name__}); the task is still billed and is "
                    f"resumed from its .task.json"
                ) from exc
            event("task.poll_retry", error=type(exc).__name__, attempt=attempt + 1)
            continue
        if response.status_code >= 500:
            event("task.poll_retry", http_status=response.status_code, attempt=attempt + 1)
            network_errors += 1
            continue
        if response.status_code >= 400:
            raise RuntimeError(f"video poll failed with HTTP {response.status_code}: {response.text[:300]}")
        network_errors = 0
        body = response.json()
        last_status = body.get("task_status") or body.get("status")
        if last_status in ("succeed", "succeeded", "completed"):
            results = body.get("video_result") or []
            url = results[0].get("url") if results else body.get("url")
            if not url:
                raise RuntimeError(f"task {task_id} succeeded without a video url")
            event("task.succeeded")
            return url
        if last_status == "failed":
            event("task.failed")
            raise TaskFailedError(f"task {task_id} failed: {str(body)[:400]}")
    raise RetryableError(
        f"task {task_id} did not finish within the poll window; last status "
        f"{last_status}; it is still billed and is resumed from its .task.json"
    )
