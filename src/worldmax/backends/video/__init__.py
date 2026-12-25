"""Video client with gateway and local backends.

``api`` is the default. It sends the proxy clip and reference images to a
compatible gateway. The optional keyframe mode sends the first frame and,
when available, the last frame. That mode is recorded as ``degraded`` because
it omits the proxy's motion.

``local`` runs the MiniMax-H3 ref2va checkpoint on a local GPU. It encodes the
proxy clip and reference images for the model.

``h3`` talks to a served MiniMax-H3 ref2va over SGLang's ``/v1/videos``. It sends
the same proxy and appearance images as ordered ``conditions``, inline as base64
data URIs by default, so no GPU, shared filesystem or upload endpoint is needed
in the WorldMax process.

All three write an H.264/yuv420p clip at the render contract and return
:class:`ClipResult`.
"""

from __future__ import annotations

from pathlib import Path

from worldmax.core.config import Settings, check_video, shot_timing
from . import api
from .types import ClipResult, RetryableError, SubmissionError, TaskFailedError


def generate(
    settings: Settings,
    *,
    proxy: Path,
    reference: Path,
    prompt: str,
    output: Path,
    seed: int | None = None,
    keep_steps: int | None = None,
    runner=None,
    window_prompts: list[str] | None = None,
    identity: list[Path] | None = None,
    anchor: Path | None = None,
) -> ClipResult:
    """Render one clip. ``proxy`` is the world's own render; ``reference`` is its first frame.

    ``runner`` is an already-loaded :class:`worldmax.backends.video.backbone.H3`; pass one when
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

    if settings.video_backend == "h3":
        from . import h3

        return h3.render(
            settings,
            proxy,
            reference,
            prompt,
            output,
            seed,
            timing,
            window_prompts=window_prompts,
            identity=list(identity or []),
            anchor=anchor,
        )
    if settings.video_backend == "local":
        from . import local

        return local.render(
            settings,
            proxy,
            reference,
            prompt,
            output,
            seed,
            keep_steps,
            runner,
            timing,
            window_prompts=window_prompts,
            identity=list(identity or []),
            anchor=anchor,
        )
    if runner is not None:
        raise ValueError("a loaded runner only makes sense with the local backend")
    return api.render(
        settings, proxy, reference, prompt, output, timing, identity=list(identity or []), anchor=anchor
    )


__all__ = ["ClipResult", "RetryableError", "SubmissionError", "TaskFailedError", "generate"]
