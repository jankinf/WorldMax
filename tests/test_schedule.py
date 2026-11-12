"""Offline tests for the visibility scheduler and its two anchor roles.

    python3 tests/test_schedule.py

No renderer and no model are called: the boundary measurements are replaced by
synthetic scores. What is exercised is the part that decides ordering and hands
the predecessor's last frame to the successor: the three-way mode, the wave
levels, and whether that frame opens the next clip or only travels beside it.
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agents.video_producer import agent, schedule  # noqa: E402
from core import video  # noqa: E402
from core.config import ANCHOR_KEYFRAME, ANCHOR_REFERENCE  # noqa: E402


class FakeJob:
    def shot_dir(self, idx: int) -> Path:
        return Path(f"/shots/shot_{idx:03d}")


def test_modes() -> None:
    assert schedule.mode_of(0.0) == schedule.MODE_PARALLEL
    assert schedule.mode_of(schedule.TAU_PARALLEL) == schedule.MODE_PARALLEL
    assert schedule.mode_of(0.4) == schedule.MODE_ANCHOR
    assert schedule.mode_of(schedule.TAU_SERIAL) == schedule.MODE_SERIAL
    assert schedule.anchor_role(schedule.MODE_SERIAL) == ANCHOR_KEYFRAME
    assert schedule.anchor_role(schedule.MODE_ANCHOR) == ANCHOR_REFERENCE
    try:
        schedule.anchor_role(schedule.MODE_PARALLEL)
        raise AssertionError("a parallel boundary has no anchor role")
    except ValueError:
        pass
    print("modes: three bands, two roles")


def test_levels_and_roles(monkeypatch) -> None:
    scores = {(0, 1): 0.4, (1, 2): 0.0, (2, 3): 0.8}

    def measure(shot_dir: Path, duration: float) -> dict:
        idx = int(Path(shot_dir).name.rsplit("_", 1)[-1])
        return {"first": {"marker": idx}, "last": {"marker": idx}}

    def overlap(before: dict, after: dict) -> dict:
        score = scores[(before["marker"], after["marker"])]
        return {"score": score, "shared": [], "only_before": [], "only_after": []}

    monkeypatch.setattr(schedule, "measure", measure)
    monkeypatch.setattr(schedule, "overlap", overlap)
    shots = [{"idx": index} for index in range(4)]
    plan = schedule.plan(shots, FakeJob(), 5.0, report=lambda _: None)

    modes = [b["mode"] for b in plan["boundaries"]]
    roles = [b["role"] for b in plan["boundaries"]]
    assert modes == [schedule.MODE_ANCHOR, schedule.MODE_PARALLEL, schedule.MODE_SERIAL], modes
    assert roles == [ANCHOR_REFERENCE, None, ANCHOR_KEYFRAME], roles
    # The free cut starts a new chain at wave 0; it does not inherit its predecessor's level.
    assert plan["levels"] == [[0, 2], [1, 3]], plan["levels"]
    print("levels: anchor waits, free resets to 0, serial waits")


def test_missing_entities_falls_back_to_reference(monkeypatch) -> None:
    def measure(shot_dir: Path, duration: float) -> dict:
        raise FileNotFoundError("entities.json missing")

    monkeypatch.setattr(schedule, "measure", measure)
    shots = [{"idx": 0}, {"idx": 1}]
    plan = schedule.plan(shots, FakeJob(), 5.0, report=lambda _: None)
    boundary = plan["boundaries"][0]
    assert boundary["mode"] == schedule.MODE_SERIAL
    assert boundary["role"] == ANCHOR_REFERENCE, boundary
    assert plan["levels"] == [[0], [1]]
    print("fallback: order the shots, but do not make the frame their opening")


def test_attachment_order(tmp: Path) -> None:
    reference = tmp / "reference.png"
    anchor = tmp / "last_frame.png"
    sheet = tmp / "sheet.png"
    for path in (reference, anchor, sheet):
        path.write_bytes(b"x")

    serial = video._boundary_images(reference, anchor, ANCHOR_KEYFRAME, [sheet])
    assert serial == [anchor, reference, sheet], serial
    anchor_mode = video._boundary_images(reference, anchor, ANCHOR_REFERENCE, [sheet])
    assert anchor_mode == [reference, anchor, sheet], anchor_mode
    free = video._boundary_images(reference, None, ANCHOR_REFERENCE, [sheet])
    assert free == [reference, sheet], free
    print("attachment: serial opens on the predecessor, anchor keeps its own frame first")


def test_prompt_legend() -> None:
    shot = {"shotSize": "wide"}
    identity = [{"kind": "character", "subjects": ["老周"]}]

    serial = agent.prompt_for(shot, identity=identity, anchor=Path("/x/last.png"),
                              anchor_role=ANCHOR_KEYFRAME)
    assert "Picture 1（上一镜的真实末帧，本镜首帧）" in serial, serial
    assert "Picture 2（本镜首帧参考，仅作外观）" in serial, serial
    assert "Picture 3（人物参考" in serial, serial

    anchor = agent.prompt_for(shot, identity=identity, anchor=Path("/x/last.png"),
                              anchor_role=ANCHOR_REFERENCE)
    assert "Picture 1（本镜首帧参考）" in anchor, anchor
    assert "Picture 2（上一镜的真实末帧，仅作外观参考）" in anchor, anchor
    assert "Picture 3（人物参考" in anchor, anchor

    # From window 1 on the first picture is the previous window's last frame.
    continued = agent.prompt_for(shot, identity=identity, window=1, window_start=5.0,
                                 window_seconds=5.0, window_count=2,
                                 anchor=Path("/x/last.png"), anchor_role=ANCHOR_KEYFRAME)
    assert "Picture 1（上一段的最后一帧）" in continued, continued
    assert "Picture 2（本镜首帧参考，仅作外观）" in continued, continued
    assert "Picture 3（人物参考" in continued, continued

    continued_anchor = agent.prompt_for(shot, identity=identity, window=1, window_start=5.0,
                                        window_seconds=5.0, window_count=2,
                                        anchor=Path("/x/last.png"),
                                        anchor_role=ANCHOR_REFERENCE)
    assert "Picture 1（上一段的最后一帧）" in continued_anchor, continued_anchor
    assert "Picture 2（上一镜的真实末帧，仅作外观参考）" in continued_anchor, continued_anchor
    print("legend: picture numbers follow the attachment order in both roles")


def main() -> int:
    class MonkeyPatch:
        def __init__(self):
            self.undo = []

        def setattr(self, target, name, value):
            self.undo.append((target, name, getattr(target, name)))
            setattr(target, name, value)

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            for target, name, value in reversed(self.undo):
                setattr(target, name, value)

    test_modes()
    with MonkeyPatch() as patch:
        test_levels_and_roles(patch)
    with MonkeyPatch() as patch:
        test_missing_entities_falls_back_to_reference(patch)
    with tempfile.TemporaryDirectory(prefix="worldmax-schedule-") as tmp:
        test_attachment_order(Path(tmp))
    test_prompt_legend()
    print("ALL SCHEDULE TESTS PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())