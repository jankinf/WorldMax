"""Which shots may be rendered at the same time, decided from what the world shows.

Prior agentic pipelines infer dependencies from prose: an LLM reads shot descriptions
and guesses a parent camera. With a world the same question is measurable. Every
registered entity has a name and a screen footprint at every instant, so for two
adjacent shots we can ask a question no text pipeline can answer:

    do these two shots show the same *things*?

That is the whole idea. If the last second of shot A and the first second of shot B
contain the same people, props and set pieces, a viewer compares them across the cut and
an independently generated B drifts away from A. Those two must be joined: B is rendered
after A and receives A's generated last frame as an appearance reference. If the two
shots show different things — a different place, or the opposite wall — nothing is
compared, and they can be rendered in parallel.

The score is an overlap of entity sets, not of pixels:

    O(A,B) = Σ w_e·1[e ∈ E_A ∩ E_B] / Σ w_e·1[e ∈ E_A ∪ E_B]

An entity counts as present when it is visible at any sample in the boundary second:
the viewer has seen it just before or just after the cut, which is when the comparison
happens. Weights favour what the eye tracks — a character over a prop over the room.

An ordered boundary uses the earlier shot's last frame in one of two ways. Above the
serial threshold the two sides share most of their foreground, so the frame becomes the
successor's opening frame and the cut continues the pixels the viewer just saw. In the
anchor band the frame is only appearance evidence: the successor still opens on its own
repainted first frame, so its intended viewpoint survives the cut. Both roles wait for
the frame; only the serial one starts from it.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Callable

from core import render
from core.config import ANCHOR_KEYFRAME, ANCHOR_REFERENCE

# Weights: a face drifts visibly, a held prop less, a wall hardly at all.
KIND_WEIGHT = {"character": 3.0, "prop": 2.0, "location": 0.5, "structure": 1.0}
PRESENCE = 0.2          # visible in at least one sample of the boundary second
TAU_SERIAL = 0.60       # at or above: same things on both sides -> render B after A
TAU_PARALLEL = 0.20     # below: nothing shared -> either order

# The mode names, defined once. A mode string that appears in two places and drifts
# in one of them turns the scheduler into a serial loop that still reports parallelism:
# an earlier revision compared against "free" while mode_of() returned "parallel", so
# every boundary advanced a wave and no two shots were ever rendered together.
MODE_PARALLEL = "parallel"
MODE_ANCHOR = "anchor"
MODE_SERIAL = "serial"
# A boundary in one of these modes reads the earlier shot's generated last frame, so the
# later shot cannot start until the earlier one has finished.
SERIAL_MODES = frozenset({MODE_ANCHOR, MODE_SERIAL})
# Ordered boundaries use the earlier shot's last frame differently: ``serial`` makes it
# the successor's opening frame, ``anchor`` only an appearance reference. Both wait for
# the frame; only ``serial`` starts from it.
KEYFRAME_MODES = frozenset({MODE_SERIAL})

# Five samples inside each one-second boundary is enough to catch an entity that
# crosses the cut and cheap enough to run before any generation is billed.
BOUNDARY_TIMES = (0.0, 0.25, 0.5, 0.75, 1.0)
SAMPLES = 5


def _boundary_times(duration: float, edge: str) -> list[float]:
    step = 1.0 / max(1, SAMPLES - 1)
    if edge == "last":
        start = max(0.0, duration - 1.0)
    else:
        start = 0.0
    return [round(min(duration, start + index * step), 6) for index in range(SAMPLES)]


def _visible(rows: list[list[dict]]) -> dict[str, dict]:
    """Fold per-sample entity rows into ``{name: {fraction, area, kind}}``."""
    seen: dict[str, dict] = {}
    for sample in rows:
        for row in sample:
            entry = seen.setdefault(row["name"], {"hits": 0, "area": 0.0, "kind": row.get("kind") or ""})
            if row.get("visible"):
                entry["hits"] += 1
                entry["area"] = max(entry["area"], float(row.get("area") or 0.0))
    total = max(1, len(rows))
    return {name: {"fraction": entry["hits"] / total, "area": entry["area"],
                   "kind": entry["kind"] or ""} for name, entry in seen.items()}


def measure(shot_dir: Path, duration: float) -> dict:
    """What this shot shows in its first second and in its last second."""
    first = render.sample_entities(shot_dir, _boundary_times(duration, "first"))
    last = render.sample_entities(shot_dir, _boundary_times(duration, "last"))
    return {"first": _visible(first), "last": _visible(last)}


def overlap(before: dict, after: dict) -> dict:
    """Element overlap of two boundary sets, with the reasoning kept for the log."""
    ea = {name for name, row in before.items() if row["fraction"] >= PRESENCE}
    eb = {name for name, row in after.items() if row["fraction"] >= PRESENCE}
    shared, union = ea & eb, ea | eb

    def weight(name: str) -> float:
        kind = (before.get(name) or after.get(name) or {}).get("kind", "")
        area = max((before.get(name) or {}).get("area", 0.0), (after.get(name) or {}).get("area", 0.0))
        return KIND_WEIGHT.get(kind, 1.0) * (1.0 + math.log1p(area * 20.0))

    numerator = sum(weight(name) for name in shared)
    denominator = sum(weight(name) for name in union) or 1.0
    score = numerator / denominator
    return {"score": round(score, 4), "shared": sorted(shared),
            "only_before": sorted(ea - eb), "only_after": sorted(eb - ea)}


def mode_of(score: float) -> str:
    if score >= TAU_SERIAL:
        return MODE_SERIAL
    if score <= TAU_PARALLEL:
        return MODE_PARALLEL
    return MODE_ANCHOR


def anchor_role(mode: str) -> str:
    """How the earlier shot's last frame is used at a boundary of this mode.

    Ordered boundaries read the same frame but put it in different places: a
    ``serial`` cut starts the successor from it, an ``anchor`` cut only carries it
    as appearance evidence. Raising on a non-ordered mode keeps a typo from quietly
    turning a parallel boundary into a conditioned one.
    """
    if mode in KEYFRAME_MODES:
        return ANCHOR_KEYFRAME
    if mode in SERIAL_MODES:
        return ANCHOR_REFERENCE
    raise ValueError(f"{mode!r} is not an ordered boundary mode")


def plan(shots: list[dict], job, duration: float,
         report: Callable[[str], None] = print) -> dict:
    """Measure every boundary and turn the scores into render levels.

    ``levels`` is a list of waves: every shot in a wave may be rendered at once, and a
    wave starts only after the one before it finished. A boundary in ``serial`` or
    ``anchor`` mode hands the earlier shot's generated last frame to the later one;
    ``role`` says whether that frame is the later shot's opening keyframe or only an
    appearance reference. Because the frame must already exist in either case, both
    roles advance a wave.
    """
    boundaries: list[dict] = []
    measured: list[dict] = []
    for shot in shots:
        try:
            measured.append(measure(job.shot_dir(shot["idx"]), duration))
        except Exception as exc:                    # no entities(): stay safe, go serial
            report(f"[schedule] shot {shot['idx']:03d}: cannot read entities "
                   f"({type(exc).__name__}: {exc}); treating every boundary as serial")
            measured.append(None)

    for index in range(len(shots) - 1):
        before, after = measured[index], measured[index + 1]
        if before is None or after is None:
            result = {"score": 1.0, "shared": [], "only_before": [], "only_after": [],
                      "reason": "entities unavailable"}
        else:
            result = overlap(before["last"], after["first"])
            result["reason"] = ""
        mode = mode_of(result["score"])
        # Unknown entities still force ordering, but there is no evidence that the two
        # shots should share an opening frame, so the fallback keeps the weaker role.
        # A parallel boundary has no anchor at all.
        if before is None or after is None:
            role = ANCHOR_REFERENCE
        elif mode in SERIAL_MODES:
            role = anchor_role(mode)
        else:
            role = None
        result.update({"before": shots[index]["idx"], "after": shots[index + 1]["idx"],
                       "mode": mode, "role": role})
        boundaries.append(result)
        report(f"[schedule] shot {result['before']:03d} -> {result['after']:03d}: "
               f"O={result['score']:.3f} {result['mode']}"
               + (f" ({result['role']})" if result["role"] else "")
               + (f"  shared={result['shared']}" if result["shared"] else "  (nothing shared)"))

    levels: list[list[int]] = []
    level_of: dict[int, int] = {}
    for index, shot in enumerate(shots):
        # A serial or anchor boundary both read the earlier shot's *generated* last
        # frame, which does not exist until that shot has been rendered. They therefore
        # share the same ordering constraint; they differ only in what the frame is used
        # for (a first keyframe versus an appearance reference). A parallel boundary
        # shares nothing with its predecessor, so its shot joins the same wave.
        ordered = index > 0 and boundaries[index - 1]["mode"] in SERIAL_MODES
        level = (level_of[shots[index - 1]["idx"]] + 1) if ordered else 0
        level_of[shot["idx"]] = level
        while len(levels) <= level:
            levels.append([])
        levels[level].append(shot["idx"])
    return {"boundaries": boundaries, "levels": levels}


__all__ = ["ANCHOR_KEYFRAME", "ANCHOR_REFERENCE", "KIND_WEIGHT", "KEYFRAME_MODES",
           "MODE_ANCHOR", "MODE_PARALLEL", "MODE_SERIAL", "PRESENCE", "SERIAL_MODES",
           "TAU_PARALLEL", "TAU_SERIAL", "anchor_role", "measure", "mode_of", "overlap", "plan"]
