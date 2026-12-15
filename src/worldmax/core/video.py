# Local H3 inference adapts CodeVideoModel's cvm/video.py (Apache-2.0).
# WorldMax modified it to render consecutive windows and added the gateway backend.

"""Video client with gateway and local backends.

``api`` is the default. It sends the proxy clip and reference images to a
compatible gateway. The optional keyframe mode sends the first frame and,
when available, the last frame. That mode is recorded as ``degraded`` because
it omits the proxy's motion.

``local`` runs the MiniMax-H3 ref2va checkpoint on a local GPU. It encodes the
proxy clip and reference images for the model.

Both write an H.264/yuv420p clip at the render contract and return
:class:`ClipResult`.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from pathlib import Path

import httpx

from .fingerprint import fingerprint
from .jsonutil import write_json
from .runlog import event

from .config import (CLIP_FRAMES, KEEP_STEPS, STEPS, Settings, check_video,
                     shot_timing)

# Resolution of the appearance-only references (the library images) sent beside the
# boundary frame. The checkpoint default is 2048 for a single reference; several at
# that size exhaust the card during VAE encoding.
IDENTITY_SHORT_EDGE = 1024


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


def generate(settings: Settings, *, proxy: Path, reference: Path, prompt: str,
             output: Path, seed: int | None = None, keep_steps: int | None = None,
             runner=None, window_prompts: list[str] | None = None,
             identity: list[Path] | None = None, anchor: Path | None = None) -> ClipResult:
    """Render one clip. ``proxy`` is the world's own render; ``reference`` is its first frame.

    ``runner`` is an already-loaded :class:`worldmax.core.backbone.H3`; pass one when
    rendering a film, so the checkpoint is loaded once instead of per clip.

    ``window_prompts`` is one prompt per model window. A shot longer than one
    window is rendered window by window, and each window must be told only what
    happens inside it: the whole-shot prompt lists every beat with absolute times,
    so handing it to the second window tells the model to perform the opening
    again. When omitted, ``prompt`` is used for every window.

    ``identity`` is the appearance evidence the reference was painted from (the
    library images). The local backend gives every window these images as well as its
    own boundary frame, so a later window never derives identity from generated
    pixels alone.

    ``anchor`` is the **generated last frame of the shot before this one**, passed when
    the two shots are ordered. Both ordered modes attach it as an extra reference
    image; the prompt alone says whether it is a strict opening-frame target or an
    appearance reference. The camera and blocking still come from this shot's own
    proxy, so a cut between viewpoints still cuts.
    """
    for path, label in ((proxy, "proxy clip"), (reference, "reference image")):
        if not Path(path).is_file():
            raise FileNotFoundError(f"the {label} is missing: {path}")
    if not prompt or not prompt.strip():
        raise ValueError("the video prompt must not be empty")
    output = Path(output)
    if output.exists():
        raise FileExistsError(f"refusing to overwrite a rendered clip: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    timing = shot_timing(settings.shot_seconds)
    check_video(proxy, frames=timing.frames)  # the whole shot, not one model pass

    if settings.video_backend == "local":
        return _local(settings, proxy, reference, prompt, output, seed, keep_steps, runner, timing,
                      window_prompts=window_prompts, identity=list(identity or []), anchor=anchor)
    if runner is not None:
        raise ValueError("a loaded runner only makes sense with the local backend")
    return _api(settings, proxy, reference, prompt, output, timing,
                identity=list(identity or []), anchor=anchor)


# --------------------------------------------------------------------------- local backbone


def _local(settings: Settings, proxy: Path, reference: Path, prompt: str, output: Path,
           seed: int | None, keep_steps: int | None, runner=None, timing=None,
           window_prompts: list[str] | None = None,
           identity: list[Path] | None = None,
           anchor: Path | None = None) -> ClipResult:
    """Render the shot as ``timing.windows`` model passes in a row.

    The model was trained on ``CLIP_FRAMES`` frames, so a longer shot is rendered
    window by window: each window gets its own slice of the proxy, window 0 starts
    from the reference image (or the predecessor's last frame when the scheduler
    supplied one), and every later window starts from the *real* last frame of the
    window before it — which keeps the joins invisible.

    ``identity`` is the shot's appearance evidence — the library images the reference
    was painted from. Every window receives them alongside its boundary frame, so a
    later window never has to carry identity on generated pixels alone. Without them
    the second window of a shot reads its own predecessor's output as the only source
    of what the people and the place look like, and drifts.
    """
    if not settings.model_root.is_dir():
        raise FileNotFoundError(
            f"MiniMax-H3 checkpoint not found at {settings.model_root}. Download it "
            f"(see CodeVideoModel/download_h3.py) or set WORLDMAX_MODEL_ROOT, or run "
            f"with --video-backend api."
        )
    steps = settings.keep_steps if keep_steps is None else int(keep_steps)
    if not 0 <= steps <= STEPS:
        raise ValueError(f"keep_steps must be in [0, {STEPS}]")

    from . import ffmpeg
    from .backbone import H3

    owned = runner is None
    runner = runner or H3(settings.text_device, settings.generation_device)
    scratch = output.with_suffix(".windows")
    scratch.mkdir(exist_ok=True)
    try:
        if owned:
            runner.load(settings.model_root)
        parts = []
        # The first window starts from the anchor (the previous shot's generated last
        # frame) when the scheduler handed one over, so a continuous action continues
        # from the pixels the audience just saw rather than from a repainted still.
        # Both ordered modes attach it the same way; only the prompt states the role.
        start_reference = Path(anchor) if anchor and Path(anchor).is_file() else reference
        evidence = [Path(path) for path in (identity or []) if Path(path).is_file()]
        if start_reference != reference:
            # The prompt numbers the anchor first and this shot's own first frame second,
            # so the model has to receive both, in that order. Without this the second
            # picture in the legend is a sheet.
            evidence = [Path(reference)] + evidence
        for window in range(timing.windows):
            proxy_window = ffmpeg.slice_frames(
                proxy, scratch / f"proxy_{window}.mp4", window * CLIP_FRAMES, CLIP_FRAMES)
            check_video(proxy_window, frames=CLIP_FRAMES)
            part = scratch / f"clip_{window}.mp4"
            text = prompt
            if window_prompts and window < len(window_prompts):
                text = window_prompts[window]
            _render_window(settings, runner, proxy_window, start_reference, text, part,
                           seed=(seed or settings.seed) + window, keep_steps=steps,
                           identity=evidence)
            parts.append(part)
            # The next window continues from where this one actually ended. A
            # missing frame here is fatal: continuing from the shot's opening
            # reference instead would replay the whole window.
            start_reference = ffmpeg.last_frame(part, scratch / f"last_{window}.png")
            if not start_reference.is_file():
                raise RuntimeError(f"window {window} produced no last frame for {output}")
        if timing.windows == 1:
            ffmpeg.uniform(parts[0], output)
        else:
            ffmpeg.concat(parts, output)
        check_video(output, frames=timing.frames)  # the joined shot, not the default length
    finally:
        if owned:
            runner.close()
        for leftover in scratch.glob("*"):
            leftover.unlink(missing_ok=True)
        scratch.rmdir()
    return ClipResult(output, "local", degraded=False,
                      detail=f"proxy-conditioned R2V, {timing.windows} window(s), keep_steps={steps}")


def _render_window(settings: Settings, runner, proxy: Path, reference: Path, prompt: str,
                   output: Path, *, seed: int, keep_steps: int,
                   identity: list[Path] | None = None) -> None:
    import torch

    from .backbone import advance, patchify, stream_seed, unpatchify
    from . import ffmpeg

    temporary = output.with_suffix(".partial.mp4")
    try:
        with torch.inference_mode():
            g = runner.generation
            ref_video, video_latent = runner.proxy(proxy)
            ref_image, image_latent = runner.image(reference)
            # The boundary frame carries composition; the library images carry who and
            # what is in it. Both go to the model, numbered in the prompt as
            # <Picture 1..n>: with only the boundary frame, a window can only read
            # appearance off its predecessor's generated pixels and drifts.
            refs, latents, rows = [ref_image], [image_latent], []
            image_rows = runner.reference_rows(
                image_latent, stream_seed(seed, "target_first_frame_condition_noise", -20))
            rows.append(image_rows)
            for index, path in enumerate(identity or []):
                # Appearance-only evidence: half the boundary frame's edge is enough to
                # carry a face and a garment, and several references at full resolution
                # overflow the card before denoising even starts.
                extra_image, extra_latent = runner.image(path, short_edge=IDENTITY_SHORT_EDGE)
                refs.append(extra_image)
                latents.append(extra_latent)
                rows.append(runner.reference_rows(
                    extra_latent, stream_seed(seed, f"identity_condition_noise_{index}")))
            shape = video_latent.shape
            geometry = runner.geometry(shape)
            video_rows = runner.reference_rows(video_latent, stream_seed(seed, "ref2va_condition_noise"))
            text = prompt.rstrip() + "\n\n" + runner.style_reference()
            base = runner.condition(text, refs, latents, torch.cat(rows), geometry)
            full = runner.condition(text, refs + [ref_video], latents + [video_latent],
                                    torch.cat(rows + [video_rows]), geometry)
            for scheduler, shift in ((g.scheduler, 12), (g.audio_scheduler, 3)):
                scheduler.set_timesteps(STEPS + 1, device=runner.device)
                if len(scheduler.timesteps) != STEPS or scheduler.shift != shift:
                    raise ValueError("expected the native H3 20-update schedule with shifts 12/3")
            # Free the text tower only when it shares the generation GPU; on two
            # GPUs it is needed again by the next window's conditioning.
            if runner.text_device == runner.device:
                runner.release_text_encoder()

            rng = torch.Generator(device="cpu").manual_seed(stream_seed(seed, "sdedit_base_noise"))
            video = torch.randn(shape, generator=rng, dtype=torch.float32).to(runner.device)
            audio = torch.randn((runner.audio_frames * g.audio_channels, g.audio_latent_channels),
                                generator=rng, dtype=torch.float32).to(runner.device)
            video = patchify(video, g.patch_size)
            for i in range(STEPS):
                condition = full if i < keep_steps else base
                tv, ta = g.scheduler.timesteps[i], g.audio_scheduler.timesteps[i]
                vp, ap = runner.predict(condition, video, audio, float(tv), float(ta))
                video = advance(video, vp, tv, g.scheduler.sigmas[i], g.scheduler.sigmas[i + 1])
                audio = advance(audio, ap, ta, g.audio_scheduler.sigmas[i], g.audio_scheduler.sigmas[i + 1])
            frames, sound = runner.decode(unpatchify(video, shape, g.patch_size), audio)
            runner.encode(frames, sound, temporary)
            # H3 emits a few frames past the training window (124 for a 121-frame ask), so a
            # strict length check here would discard every clip. Cut the excess frames off.
            stream = next(s for s in ffmpeg.probe(temporary)["streams"] if s["codec_type"] == "video")
            got = int(stream.get("nb_frames") or 0)
            if got and got < CLIP_FRAMES:
                raise ValueError(f"H3 produced {got} frames, fewer than the {CLIP_FRAMES} required")
            if got and got != CLIP_FRAMES:
                ffmpeg.keep_frames(temporary, output, CLIP_FRAMES)
                temporary.unlink(missing_ok=True)
            else:
                temporary.replace(output)
            check_video(output, frames=CLIP_FRAMES)
    finally:
        temporary.unlink(missing_ok=True)


# --------------------------------------------------------------------------- gateway


def _upload(client: httpx.Client, path: Path, mime: str = "video/mp4") -> str:
    """Upload a local file and return the public URL the gateway hands back.

    The gateway expects URLs for both the proxy and the appearance sheets.
    """
    response = client.post("/files", data={"purpose": "file-url", "format": "text"},
                           files={"file": (path.name, path.read_bytes(), mime)})
    if response.status_code >= 400:
        raise RuntimeError(f"upload of {path.name} failed with HTTP {response.status_code}: "
                           f"{response.text[:300]}")
    url = (response.json() or {}).get("url")
    if not url:
        raise RuntimeError(f"upload of {path.name} returned no url: {response.text[:300]}")
    return url


def _api(settings: Settings, proxy: Path, reference: Path, prompt: str, output: Path,
         timing=None, identity: list[Path] | None = None,
         anchor: Path | None = None) -> ClipResult:
    """Gateway backend. ``settings.video_reference`` picks the conditioning:

    ``"keyframes"`` sends the photoreal first frame (and tail when the reference
    stage drew one); any other value sends the proxy *video* as a reference clip,
    preserving the world's motion. The proxy is uploaded first because the gateway takes
    URLs, not inline bytes. Both ordered modes attach the predecessor frame the same
    way; the prompt says whether it is a strict opening-frame target or an appearance
    reference.
    """
    from . import ffmpeg

    anchor = Path(anchor) if anchor and Path(anchor).is_file() else None
    base_url, api_key = settings.video_endpoint
    # connect retries fire before a task exists, so a flaky TLS handshake costs
    # nothing; a full task retry would pay for the clip again.
    with httpx.Client(base_url=base_url.rstrip("/"),
                      headers={"Authorization": f"Bearer {api_key}"},
                      timeout=httpx.Timeout(180.0, connect=60.0),
                      transport=httpx.HTTPTransport(retries=4), trust_env=False) as client:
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
        version = fingerprint([base_url, settings.video_model, settings.video_reference,
                               settings.video_resolution, timing.frames, prompt.strip()], inputs)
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
                images = ([anchor] if anchor is not None else []) + [Path(reference)] \
                    + [Path(p) for p in (identity or [])]
                payload["images"] = [_upload(client, path, "image/png") for path in images]
                payload["video"] = [_upload(client, Path(proxy))]
            else:
                payload["image"] = _upload(client, Path(reference), "image/png")
                if tail.is_file():
                    payload["image_tail"] = _upload(client, tail, "image/png")
            # Persist intent before sending: a timeout, crash or invalid response may
            # leave a billed job on the gateway even if we never receive its ID.
            write_json(task_file, {"state": "unconfirmed", "model": settings.video_model,
                                   "inputVersion": version})
            event("task.submitting")
            try:
                response = client.post("/videos/generations", json=payload)
            except httpx.HTTPError as exc:
                raise _uncertain(task_file) from exc
            if response.status_code in {400, 401, 403, 404, 405, 413, 415, 422, 429}:
                task_file.unlink()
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
    detail = (f"reference-video conditioned ({settings.video_model}); the proxy clip carries the motion"
              if motion else "keyframe-conditioned: proxy motion was not used")
    return ClipResult(output, "api", degraded=not motion, detail=detail)


def _valid_id(value) -> bool:
    return (isinstance(value, (str, int)) and not isinstance(value, bool)
            and bool(str(value).strip()))


def _uncertain(task_file: Path) -> SubmissionError:
    event("task.unconfirmed")
    return SubmissionError(
        f"Video submission unconfirmed ({task_file}). Check the gateway task history before "
        "retrying. Recover the task_id or confirm no task was created. See docs/gateway.md.")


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
            "No new request was submitted.")
    return record["task_id"], record.get("url")


def _write_task(task_file: Path, task_id: str, model: str, output: Path, version: str,
                *, url: str | None = None) -> None:
    record = {"task_id": task_id, "model": model, "output": str(output), "inputVersion": version}
    if url:
        record["url"] = url
    write_json(task_file, record)


def _poll(client: httpx.Client, task_id: str, settings: Settings, *, interval: float = 5.0,
          attempts: int = 720) -> str:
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
                raise RetryableError(f"task {task_id}: {network_errors} consecutive poll failures "
                                     f"({type(exc).__name__}); the task is still billed and is "
                                     f"resumed from its .task.json") from exc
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
    raise RetryableError(f"task {task_id} did not finish within the poll window; last status "
                         f"{last_status}; it is still billed and is resumed from its .task.json")


__all__ = ["ClipResult", "RetryableError", "TaskFailedError", "generate", "KEEP_STEPS"]
