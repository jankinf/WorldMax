"""Render timing, gateway configuration and runtime settings."""

from __future__ import annotations

import json
import os
import subprocess
from dataclasses import dataclass, field, fields, replace
from fractions import Fraction
from pathlib import Path

from dotenv import dotenv_values

# The isolated render workspace also carries a standalone copy of this module.
ROOT = Path(__file__).resolve().parents[3 if __package__ == "worldmax.core" else 1]

# Encoding uses options that only exist in ffmpeg >= 5.1 (-fps_mode). A machine
# often has several ffmpeg builds; these let the user name the right one.
def tool_paths() -> tuple[str, str, str | None]:
    tools = dotenv_values(ROOT / ".env", interpolate=False)
    return (os.getenv("WORLDMAX_FFMPEG") or tools.get("WORLDMAX_FFMPEG") or "ffmpeg",
            os.getenv("WORLDMAX_FFPROBE") or tools.get("WORLDMAX_FFPROBE") or "ffprobe",
            os.getenv("WORLDMAX_CHROMIUM") or tools.get("WORLDMAX_CHROMIUM") or None)


FFMPEG, FFPROBE, CHROMIUM = tool_paths()

# H3 consumes 121-frame windows. Every shot contains one to three whole windows.
WIDTH, HEIGHT, FPS = 960, 544, 24
CLIP_FRAMES = 121            # what MiniMax-H3 renders in one pass
WINDOWS = 2                  # clips per shot (default)
FRAMES = CLIP_FRAMES * WINDOWS
CLIP_SECONDS = CLIP_FRAMES / FPS
STEPS, KEEP_STEPS, SEED = 20, 5, 42
REFERENCE_SIZE = (1536, 864)

# A shot is an integer number of model windows. The user picks 5, 10 or 15 s;
# 5 s is one pass, 10 s two, 15 s three (the real durations are 5.042/10.083/15.125 s).
SHOT_SECONDS_CHOICES = (5, 10, 15)
DEFAULT_SHOT_SECONDS = 10

# How a predecessor's generated last frame is presented at an ordered shot boundary.
# Both roles attach it as an extra reference image; only the prompt differs: ``align``
# (a serial cut) asks the opening frame to continue it, while ``reference`` (an anchor
# cut) asks for appearance consistency only.
ANCHOR_ALIGN = "align"
ANCHOR_REFERENCE = "reference"


@dataclass(frozen=True, slots=True)
class Timing:
    """How many model windows one shot of this job has."""
    seconds: int
    windows: int
    frames: int
    duration: float


def shot_timing(seconds: int | None = None) -> Timing:
    seconds = int(seconds or DEFAULT_SHOT_SECONDS)
    if seconds not in SHOT_SECONDS_CHOICES:
        raise ValueError(f"shot length must be one of {SHOT_SECONDS_CHOICES} seconds, got {seconds}")
    windows = max(1, round(seconds / CLIP_SECONDS))
    frames = CLIP_FRAMES * windows
    return Timing(seconds=seconds, windows=windows, frames=frames, duration=frames / FPS)

# --------------------------------------------------------------------------- settings

DEFAULT_CODER_BACKEND = "codex"
CODER_BACKENDS = (DEFAULT_CODER_BACKEND, "copilot", "claude")
DEFAULT_CODER_AUTH = "api"
CODER_AUTH_MODES = (DEFAULT_CODER_AUTH, "subscription")


class ConfigError(RuntimeError):
    """A required setting is missing; raised before any paid call is made."""


@dataclass(slots=True)
class Settings:
    base_url: str = ""
    text_model: str = ""
    image_model: str = ""
    image_options: str = "extended"
    video_model: str = ""
    coder_model: str = ""
    coder_backend: str = DEFAULT_CODER_BACKEND
    coder_auth: str = DEFAULT_CODER_AUTH
    api_key: str = field(default="", repr=False)

    # The gateway is the default; local video inference is opt-in.
    video_backend: str = "api"
    video_base_url: str = ""
    video_api_key: str = field(default="", repr=False)
    # Gateway backend: "reference" sends the proxy video (motion carried, needs a
    # model that accepts a reference video); "keyframes"
    # sends only the first/last photoreal frames.
    video_reference: str = "reference"
    video_resolution: str = ""
    # A served MiniMax-H3 ref2va (SGLang /v1/videos). The model is a path on the
    # *service* host; conditions are sent inline as base64 data URIs by default.
    h3_base_url: str = "http://127.0.0.1:30053"
    h3_model: str = ""
    h3_steps: int = 24
    h3_media: str = "inline"
    model_root: Path = ROOT / "models/MiniMax-H3-ref2va"
    text_device: str = "cuda:1"
    generation_device: str = "cuda:0"
    keep_steps: int = KEEP_STEPS
    seed: int = SEED
    # Length of one shot in seconds: 5, 10 or 15 (one, two or three H3 windows).
    shot_seconds: int = DEFAULT_SHOT_SECONDS

    # Optional endpoint and credentials used only by the coding agent.
    coder_base_url: str = ""
    coder_api_key: str = field(default="", repr=False)
    coder_provider_wire_api: str = "responses"
    coding_timeout: int = 7200
    # Extra sessions the coder gets to fix what verification found (world and each shot).
    coder_repairs: int = 2
    clip_retries: int = 2
    # Concurrent image calls when building the reference library and shot references.
    image_workers: int = 4
    # Concurrent clip tasks. Only the API backend can use more than one: a local
    # checkpoint owns its GPUs.
    video_workers: int = 3

    @classmethod
    def load(cls, workspace_root: str | Path | None = None) -> "Settings":
        """Environment variables win, then ``profiles.json`` selections, then ``.env``."""
        root = Path(workspace_root or ROOT).resolve()
        file_values = dotenv_values(root / ".env", interpolate=False)
        values = {}
        for item in fields(cls):
            key = "WORLDMAX_" + item.name.upper()
            value = file_values.get(key)
            if value:
                values[item.name] = value
        settings = cls(**values)
        # Selected profiles (profiles.json) fill the service fields over .env;
        # explicit environment variables stay the highest-priority override.
        from .profiles import apply_profiles, load_profiles
        settings = apply_profiles(settings, load_profiles(root), root=root)
        return settings.with_environment(root)

    def with_environment(self, root: Path) -> "Settings":
        """Apply process overrides last and validate the resulting service selection."""
        settings = replace(self)
        for item in fields(settings):
            key = "WORLDMAX_" + item.name.upper()
            value = os.getenv(key)
            if value:
                setattr(settings, item.name, value)
        # A relative checkpoint path means "inside WorldMax", not "wherever I was started".
        settings.model_root = Path(settings.model_root).expanduser()
        if not settings.model_root.is_absolute():
            settings.model_root = root / settings.model_root
        for name in ("keep_steps", "seed", "coding_timeout", "coder_repairs", "clip_retries",
                     "image_workers", "shot_seconds", "video_workers", "h3_steps"):
            setattr(settings, name, int(getattr(settings, name)))
        if settings.shot_seconds not in SHOT_SECONDS_CHOICES:
            raise ConfigError(f"shot_seconds must be one of {SHOT_SECONDS_CHOICES}, "
                              f"got {settings.shot_seconds!r}")
        if settings.image_options not in ("extended", "basic"):
            raise ConfigError("WORLDMAX_IMAGE_OPTIONS must be extended or basic")
        if settings.video_reference not in ("reference", "keyframes"):
            raise ConfigError("video_reference must be 'reference' or 'keyframes', "
                              f"got {settings.video_reference!r}")
        if settings.coder_backend not in CODER_BACKENDS:
            raise ConfigError("WORLDMAX_CODER_BACKEND must be one of " + ", ".join(CODER_BACKENDS))
        if settings.coder_auth not in CODER_AUTH_MODES:
            raise ConfigError("WORLDMAX_CODER_AUTH must be one of " + ", ".join(CODER_AUTH_MODES))
        if settings.video_backend not in ("local", "api", "h3"):
            raise ConfigError(f"video_backend must be 'api', 'local' or 'h3', "
                              f"got {settings.video_backend!r}")
        if settings.h3_media not in ("inline", "path"):
            raise ConfigError(f"h3_media must be 'inline' or 'path', got {settings.h3_media!r}")
        if settings.video_backend == "h3" and not settings.h3_base_url.startswith(("http://", "https://")):
            raise ConfigError("WORLDMAX_H3_BASE_URL must start with http:// or https://")
        return settings

    def _separate_gateway(self, url: str) -> bool:
        return bool(url) and url.rstrip("/") != self.base_url.rstrip("/")

    def gateway_checks(self, mode: str = "full") -> dict[str, list[str]]:
        """Missing field names grouped by service. Never return credential values."""
        if mode == "world" and self.coder_auth == "subscription":
            return {}
        groups = {"Shared gateway": ["base_url", "api_key"]}
        if mode != "image" and self.coder_auth == "api":
            groups["Coding API"] = ["coder_model"]
            if self._separate_gateway(self.coder_base_url):
                groups["Coding API"].append("coder_api_key")
        if mode != "world":
            groups["Image model"] = ["image_model"]
        if mode == "full":
            groups["Text model"] = ["text_model"]
            if self.video_backend == "api":
                groups["Video API"] = ["video_model"]
                if self._separate_gateway(self.video_base_url):
                    groups["Video API"].append("video_api_key")
            elif self.video_backend == "h3":
                groups["H3 ref2va"] = ["h3_model"]
        return {label: [name for name in names if not getattr(self, name)] for label, names in groups.items()}

    def gateway_problems(self, mode: str = "full") -> list[str]:
        missing = [name for names in self.gateway_checks(mode).values() for name in names]
        if not missing:
            return []
        label = "Missing H3 ref2va settings" if self.video_backend == "h3" else "Missing gateway settings"
        return [label + ": " + ", ".join(missing) + ". Set them in .env or via WORLDMAX_<NAME>."]

    @property
    def coder_label(self) -> str:
        model = "local CLI login" if self.coder_auth == "subscription" else self.coder_model
        return f"{self.coder_backend} ({model})"

    @property
    def coder_endpoint(self) -> tuple[str, str]:
        if self.coder_auth != "api":
            raise ConfigError("Coding gateway disabled for local CLI login.")
        url = (self.coder_base_url or self.base_url).rstrip("/")
        if self._separate_gateway(self.coder_base_url) and not self.coder_api_key:
            raise ConfigError("Set WORLDMAX_CODER_API_KEY for the separate coding gateway.")
        return url, self.coder_api_key or self.require_key("the coding agent")

    @property
    def h3_endpoint(self) -> str:
        """The SGLang /v1/videos root. It has no API key of its own."""
        return self.h3_base_url.rstrip("/")

    @property
    def video_endpoint(self) -> tuple[str, str]:
        """Only reuse the shared key at the shared API root."""
        if self._separate_gateway(self.video_base_url) and not self.video_api_key:
            raise ConfigError("Set WORLDMAX_VIDEO_API_KEY for the separate video gateway.")
        return (self.video_base_url or self.base_url,
                self.video_api_key or self.require_key("the video API"))

    def require_key(self, what: str = "the gateway") -> str:
        """The API key, or a message naming the file/env var that fills it."""
        if self.api_key:
            return self.api_key
        raise ConfigError(
            f"No API key for {what}. Set WORLDMAX_API_KEY in the environment or {ROOT / '.env'}."
        )


# --------------------------------------------------------------------------- video inspection


def probe(path: str | Path) -> dict:
    """ffprobe's JSON for ``path``, with frame counts."""
    try:
        raw = subprocess.check_output(
            [FFPROBE, "-v", "error", "-count_frames", "-show_streams", "-of", "json", str(path)],
            stderr=subprocess.PIPE,
        )
    except subprocess.CalledProcessError as exc:
        raise ValueError(f"ffprobe failed on {path}: {exc.stderr.decode()[:400]}") from exc
    return json.loads(raw)


def check_video(path: str | Path, *, frames: int = FRAMES, audio: bool | None = None) -> dict:
    """Hold a clip to the render contract, or raise naming the mismatch.

    ``audio=None`` only requires that a single video stream exists; ``True``/
    ``False`` additionally require audio to be present/absent.
    """
    info = probe(path)
    videos = [s for s in info["streams"] if s["codec_type"] == "video"]
    sounds = [s for s in info["streams"] if s["codec_type"] == "audio"]
    if len(videos) != 1:
        raise ValueError(f"Expected exactly one video stream in {path}, found {len(videos)}")
    if audio is not None and len(sounds) != int(audio):
        raise ValueError(f"Expected {'an' if audio else 'no'} audio stream in {path}")
    stream = videos[0]
    counted = int(stream["nb_read_frames"])
    rate = Fraction(stream["avg_frame_rate"])
    size = (stream["width"], stream["height"])
    if size != (WIDTH, HEIGHT) or counted != frames:
        raise ValueError(
            f"Expected {WIDTH}x{HEIGHT}, {frames} frames in {path}; got {size}, {counted} frames")
    # A joined film's average rate drifts by a fraction of a frame per shot
    # (audio packets at a join sit slightly past the last video frame). Under 1%
    # is that arithmetic; more means something is actually wrong.
    if abs(float(rate) - FPS) > FPS * 0.01:
        raise ValueError(f"Expected about {FPS} fps in {path}; got {float(rate):.4f}")
    if stream["codec_name"] != "h264" or stream["pix_fmt"] != "yuv420p":
        raise ValueError(f"Expected H.264/yuv420p in {path}; got {stream['codec_name']}/{stream['pix_fmt']}")
    return stream
