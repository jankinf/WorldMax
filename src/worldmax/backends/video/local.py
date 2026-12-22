# Local H3 inference adapts CodeVideoModel's cvm/video.py (Apache-2.0).
# WorldMax modified it to render consecutive windows and added the gateway backend.

"""MiniMax-H3 windowed inference."""

from __future__ import annotations

from pathlib import Path

from worldmax.core import ffmpeg
from worldmax.core.config import CLIP_FRAMES, STEPS, Settings, Timing, check_video, shot_timing
from .types import ClipResult

# Resolution of the appearance-only references (the library images) sent beside the
# boundary frame. The checkpoint default is 2048 for a single reference; several at
# that size exhaust the card during VAE encoding.
IDENTITY_SHORT_EDGE = 1024


def render(
    settings: Settings,
    proxy: Path,
    reference: Path,
    prompt: str,
    output: Path,
    seed: int | None,
    keep_steps: int | None,
    runner=None,
    timing: Timing | None = None,
    window_prompts: list[str] | None = None,
    identity: list[Path] | None = None,
    anchor: Path | None = None,
) -> ClipResult:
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
    timing = timing or shot_timing(settings.shot_seconds)
    if not settings.model_root.is_dir():
        raise FileNotFoundError(
            f"MiniMax-H3 checkpoint not found at {settings.model_root}. Download it "
            f"(see CodeVideoModel/download_h3.py) or set WORLDMAX_MODEL_ROOT, or run "
            f"with --video-backend api."
        )
    steps = settings.keep_steps if keep_steps is None else int(keep_steps)
    if not 0 <= steps <= STEPS:
        raise ValueError(f"keep_steps must be in [0, {STEPS}]")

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
                proxy, scratch / f"proxy_{window}.mp4", window * CLIP_FRAMES, CLIP_FRAMES
            )
            check_video(proxy_window, frames=CLIP_FRAMES)
            part = scratch / f"clip_{window}.mp4"
            text = prompt
            if window_prompts and window < len(window_prompts):
                text = window_prompts[window]
            _render_window(
                settings,
                runner,
                proxy_window,
                start_reference,
                text,
                part,
                seed=(seed or settings.seed) + window,
                keep_steps=steps,
                identity=evidence,
            )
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
    return ClipResult(
        output,
        "local",
        degraded=False,
        detail=f"proxy-conditioned R2V, {timing.windows} window(s), keep_steps={steps}",
    )


def _render_window(
    settings: Settings,
    runner,
    proxy: Path,
    reference: Path,
    prompt: str,
    output: Path,
    *,
    seed: int,
    keep_steps: int,
    identity: list[Path] | None = None,
) -> None:
    import torch

    from .backbone import advance, patchify, stream_seed, unpatchify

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
                image_latent, stream_seed(seed, "target_first_frame_condition_noise", -20)
            )
            rows.append(image_rows)
            for index, path in enumerate(identity or []):
                # Appearance-only evidence: half the boundary frame's edge is enough to
                # carry a face and a garment, and several references at full resolution
                # overflow the card before denoising even starts.
                extra_image, extra_latent = runner.image(path, short_edge=IDENTITY_SHORT_EDGE)
                refs.append(extra_image)
                latents.append(extra_latent)
                rows.append(
                    runner.reference_rows(
                        extra_latent, stream_seed(seed, f"identity_condition_noise_{index}")
                    )
                )
            shape = video_latent.shape
            geometry = runner.geometry(shape)
            video_rows = runner.reference_rows(video_latent, stream_seed(seed, "ref2va_condition_noise"))
            text = prompt.rstrip() + "\n\n" + runner.style_reference()
            base = runner.condition(text, refs, latents, torch.cat(rows), geometry)
            full = runner.condition(
                text, refs + [ref_video], latents + [video_latent], torch.cat(rows + [video_rows]), geometry
            )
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
            audio = torch.randn(
                (runner.audio_frames * g.audio_channels, g.audio_latent_channels),
                generator=rng,
                dtype=torch.float32,
            ).to(runner.device)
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
