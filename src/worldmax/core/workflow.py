"""Shared run order, shot bounds and client defaults."""

from .config import DEFAULT_SHOT_SECONDS, VIDEO_BACKENDS, SHOT_SECONDS_CHOICES, shot_timing

STAGES = ("script", "storyboard", "world", "assets", "shots", "references", "video", "final")
MAX_SHOTS_PER_PLOT = 4
DEFAULTS = {
    "plots": 8,
    "shots": 16,
    "shots_limit": None,
    "genre": "modern_urban",
    "style": "cinematic_realism",
    "extra": "",
    "keywords": [],
    "protagonist": "",
    "video_backend": None,
    "gateway_id": None,
    "agent_id": None,
    "video_id": None,
    "shot_seconds": DEFAULT_SHOT_SECONDS,
}


def shot_target(plots: int, requested: int) -> int:
    return max(plots, min(requested, plots * MAX_SHOTS_PER_PLOT))


def web_contract(shot_seconds=DEFAULT_SHOT_SECONDS) -> dict:
    return {
        "stages": STAGES,
        "defaults": dict(DEFAULTS, shot_seconds=shot_seconds),
        "videoBackends": VIDEO_BACKENDS,
        "shotsPerPlot": MAX_SHOTS_PER_PLOT,
        "durations": {seconds: shot_timing(seconds).duration for seconds in SHOT_SECONDS_CHOICES},
    }
