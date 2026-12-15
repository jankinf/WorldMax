"""Reference asset management: a canon library rendered from the world, and each shot's first frame.

``library.py`` photographs every location and prop from the world (plain and in
every time of day / state the story uses) and repaints them photoreal; characters
get a canon portrait and close-up. ``selector.py`` decides which of those each
shot needs and turns the shot's proxy frame into the still the video model uses.
"""

from .library import AssetError, build as build_library, load as load_library
from .selector import STAGE, entries_for, prepare_shot, run

__all__ = ["AssetError", "STAGE", "build_library", "entries_for", "load_library", "prepare_shot", "run"]
