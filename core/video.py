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

import logging
import time
from dataclasses import dataclass
from pathlib import Path

import httpx

from .config import CLIP_FRAMES, FPS, FRAMES, KEEP_STEPS, STEPS, WINDOWS, Settings, check_video


@dataclass(slots=True)
class ClipResult:
    path: Path
    backend: str
    degraded: bool = False  # True when the proxy's in-between motion was not used
    detail: str = ""


def generate(settings: Settings, *, proxy: Path, reference: Path, prompt: str,
             output: Path, seed: int | None = None, keep_steps: int | None = None,
             runner=None) -> ClipResult:
    """Render one clip. ``proxy`` is the world's own render; ``reference`` is its first frame.

    ``runner`` is an already-loaded :class:`core.backbone.H3`; pass one when
    rendering a film, so the checkpoint is loaded once instead of per clip.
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
    check_video(proxy)  # the whole shot, not one model pass

    if settings.video_backend == "local":
        return _local(settings, proxy, reference, prompt, output, seed, keep_steps, runner)
    if runner is not None:
        raise ValueError("a loaded runner only makes sense with the local backend")
    return _api(settings, proxy, reference, prompt, output)


# --------------------------------------------------------------------------- local backbone


def _local(settings: Settings, proxy: Path, reference: Path, prompt: str, output: Path,
           seed: int | None, keep_steps: int | None, runner=None) -> ClipResult:
    """Render the shot as ``WINDOWS`` model passes in a row.

    The model was trained on ``CLIP_FRAMES`` frames, so a longer shot is rendered
    window by window: each window gets its own slice of the proxy, window 0 starts
    from the reference image, and every later window starts from the *real* last
    frame of the window before it — which is what keeps the joins invisible.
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
        start_reference = reference
        for window in range(WINDOWS):
            proxy_window = ffmpeg.slice_frames(
                proxy, scratch / f"proxy_{window}.mp4", window * CLIP_FRAMES, CLIP_FRAMES)
            check_video(proxy_window, frames=CLIP_FRAMES)
            part = scratch / f"clip_{window}.mp4"
            _render_window(settings, runner, proxy_window, start_reference, prompt, part,
                           seed=(seed or settings.seed) + window, keep_steps=steps)
            parts.append(part)
            # The next window continues from where this one actually ended.
            start_reference = ffmpeg.last_frame(part, scratch / f"last_{window}.png")
        if WINDOWS == 1:
            ffmpeg.uniform(parts[0], output)
        else:
            ffmpeg.concat(parts, output)
        check_video(output)
    finally:
        if owned:
            runner.close()
        for leftover in scratch.glob("*"):
            leftover.unlink(missing_ok=True)
        scratch.rmdir()
    return ClipResult(output, "local", degraded=False,
                      detail=f"proxy-conditioned R2V, {WINDOWS} window(s), keep_steps={steps}")


def _render_window(settings: Settings, runner, proxy: Path, reference: Path, prompt: str,
                   output: Path, *, seed: int, keep_steps: int) -> None:
    import torch

    from .backbone import advance, patchify, stream_seed, unpatchify

    temporary = output.with_suffix(".partial.mp4")
    try:
        with torch.inference_mode():
            g = runner.generation
            ref_video, video_latent = runner.proxy(proxy)
            ref_image, image_latent = runner.image(reference)
            shape = video_latent.shape
            geometry = runner.geometry(shape)
            image_rows = runner.reference_rows(
                image_latent, stream_seed(seed, "target_first_frame_condition_noise", -20))
            video_rows = runner.reference_rows(video_latent, stream_seed(seed, "ref2va_condition_noise"))
            text = prompt.rstrip() + "\n\n" + runner.style_reference()
            base = runner.condition(text, [ref_image], [image_latent], image_rows, geometry)
            full = runner.condition(text, [ref_image, ref_video], [image_latent, video_latent],
                                    torch.cat([image_rows, video_rows]), geometry)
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
            check_video(temporary, frames=CLIP_FRAMES)
            temporary.replace(output)
    finally:
        temporary.unlink(missing_ok=True)


# --------------------------------------------------------------------------- gateway


def _api(settings: Settings, proxy: Path, reference: Path, prompt: str, output: Path) -> ClipResult:
    from . import ffmpeg
    from .image import data_uri

    # The gateway's video API takes a first and an optional last keyframe. Use the
    # shot's *photoreal* tail when the reference stage drew one; never the blockout's
    # last frame, which would make the clip morph back into boxes at the end.
    payload = {
        "model": settings.video_model,
        "prompt": prompt.strip(),
        "duration": max(1, int(round(FRAMES / FPS))),  # whole seconds, rounded
        "resolution": "768P",  # the gateway's presets: 480P / 768P / 2K
        "aspect_ratio": "16:9",
        "image": data_uri(reference),
        "async": True,
    }
    tail = Path(reference).with_name("reference_last.png")
    if tail.is_file():
        payload["image_tail"] = data_uri(tail)
    base_url, api_key = settings.video_endpoint
    with httpx.Client(
        base_url=base_url.rstrip("/"),
        headers={"Authorization": f"Bearer {api_key}"},
        timeout=httpx.Timeout(120.0, connect=30.0),
        trust_env=False,
    ) as client:
        response = client.post("/videos/generations", json=payload)
        if response.status_code >= 400:
            raise RuntimeError(f"video create failed with HTTP {response.status_code}: {response.text[:400]}")
        task_id = response.json().get("task_id")
        if not task_id:
            raise RuntimeError(f"video create returned no task_id: {response.text[:400]}")
        logging.info("video task %s created", task_id)
        url = _poll(client, task_id, settings)

    with httpx.Client(timeout=600.0, follow_redirects=True) as client:
        download = client.get(url)
        download.raise_for_status()
        temporary = output.with_suffix(".download.mp4")
        temporary.write_bytes(download.content)
    try:
        ffmpeg.uniform(temporary, output, frames=FRAMES)  # a shot is exactly FRAMES long
    finally:
        temporary.unlink(missing_ok=True)
    return ClipResult(output, "api", degraded=True,
                      detail="keyframe-conditioned: proxy motion was not used")


def _poll(client: httpx.Client, task_id: str, settings: Settings, *, interval: float = 5.0,
          attempts: int = 360) -> str:
    last_status = None
    for attempt in range(attempts):
        if attempt:
            time.sleep(interval)
        response = client.get(f"/videos/{task_id}")
        if response.status_code >= 400:
            raise RuntimeError(f"video poll failed with HTTP {response.status_code}: {response.text[:300]}")
        body = response.json()
        last_status = body.get("task_status")
        if last_status == "succeed":
            results = body.get("video_result") or []
            if not results or not results[0].get("url"):
                raise RuntimeError(f"task {task_id} succeeded without a video url")
            return results[0]["url"]
        if last_status == "failed":
            raise RuntimeError(f"task {task_id} failed: {str(body)[:400]}")
    raise TimeoutError(f"task {task_id} did not finish; last status {last_status}")


__all__ = ["ClipResult", "generate", "KEEP_STEPS"]
