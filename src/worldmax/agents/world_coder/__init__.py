"""The global coding agent: builds one persistent world, stages every shot in it."""

from .agent import (
    STAGE,
    SHOT_STAGE,
    WorldError,
    apply_patch,
    build_world,
    code_shot,
    code_shots,
    revise_world,
)

__all__ = [
    "STAGE",
    "SHOT_STAGE",
    "WorldError",
    "apply_patch",
    "build_world",
    "code_shot",
    "code_shots",
    "revise_world",
]
