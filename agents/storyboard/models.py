"""The shot list: the film cut into fixed 5-second windows, staged on the world's own map.

The storyboard is planned *after* the world exists, against its ``world.json``:
a shot names the camera it starts from and the mark each character stands on, so
every shot the storyboard writes is one the world can actually show. Everything
that is arithmetic or lookup — start times, the place, its state ids — is filled
in by the program, never by the model.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from core.config import DURATION, FRAMES
from core.jsonutil import require_int, require_list, require_text

MAX_SHOTS_PER_PLOT = 4
MAX_LINES_PER_SHOT = 3
MAX_LINE_LENGTH = 30
CUSTOM_CAMERA = "custom"
SHOT_SIZES = {"extreme_wide": "大远景", "wide": "远景", "full": "全景", "medium": "中景",
              "medium_close": "近景", "close_up": "特写", "extreme_close_up": "大特写",
              "over_the_shoulder": "过肩"}
CLOSE_SIZES = ("medium_close", "close_up", "extreme_close_up")
CAMERA_MOVES = {"static": "固定", "dolly_in": "推", "dolly_out": "拉", "pan": "横摇",
                "tilt": "纵摇", "track": "跟拍", "arc": "环绕", "crane": "升降", "handheld": "手持"}


@dataclass(slots=True)
class ShotList:
    shots: list[dict]
    warnings: list[str] = field(default_factory=list)

    @property
    def count(self) -> int:
        return len(self.shots)

    @property
    def seconds(self) -> float:
        return self.count * DURATION

    def to_dict(self) -> dict:
        return {"shotFrames": FRAMES, "shotSeconds": DURATION, "count": self.count,
                "seconds": round(self.seconds, 3), "shots": self.shots, "warnings": self.warnings}

    @classmethod
    def from_dict(cls, payload: dict) -> "ShotList":
        return cls(shots=payload.get("shots") or [], warnings=payload.get("warnings") or [])


def _state_id(world: dict, kind: str, name: str, text) -> str | None:
    text = str(text or "").strip()
    if not text:
        return None
    table = (world.get("storyStates") or {}).get("locations" if kind == "location" else "props", {})
    return next((s["id"] for s in table.get(name, {}).get("states", []) if s["text"] == text), None)


def _location(world: dict, name: str) -> dict:
    return next((row for row in world.get("locations", []) if row.get("name") == name), {})


def validate(payload: dict, chain, world: dict) -> ShotList:
    shots = require_list(payload.get("shots"), "shots", min_length=1)
    plots = {plot["plotId"]: plot for plot in chain.plots}
    warnings: list[str] = []
    per_plot: dict[int, int] = {}
    previous_plot = 0

    for index, shot in enumerate(shots):
        where = f"shots[{index}]"
        if not isinstance(shot, dict):
            raise ValueError(f"{where} must be an object")
        if require_int(shot.get("idx"), f"{where}.idx") != index:
            raise ValueError(f"{where}.idx must be {index}")
        plot_id = require_int(shot.get("plotId"), f"{where}.plotId", minimum=1)
        if plot_id not in plots:
            raise ValueError(f"{where}.plotId {plot_id} does not exist")
        if plot_id < previous_plot:
            raise ValueError(f"{where} goes back to beat {plot_id} after {previous_plot}; shots run in film order")
        if plot_id > previous_plot + 1:
            raise ValueError(f"{where} skips from beat {previous_plot} to {plot_id}; every beat needs a shot")
        previous_plot = plot_id
        per_plot[plot_id] = per_plot.get(plot_id, 0) + 1
        plot = plots[plot_id]
        place = _location(world, plot["location"])
        marks = {m["id"] for m in place.get("marks", [])}
        cameras = {c["id"] for c in place.get("cameras", [])}

        shot["shotSize"] = _one_of(shot.get("shotSize"), SHOT_SIZES, f"{where}.shotSize")
        shot["cameraMove"] = _one_of(shot.get("cameraMove"), CAMERA_MOVES, f"{where}.cameraMove")
        require_int(shot.get("camIdx"), f"{where}.camIdx", minimum=0)
        preset = require_text(shot.get("cameraPreset"), f"{where}.cameraPreset")
        if preset != CUSTOM_CAMERA and preset not in cameras:
            raise ValueError(f"{where}.cameraPreset {preset!r} is not a camera of {plot['location']!r} "
                             f"({sorted(cameras)}) and not {CUSTOM_CAMERA!r}")
        for key in ("ffDesc", "motionDesc"):
            require_text(shot.get(key), f"{where}.{key}")

        cast = require_list(shot.get("cast", []), f"{where}.cast")
        outside = [name for name in cast if name not in plot["involvedCharacters"]]
        if outside:
            raise ValueError(f"{where}.cast {outside} are not in beat {plot_id} ({plot['involvedCharacters']})")
        placed = shot.get("marks") or {}
        if not isinstance(placed, dict):
            raise ValueError(f"{where}.marks must be an object of character -> mark id")
        for name, mark in placed.items():
            if name not in cast:
                raise ValueError(f"{where}.marks places {name!r}, who is not in this shot's cast")
            if mark not in marks:
                raise ValueError(f"{where}.marks puts {name!r} on {mark!r}; {plot['location']!r} has {sorted(marks)}")
        unplaced = [name for name in cast if name not in placed]
        if unplaced:
            warnings.append(f"{where}: {unplaced} have no mark; the coder will place them freely")

        props = require_list(shot.get("props", []), f"{where}.props")
        outside = [name for name in props if name not in plot.get("keyProps", [])]
        if outside:
            raise ValueError(f"{where}.props {outside} are not key props of beat {plot_id}")

        dialogue = require_list(shot.get("dialogue", []), f"{where}.dialogue")
        if len(dialogue) > MAX_LINES_PER_SHOT:
            raise ValueError(f"{where} has {len(dialogue)} lines; 5 seconds hold at most {MAX_LINES_PER_SHOT}")
        for d_index, line in enumerate(dialogue):
            speaker = require_text(line.get("character") if isinstance(line, dict) else None,
                                   f"{where}.dialogue[{d_index}].character")
            text = require_text(line.get("line"), f"{where}.dialogue[{d_index}].line")
            if speaker not in cast:
                raise ValueError(f"{where}.dialogue[{d_index}]: {speaker!r} speaks but is not in frame")
            if len(text) > MAX_LINE_LENGTH:
                warnings.append(f"{where}.dialogue[{d_index}] is {len(text)} characters long")

        # Filled in by the program: the window, the place and the exact states to switch on.
        prop_states = {name: plot.get("propStates", {}).get(name, "") for name in props}
        shot.update({
            "startTime": round(index * DURATION, 6), "shotFrames": FRAMES,
            "location": plot["location"], "timeOfDay": plot.get("timeOfDay", ""),
            "atmosphere": plot["atmosphere"],
            "locationState": plot.get("locationState", ""),
            "locationStateId": _state_id(world, "location", plot["location"], plot.get("locationState")),
            "propStates": {k: v for k, v in prop_states.items() if v},
            "propStateIds": {k: _state_id(world, "prop", k, v) for k, v in prop_states.items() if v},
            "marks": placed,
        })

    if previous_plot != len(plots):
        raise ValueError(f"the shot list ends at beat {previous_plot}; it must reach beat {len(plots)}")
    crowded = [plot_id for plot_id, count in per_plot.items() if count > MAX_SHOTS_PER_PLOT]
    if crowded:
        raise ValueError(f"beats {crowded} have more than {MAX_SHOTS_PER_PLOT} shots")

    for index, shot in enumerate(shots):
        previous = shots[index - 1] if index else None
        same = previous is not None and previous["plotId"] == shot["plotId"]
        shot["continuesPrevious"] = bool(same and previous["camIdx"] == shot["camIdx"])
        shot["isNewCamera"] = not shot["continuesPrevious"]
    return ShotList(shots=shots, warnings=warnings)


def _one_of(value, table: dict, where: str) -> str:
    text = require_text(value, where)
    if text not in table:
        raise ValueError(f"{where} {text!r} must be one of {sorted(table)}")
    return text


__all__ = ["CAMERA_MOVES", "CLOSE_SIZES", "CUSTOM_CAMERA", "MAX_LINES_PER_SHOT", "MAX_SHOTS_PER_PLOT",
           "SHOT_SIZES", "ShotList", "validate"]
