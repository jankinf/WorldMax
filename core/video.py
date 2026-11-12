"""Video client for MiniMax-H3, in two backends behind one interface.

``local`` runs the ref2va checkpoint the way CodeVideoModel does: the proxy clip
and the reference image are both encoded and fed through the transformer, so
every frame's motion, occlusion and camera path comes from the proxy. This is the
backend that makes the pipeline's claim true.

``api`` posts the same idea to the gateway. The hosted API is keyframe
conditioned (first frame, or first+last), so it keeps appearance and endpoints
but not the in-between structure. ``degraded`` says so in its return value, and
the pipeline records it in ``job.json``.

Both write an H.264/yuv420p clip at the render contract and return
:class:`ClipResult`.
"""

from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass
from pathlib import Path

import httpx

from .config import (ANCHOR_KEYFRAME, ANCHOR_REFERENCE, CLIP_FRAMES, FPS, FRAMES, KEEP_STEPS,
                     STEPS, WINDOWS, Settings, check_video, shot_timing)

# Resolution of the appearance-only references (the library images) sent beside the
# boundary frame. The checkpoint default is 2048 for a single reference; several at
# that size exhaust the card during VAE encoding.
IDENTITY_SHORT_EDGE = 1024


class RetryableError(RuntimeError):
    """A billed task is still alive or the network failed: resuming is free."""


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
             identity: list[Path] | None = None, anchor: Path | None = None,
             anchor_role: str = ANCHOR_REFERENCE) -> ClipResult:
    """Render one clip. ``proxy`` is the world's own render; ``reference`` is its first frame.

    ``runner`` is an already-loaded :class:`core.backbone.H3`; pass one when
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
    the two shots are ordered. ``anchor_role`` says how it is used. ``"reference"`` (an
    anchor-mode cut) leaves this shot's own repainted frame as the opening condition and
    adds the anchor as extra appearance evidence, so camera and blocking still come from
    this shot's proxy. ``"keyframe"`` (a serial cut) makes the anchor the opening frame
    itself and demotes the repainted frame to appearance evidence.
    """
    for path, label in ((proxy, "proxy clip"), (reference, "reference image")):
        if not Path(path).is_file():
            raise FileNotFoundError(f"the {label} is missing: {path}")
    if not prompt or not prompt.strip():
        raise ValueError("the video prompt must not be empty")
    if anchor_role not in (ANCHOR_KEYFRAME, ANCHOR_REFERENCE):
        raise ValueError(f"anchor_role must be {ANCHOR_KEYFRAME!r} or {ANCHOR_REFERENCE!r}, "
                         f"got {anchor_role!r}")
    output = Path(output)
    if output.exists():
        raise FileExistsError(f"refusing to overwrite a rendered clip: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    timing = shot_timing(settings.shot_seconds)
    check_video(proxy, frames=timing.frames)  # the whole shot, not one model pass

    if settings.video_backend == "local":
        return _local(settings, proxy, reference, prompt, output, seed, keep_steps, runner, timing,
                      window_prompts=window_prompts, identity=list(identity or []), anchor=anchor,
                      anchor_role=anchor_role)
    if runner is not None:
        raise ValueError("a loaded runner only makes sense with the local backend")
    return _api(settings, proxy, reference, prompt, output, timing,
                identity=list(identity or []), anchor=anchor, anchor_role=anchor_role)


def _boundary_images(reference: Path, anchor: Path | None, anchor_role: str,
                     identity: list[Path] | None) -> list[Path]:
    """Images in attachment order; the first one conditions the opening frame.

    ``anchor`` must already be known to exist. A serial cut puts the predecessor's last
    frame first, so the clip opens on it; an anchor cut leaves the shot's own repainted
    frame first and appends the predecessor frame as appearance evidence.
    """
    if anchor_role not in (ANCHOR_KEYFRAME, ANCHOR_REFERENCE):
        raise ValueError(f"anchor_role must be {ANCHOR_KEYFRAME!r} or {ANCHOR_REFERENCE!r}, "
                         f"got {anchor_role!r}")
    extra = [Path(path) for path in (identity or []) if Path(path).is_file()]
    if anchor is None:
        return [Path(reference)] + extra
    if anchor_role == ANCHOR_KEYFRAME:
        return [Path(anchor), Path(reference)] + extra
    return [Path(reference), Path(anchor)] + extra


# --------------------------------------------------------------------------- local backbone


def _local(settings: Settings, proxy: Path, reference: Path, prompt: str, output: Path,
           seed: int | None, keep_steps: int | None, runner=None, timing=None,
           window_prompts: list[str] | None = None,
           identity: list[Path] | None = None,
           anchor: Path | None = None,
           anchor_role: str = ANCHOR_REFERENCE) -> ClipResult:
    """Render the shot as ``timing.windows`` model passes in a row.

    The model was trained on ``CLIP_FRAMES`` frames, so a longer shot is rendered
    window by window: each window gets its own slice of the proxy, window 0 starts
    from the opening image, and every later window starts from the *real* last frame
    of the window before it — which keeps the joins invisible. A serial anchor is the
    opening image; an anchor reference sits beside the shot's own repainted frame.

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
        # The first image conditions the opening frame. A serial anchor occupies that
        # slot; an anchor reference does not — the shot's own repainted frame does.
        anchor = Path(anchor) if anchor and Path(anchor).is_file() else None
        images = _boundary_images(reference, anchor, anchor_role, identity)
        start_reference, evidence = images[0], images[1:]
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

    MiniMax-H3 takes its media as URLs, and the same endpoint serves images: the
    appearance sheets are uploaded rather than inlined so a shot can send up to the
    nine references the model accepts.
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
         anchor: Path | None = None,
         anchor_role: str = ANCHOR_REFERENCE) -> ClipResult:
    """Gateway backend. ``settings.video_reference`` picks the conditioning:

    ``"keyframes"`` sends the photoreal first frame (and tail when the reference
    stage drew one); any other value sends the proxy *video* as a reference clip,
    which is the mode that carries the world's motion on models such as
    ``wan3.0-video-prime``. The proxy is uploaded first because the gateway takes
    URLs, not inline bytes. In ``"keyframes"`` mode a serial anchor becomes the
    exact first keyframe; the host accepts no additional appearance images there, so
    an anchor-mode reference cannot be attached and is reported as such.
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
        payload = {
            "model": settings.video_model,
            "prompt": prompt.strip(),
            "duration": max(1, int(round(timing.duration))),
            "resolution": settings.video_resolution,
            "aspect_ratio": "16:9",
            "async": True,
        }
        if motion:
            # MiniMax-H3 accepts a reference video together with a list of reference
            # images (up to nine), which is exactly the three-channel input: the proxy
            # clip carries motion, the images carry appearance, the prompt carries
            # semantics. Media travel as URLs — the proxy and every sheet are uploaded
            # first, which is also what keeps the request under the gateway's body limit.
            # The order is exactly the order the prompt numbers its pictures: a serial
            # anchor first, otherwise this shot's own first frame first. Any other order
            # makes the prompt name one picture while the model looks at another.
            images = _boundary_images(reference, anchor, anchor_role, identity)
            payload["images"] = [_upload(client, path, "image/png") for path in images]
            payload["video"] = [_upload(client, Path(proxy))]
        else:
            # This endpoint takes one first frame and one last frame, not a list. A
            # serial anchor is the only way to make the successor open on the pixels
            # the audience just saw.
            opening = anchor if (anchor is not None and anchor_role == ANCHOR_KEYFRAME) else reference
            payload["image"] = _upload(client, Path(opening), "image/png")
            tail = Path(reference).with_name("reference_last.png")
            if tail.is_file():
                payload["image_tail"] = _upload(client, tail, "image/png")
        # Creating a task is what gets billed. Its id is written beside the output
        # *before* anything else can fail, so a crash, a poll timeout or an outer
        # retry resumes that task instead of paying for a second render.
        task_file = output.with_suffix(".task.json")
        task_id, task_url = _resume_task(task_file)
        if task_url:
            logging.info("video task %s already succeeded; reusing its url", task_id)
            url = task_url
        elif task_id:
            logging.info("resuming billed video task %s (no new create call)", task_id)
            url = _poll(client, task_id, settings)
        else:
            response = client.post("/videos/generations", json=payload)
            if response.status_code >= 400:
                hint = ""
                if "first_frame cannot be combined" in response.text:
                    hint = (" — this model rejects a first frame next to a reference video; "
                            "set video_reference: reference on a model that supports it, "
                            "or video_reference: keyframes to drop the proxy video")
                raise RuntimeError(f"video create failed with HTTP {response.status_code}: "
                                   f"{response.text[:400]}{hint}")
            task_id = response.json().get("task_id")
            if not task_id:
                raise RuntimeError(f"video create returned no task_id: {response.text[:400]}")
            _write_task(task_file, task_id, settings.video_model, output)
            logging.info("video task %s created", task_id)
            url = _poll(client, task_id, settings)
            _write_task(task_file, task_id, settings.video_model, output, url=url)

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
    if motion:
        detail = (f"reference-video conditioned ({settings.video_model}); "
                  "the proxy clip carries the motion")
        if anchor is not None:
            detail += ("; the previous shot's last frame leads the references"
                       if anchor_role == ANCHOR_KEYFRAME
                       else "; the previous shot's last frame is appearance evidence")
    else:
        detail = "keyframe-conditioned: proxy motion was not used"
        if anchor is not None and anchor_role == ANCHOR_KEYFRAME:
            detail += "; the previous shot's last frame is the first keyframe"
        elif anchor is not None:
            detail += "; the previous shot's last frame could not be attached"
    return ClipResult(output, "api", degraded=not motion, detail=detail)


def _resume_task(task_file: Path) -> tuple[str | None, str | None]:
    """``(task_id, url)`` from a previous run: the url if the render already finished."""
    if not task_file.is_file():
        return None, None
    try:
        record = json.loads(task_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None, None
    return record.get("task_id"), record.get("url")


def _write_task(task_file: Path, task_id: str, model: str, output: Path,
                *, url: str | None = None) -> None:
    record = {"task_id": task_id, "model": model, "output": str(output)}
    if url:
        record["url"] = url
    temporary = task_file.with_suffix(".tmp")
    temporary.write_text(json.dumps(record, ensure_ascii=False, indent=1), encoding="utf-8")
    temporary.replace(task_file)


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
            logging.info("poll for %s failed (%s); retrying", task_id, type(exc).__name__)
            continue
        if response.status_code >= 500:
            network_errors += 1
            continue
        if response.status_code >= 400:
            raise RuntimeError(f"video poll failed with HTTP {response.status_code}: {response.text[:300]}")
        network_errors = 0
        body = response.json()
        last_status = body.get("task_status")
        if last_status == "succeed":
            results = body.get("video_result") or []
            if not results or not results[0].get("url"):
                raise RuntimeError(f"task {task_id} succeeded without a video url")
            return results[0]["url"]
        if last_status == "failed":
            raise TaskFailedError(f"task {task_id} failed: {str(body)[:400]}")
    raise RetryableError(f"task {task_id} did not finish within the poll window; last status "
                         f"{last_status}; it is still billed and is resumed from its .task.json")


__all__ = ["ClipResult", "RetryableError", "TaskFailedError", "generate", "KEEP_STEPS"]
