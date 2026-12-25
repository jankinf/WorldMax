# Adapted from CodeVideoModel's inference/render.py (Apache-2.0).
# WorldMax modified this file to render shared worlds, shots, and asset views.

"""The world renderer: serve a world directory, seek, capture frames, export the camera.

A world page exposes ``window.reconstruction``:

* ``pause()``, ``seek(t)`` — ``t`` is **film time**; ``seek`` must reproduce that
  instant exactly in any visit order. That determinism is what lets a proxy carry
  motion to the video model.
* ``getCameraState()`` — the active camera after a seek.
* ``setView(spec)`` — a still of one registered object (``null`` returns to film
  mode). The reference stage photographs locations and props through it, so the
  canon images share the world's geometry instead of being invented from text.

A directory's ``settings.json`` may carry ``timeOffset``: a shot's work directory
renders film time ``[timeOffset, timeOffset + clip)`` while the clip's own frames
still run ``0 .. FRAMES-1``.
"""

from __future__ import annotations

import io
import json
import math
import mimetypes
import subprocess
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import unquote, urlsplit

from PIL import Image, ImageDraw, ImageOps

from .config import CHROMIUM, FFMPEG, FPS, FRAMES, HEIGHT, WIDTH

SUFFIXES = {".html", ".js", ".mjs", ".css", ".json", ".glsl", ".wgsl"}
CLIP_END = (FRAMES - 1) / FPS


def contact_sheet(frames: list[bytes], times: list[float], output: Path) -> Path:
    sheet = Image.new("RGB", (320 * len(frames), 202), "white")
    draw = ImageDraw.Draw(sheet)
    for index, (raw, t) in enumerate(zip(frames, times)):
        with Image.open(io.BytesIO(raw)) as frame:
            thumbnail = ImageOps.contain(frame.convert("RGB"), (320, 180))
        sheet.paste(thumbnail, (320 * index + (320 - thumbnail.width) // 2, 22))
        draw.text((320 * index + 5, 4), f"{t:.3f} s", fill="black")
    output.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(output)
    return output


def time_offset(root: Path) -> float:
    path = Path(root) / "settings.json"
    if not path.is_file():
        return 0.0
    value = json.loads(path.read_text(encoding="utf-8")).get("timeOffset", 0)
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
        or value < 0
    ):
        raise ValueError(f"settings.json timeOffset must be a non-negative number, got {value!r}")
    return float(value)


def contract_frames(root: Path) -> int:
    """Frames per shot: ``settings.json`` when it says so, else the compile-time default.

    A job's shot length is a runtime choice (5/10/15 s = 121/242/363 frames), and the
    work directories carry a *copy* of ``core/config.py``; reading the value from
    ``settings.json`` keeps that copy from deciding the length.
    """
    path = Path(root) / "settings.json"
    if not path.is_file():
        return FRAMES
    value = json.loads(path.read_text(encoding="utf-8")).get("frames", FRAMES)
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError(f"settings.json frames must be a positive integer, got {value!r}")
    return value


class Stage:
    """One loaded world page."""

    def __init__(self, page, canvas, errors: list[str]):
        self.page, self.canvas, self.errors = page, canvas, errors

    def check(self) -> None:
        if self.errors:
            raise RuntimeError("page error: " + "; ".join(self.errors))

    def has(self, name: str) -> bool:
        return bool(self.page.evaluate(f"typeof window.reconstruction.{name} === 'function'"))

    def screenshot(self) -> bytes:
        raw = self.canvas.screenshot()
        with Image.open(io.BytesIO(raw)) as image:
            if image.size != (WIDTH, HEIGHT):
                raise ValueError(f"the canvas is {image.size}, the render contract is {(WIDTH, HEIGHT)}")
        return raw

    def capture(self, t: float) -> bytes:
        self.page.evaluate("async t => { await window.reconstruction.seek(t); }", t)
        self.check()
        return self.screenshot()

    def view(self, spec: dict | None) -> None:
        self.page.evaluate("async v => { await window.reconstruction.setView(v); }", spec)
        self.check()

    def camera(self, frame: int) -> dict:
        state = self.page.evaluate("window.reconstruction.getCameraState()")
        for key, length in (("position", 3), ("quaternion", 4)):
            values = state.get(key) if isinstance(state, dict) else None
            if (
                not isinstance(values, list)
                or len(values) != length
                or any(
                    isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v)
                    for v in values
                )
            ):
                raise ValueError(f"invalid camera {key} at frame {frame}")
        fov = state.get("fov")
        if isinstance(fov, bool) or not isinstance(fov, (int, float)) or not 0 < fov < 180:
            raise ValueError(f"invalid camera fov at frame {frame}")
        return state

    def entities(self, t: float) -> list[dict]:
        """Which registered entities are on screen at film time ``t``, and how large.

        The world is a program, so this is a fact rather than an estimate: each entity
        carries a name, the scene graph carries its bounding box, and the camera
        projects it. The scheduler uses it to decide whether two shots look at the same
        things — the one quantity a text-only pipeline cannot compute.
        """
        if not self.has("entities"):
            raise ValueError(
                "window.reconstruction.entities() is missing; the world cannot report what is on screen"
            )
        self.page.evaluate("async t => { await window.reconstruction.seek(t); }", t)
        self.check()
        rows = self.page.evaluate("window.reconstruction.entities()")
        if not isinstance(rows, list):
            raise ValueError("entities() must return a list")
        out = []
        for row in rows:
            if not isinstance(row, dict) or not isinstance(row.get("name"), str):
                continue
            area = row.get("area")
            out.append(
                {
                    "name": row["name"],
                    "kind": str(row.get("kind") or ""),
                    "visible": bool(row.get("visible")),
                    "area": float(area)
                    if isinstance(area, (int, float)) and not isinstance(area, bool)
                    else 0.0,
                }
            )
        return out


@contextmanager
def open_world(root: str | Path):
    """Route local scene files directly to Chromium, without listening on a socket."""
    from playwright.sync_api import sync_playwright

    root = Path(root).resolve()
    if not (root / "case" / "index.html").is_file():
        raise FileNotFoundError(f"no case/index.html under {root}")
    origin = "https://worldmax.invalid"

    allowed_roots = (root / "case", root / "vendor")

    def serve(route):
        request = route.request
        if not request.url.startswith(origin + "/") or request.method != "GET":
            route.abort()
            return
        name = unquote(urlsplit(request.url).path).lstrip("/")
        path = (root / name).resolve()
        allowed = any(path.is_relative_to(folder) for folder in allowed_roots)
        if not allowed or path.suffix not in SUFFIXES or not path.is_file():
            route.fulfill(status=404, body="")
            return
        content_type = (
            "text/javascript"
            if path.suffix in {".js", ".mjs"}
            else mimetypes.guess_type(name)[0] or "text/plain"
        )
        route.fulfill(body=path.read_bytes(), content_type=content_type)

    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            executable_path=CHROMIUM,
            args=[
                "--disable-dev-shm-usage",
                "--use-gl=angle",
                "--use-angle=swiftshader",
                "--enable-unsafe-swiftshader",
            ],
        )
        try:
            page = browser.new_page(
                viewport={"width": WIDTH, "height": HEIGHT}, device_scale_factor=1, service_workers="block"
            )
            page.context.route("**/*", serve)
            errors: list[str] = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(origin + "/case/index.html", wait_until="networkidle")
            if errors:
                raise RuntimeError("page error: " + "; ".join(errors))
            page.wait_for_function(
                "() => typeof window.reconstruction?.seek === 'function' && "
                "typeof window.reconstruction?.pause === 'function'",
                timeout=60_000,
            )
            page.evaluate("window.reconstruction.pause()")
            canvas = page.locator("canvas")
            if canvas.count() != 1:
                raise ValueError(f"the page must have exactly one canvas, found {canvas.count()}")
            yield Stage(page, canvas, errors)
        finally:
            browser.close()


def render(
    root: str | Path, mode: str, *, output: str | Path | None = None, times: list[float] | None = None
) -> Path:
    """``preview`` writes a contact sheet; ``video`` writes the clip and ``camera_trajectory.json``.

    Times are clip-local; the directory's ``timeOffset`` is added before seeking.
    """
    if mode not in ("preview", "video"):
        raise ValueError("mode must be 'preview' or 'video'")
    root = Path(root).resolve()
    offset = time_offset(root)
    frames = contract_frames(root)
    clip_end = (frames - 1) / FPS
    output = Path(output) if output else root / ("preview.png" if mode == "preview" else "proxy.mp4")
    if not output.is_absolute():
        output = root / output
    indices = sorted({round((frames - 1) * f) for f in (0, 0.25, 0.5, 0.75, 1)})
    times = times if times is not None else [index / FPS for index in indices]
    if any(not 0 <= t <= clip_end for t in times):
        raise ValueError(f"preview times must lie inside the {clip_end:.3f}s clip")
    temporary = output.with_suffix(".partial.mp4")

    try:
        with open_world(root) as stage:
            if stage.has("setView"):
                stage.view(None)
            first = stage.capture(offset)
            stage.capture(offset + clip_end)
            if stage.capture(offset) != first:
                raise ValueError("seek() is not deterministic when called out of order")
            if mode == "preview":
                return contact_sheet([stage.capture(offset + t) for t in times], times, output)

            if not stage.has("getCameraState"):
                raise ValueError("video export requires window.reconstruction.getCameraState()")
            trajectory = []
            output.parent.mkdir(parents=True, exist_ok=True)
            proc = subprocess.Popen(
                [
                    FFMPEG,
                    "-v",
                    "error",
                    "-y",
                    "-f",
                    "image2pipe",
                    "-vcodec",
                    "png",
                    "-framerate",
                    str(FPS),
                    "-i",
                    "pipe:0",
                    "-an",
                    "-c:v",
                    "libx264",
                    "-pix_fmt",
                    "yuv420p",
                    "-threads",
                    "1",
                    str(temporary),
                ],
                stdin=subprocess.PIPE,
            )
            assert proc.stdin is not None
            try:
                for index in range(frames):
                    proc.stdin.write(stage.capture(offset + index / FPS))
                    state = stage.camera(index)
                    trajectory.append(
                        {
                            "frame": index,
                            "time": index / FPS,
                            "filmTime": offset + index / FPS,
                            "position": state["position"],
                            "quaternion": state["quaternion"],
                            "fov": state["fov"],
                        }
                    )
                proc.stdin.close()
                if proc.wait() != 0:
                    raise RuntimeError("ffmpeg failed to encode the proxy")
            finally:
                if proc.poll() is None:
                    proc.terminate()
                    proc.wait()
        camera = dict(
            width=WIDTH, height=HEIGHT, fps=FPS, frames=frames, timeOffset=offset, trajectory=trajectory
        )
        (root / "case" / "camera_trajectory.json").write_text(json.dumps(camera, indent=2), encoding="utf-8")
        temporary.replace(output)
    finally:
        temporary.unlink(missing_ok=True)

    frames = [
        subprocess.check_output(
            [
                FFMPEG,
                "-v",
                "error",
                "-i",
                str(output),
                "-vf",
                f"select=eq(n\\,{index})",
                "-frames:v",
                "1",
                "-fps_mode",
                "passthrough",
                "-f",
                "image2pipe",
                "-vcodec",
                "png",
                "-",
            ]
        )
        for index in indices
    ]
    contact_sheet(frames, [index / FPS for index in indices], output.with_name(output.stem + "_preview.png"))
    return output


def sample_entities(root: str | Path, times: list[float]) -> list[list[dict]]:
    """``entities()`` at each clip-local time, in one page load.

    Clip-local times are resolved through the directory's ``timeOffset`` exactly as a
    render is, so the caller works in the shot's own clock.
    """
    root = Path(root)
    offset = time_offset(root)
    with open_world(root) as stage:
        return [stage.entities(offset + float(t)) for t in times]


def render_stills(root: str | Path, jobs: list[tuple[dict, Path]]) -> list[Path]:
    """Photograph registered objects through ``setView``, one page load for all of them.

    A still whose pixels are all one colour is refused: it means the view showed
    nothing, and a blank structure image would make the image model invent one.
    """
    written = []
    if not jobs:
        return written
    with open_world(root) as stage:
        if not stage.has("setView"):
            raise ValueError("asset stills need window.reconstruction.setView(spec)")
        for spec, output in jobs:
            stage.view(spec)
            raw = stage.screenshot()
            with Image.open(io.BytesIO(raw)) as image:
                extrema = image.convert("L").getextrema()
                low, high = extrema
                if isinstance(low, tuple) or isinstance(high, tuple):
                    raise ValueError("expected a single grayscale channel")
                if high - low < 8:
                    raise ValueError(
                        f"setView({json.dumps(spec, ensure_ascii=False)}) rendered a blank frame"
                    )
                output = Path(output)
                output.parent.mkdir(parents=True, exist_ok=True)
                image.convert("RGB").save(output)
            written.append(output)
        stage.view(None)
    return written


__all__ = [
    "CLIP_END",
    "Stage",
    "contact_sheet",
    "contract_frames",
    "open_world",
    "render",
    "sample_entities",
    "render_stills",
    "time_offset",
]
