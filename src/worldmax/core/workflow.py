"""Shared run order, shot bounds and client defaults."""
from .config import SHOT_SECONDS_CHOICES, shot_timing

STAGES = ("script", "storyboard", "world", "assets", "shots", "references", "video", "final")
MAX_SHOTS_PER_PLOT = 4
DEFAULTS = {
    "plots": 8, "shots": 16, "shots_limit": None, "genre": "modern_urban",
    "style": "cinematic_realism", "extra": "", "keywords": [], "protagonist": "",
    "video_backend": None, "shot_seconds": 10,
    # Profiles pinned by the project so later default changes do not repoint it.
    "gateway_id": None, "agent_id": None, "video_id": None,
}


def shot_target(plots: int, requested: int) -> int:
    return max(plots, min(requested, plots * MAX_SHOTS_PER_PLOT))


def web_contract() -> dict:
    return {
        "stages": STAGES,
        "defaults": DEFAULTS,
        "shotsPerPlot": MAX_SHOTS_PER_PLOT,
        "durations": {seconds: shot_timing(seconds).duration for seconds in SHOT_SECONDS_CHOICES},
    }
