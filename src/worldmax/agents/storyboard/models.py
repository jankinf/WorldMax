"""The shot list: the film cut into shots of the job's length, planned before the world.

The storyboard is written from the script alone: it names locations from the plot
chain and describes positions and camera in prose, so it is not limited to the
marks and cameras some world happens to have. The world is built afterwards, from
the shot list. Everything arithmetic — start times, frame counts — is filled in by
the program, never by the model.

Each shot is divided into beats of about two seconds; the beats are the unit the
video prompt and the shot program are written against.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from worldmax.core.config import DEFAULT_SHOT_SECONDS, shot_timing
from worldmax.core.jsonutil import require_int, require_list, require_text
from worldmax.core.workflow import MAX_SHOTS_PER_PLOT

MAX_LINES_PER_SHOT = 5
MAX_LINE_LENGTH = 30
MIN_BEAT_SECONDS = 1.2
MAX_BEAT_SECONDS = 2.8
SHOT_SIZES = {
    "extreme_wide": "大远景",
    "wide": "远景",
    "full": "全景",
    "medium": "中景",
    "medium_close": "近景",
    "close_up": "特写",
    "extreme_close_up": "大特写",
    "over_the_shoulder": "过肩",
}
CLOSE_SIZES = ("medium_close", "close_up", "extreme_close_up")
CAMERA_MOVES = {
    "static": "固定",
    "dolly_in": "推",
    "dolly_out": "拉",
    "pan": "横摇",
    "tilt": "纵摇",
    "track": "跟拍",
    "arc": "环绕",
    "crane": "升降",
    "handheld": "手持",
}


def beat_count(seconds: float) -> int:
    """About one beat every two seconds."""
    return max(1, round(seconds / 2))


@dataclass(slots=True)
class ShotList:
    shots: list[dict]
    film_prompt: str = ""
    warnings: list[str] = field(default_factory=list)
    shot_seconds: int = DEFAULT_SHOT_SECONDS

    @property
    def timing(self):
        return shot_timing(self.shot_seconds)

    @property
    def count(self) -> int:
        return len(self.shots)

    @property
    def seconds(self) -> float:
        return self.count * self.timing.duration

    def to_dict(self) -> dict:
        timing = self.timing
        return {
            "filmPrompt": self.film_prompt,
            "shotFrames": timing.frames,
            "shotSeconds": timing.duration,
            "requestedSeconds": timing.seconds,
            "count": self.count,
            "seconds": round(self.seconds, 3),
            "shots": self.shots,
            "warnings": self.warnings,
        }

    @classmethod
    def from_dict(cls, payload: dict) -> "ShotList":
        timing = shot_timing(payload.get("requestedSeconds") or DEFAULT_SHOT_SECONDS)
        return cls(
            shots=payload.get("shots") or [],
            film_prompt=payload.get("filmPrompt") or "",
            warnings=payload.get("warnings") or [],
            shot_seconds=timing.seconds,
        )


def _beats(value, timing, where: str) -> list[dict]:
    beats = require_list(value, f"{where}.beats", min_length=1)
    out, cursor = [], 0.0
    for index, beat in enumerate(beats):
        if not isinstance(beat, dict):
            raise ValueError(f"{where}.beats[{index}] must be an object")
        t0 = beat.get("t0")
        t1 = beat.get("t1")
        for name, number in (("t0", t0), ("t1", t1)):
            if isinstance(number, bool) or not isinstance(number, (int, float)):
                raise ValueError(f"{where}.beats[{index}].{name} must be a number")
        if abs(float(t0) - cursor) > 0.06:
            raise ValueError(
                f"{where}.beats[{index}].t0 is {t0}, expected {cursor:.2f}: beats are contiguous"
            )
        length = float(t1) - float(t0)
        if not MIN_BEAT_SECONDS <= length <= MAX_BEAT_SECONDS:
            raise ValueError(
                f"{where}.beats[{index}] lasts {length:.2f}s; each beat is "
                f"{MIN_BEAT_SECONDS}–{MAX_BEAT_SECONDS:.1f}s"
            )
        action = require_text(beat.get("action"), f"{where}.beats[{index}].action")
        camera = str(beat.get("camera") or "").strip()
        out.append({"t0": round(float(t0), 6), "t1": round(float(t1), 6), "action": action, "camera": camera})
        cursor = float(t1)
    if abs(cursor - timing.duration) > 0.08:
        raise ValueError(f"{where}.beats end at {cursor:.2f}s; the shot is {timing.duration:.2f}s long")
    return out


def validate(payload: dict, chain, shot_seconds: int = DEFAULT_SHOT_SECONDS) -> ShotList:
    """Validate a storyboard written from the script, without any world."""
    timing = shot_timing(shot_seconds)
    film_prompt = require_text(payload.get("filmPrompt"), "filmPrompt")
    shots = require_list(payload.get("shots"), "shots", min_length=1)
    plots = {plot["plotId"]: plot for plot in chain.plots}
    locations = {row["name"] for row in chain.locations}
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
            raise ValueError(
                f"{where} goes back to beat {plot_id} after {previous_plot}; shots run in film order"
            )
        if plot_id > previous_plot + 1:
            raise ValueError(f"{where} skips from beat {previous_plot} to {plot_id}; every beat needs a shot")
        previous_plot = plot_id
        per_plot[plot_id] = per_plot.get(plot_id, 0) + 1
        plot = plots[plot_id]

        location = str(shot.get("location") or plot["location"]).strip()
        if location not in locations:
            raise ValueError(f"{where}.location {location!r} is not a location of the film")
        shot["location"] = location
        shot["shotSize"] = _one_of(shot.get("shotSize"), SHOT_SIZES, f"{where}.shotSize")
        shot["cameraMove"] = _one_of(shot.get("cameraMove"), CAMERA_MOVES, f"{where}.cameraMove")
        lens = shot.get("lens", 35)
        if isinstance(lens, bool) or not isinstance(lens, (int, float)) or not 12 <= lens <= 200:
            raise ValueError(f"{where}.lens must be a focal length in mm (12..200)")
        shot["lens"] = int(lens)
        shot["cameraNote"] = require_text(shot.get("cameraNote"), f"{where}.cameraNote")
        shot["ffDesc"] = require_text(shot.get("ffDesc"), f"{where}.ffDesc")
        shot["beats"] = _beats(shot.get("beats"), timing, where)

        cast = require_list(shot.get("cast", []), f"{where}.cast")
        outside = [name for name in cast if name not in plot["involvedCharacters"]]
        if outside:
            raise ValueError(
                f"{where}.cast {outside} are not in beat {plot_id} ({plot['involvedCharacters']})"
            )
        if not cast:
            warnings.append(f"{where} names no cast")
        props = require_list(shot.get("props", []), f"{where}.props")
        outside = [name for name in props if name not in plot.get("keyProps", [])]
        if outside:
            raise ValueError(f"{where}.props {outside} are not key props of beat {plot_id}")

        dialogue = require_list(shot.get("dialogue", []), f"{where}.dialogue")
        if len(dialogue) > MAX_LINES_PER_SHOT:
            raise ValueError(
                f"{where} has {len(dialogue)} lines; a {timing.seconds}s shot holds at most "
                f"{MAX_LINES_PER_SHOT}"
            )
        for d_index, line in enumerate(dialogue):
            speaker = require_text(
                line.get("character") if isinstance(line, dict) else None,
                f"{where}.dialogue[{d_index}].character",
            )
            text = require_text(line.get("line"), f"{where}.dialogue[{d_index}].line")
            if speaker not in cast:
                raise ValueError(f"{where}.dialogue[{d_index}]: {speaker!r} speaks but is not in frame")
            if len(text) > MAX_LINE_LENGTH:
                warnings.append(f"{where}.dialogue[{d_index}] is {len(text)} characters long")
            # Optional timing: a line placed in the shot's own clock lets a multi-window
            # shot send only the lines spoken in that window.
            if isinstance(line, dict) and (line.get("t0") is not None or line.get("t1") is not None):
                t0, t1 = line.get("t0"), line.get("t1")
                for name, number in (("t0", t0), ("t1", t1)):
                    if isinstance(number, bool) or not isinstance(number, (int, float)):
                        raise ValueError(f"{where}.dialogue[{d_index}].{name} must be a number")
                if not 0 <= float(t0) < float(t1) <= timing.duration + 0.06:
                    raise ValueError(
                        f"{where}.dialogue[{d_index}] runs {t0}-{t1}s; the shot is 0-{timing.duration:.2f}s"
                    )
                line = {**line, "t0": round(float(t0), 6), "t1": round(float(t1), 6)}
                dialogue[d_index] = line

        prop_states = {name: plot.get("propStates", {}).get(name, "") for name in props}
        shot.update(
            {
                "cast": cast,
                "props": props,
                "dialogue": dialogue,
                "startTime": round(index * timing.duration, 6),
                "shotFrames": timing.frames,
                "timeOfDay": plot.get("timeOfDay", ""),
                "atmosphere": plot["atmosphere"],
                "locationState": plot.get("locationState", ""),
                "propStates": {k: v for k, v in prop_states.items() if v},
                # The reference prompt uses this summary. Beats define the timing.
                "motionDesc": "；".join(beat["action"] for beat in shot["beats"]),
            }
        )

    if previous_plot != len(plots):
        raise ValueError(f"the shot list ends at beat {previous_plot}; it must reach beat {len(plots)}")
    crowded = [plot_id for plot_id, count in per_plot.items() if count > MAX_SHOTS_PER_PLOT]
    if crowded:
        raise ValueError(f"beats {crowded} have more than {MAX_SHOTS_PER_PLOT} shots")

    for index, shot in enumerate(shots):
        previous = shots[index - 1] if index else None
        same = previous is not None and previous["plotId"] == shot["plotId"]
        shot["continuesPrevious"] = bool(same and previous["shotSize"] == shot["shotSize"])
        shot["isNewCamera"] = not shot["continuesPrevious"]
    return ShotList(shots=shots, film_prompt=film_prompt, warnings=warnings, shot_seconds=timing.seconds)


def _one_of(value, options: dict, where: str) -> str:
    value = require_text(value, where)
    if value not in options:
        raise ValueError(f"{where} must be one of {sorted(options)}, got {value!r}")
    return value


__all__ = [
    "CLOSE_SIZES",
    "CAMERA_MOVES",
    "MAX_SHOTS_PER_PLOT",
    "SHOT_SIZES",
    "ShotList",
    "beat_count",
    "validate",
]
