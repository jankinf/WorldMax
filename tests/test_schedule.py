"""Offline tests for the visibility scheduler and its prompt roles.

    python3 tests/test_schedule.py

No renderer and no model are called: the boundary measurements are replaced by
synthetic scores. What is exercised is the part that decides ordering and tells
the video model how to use the predecessor's last frame: the three-way mode, the
wave levels, and the prompt legend. Both ordered roles attach that frame as the
same extra reference image; only the prompt states whether the opening frame must
continue it or merely match its appearance.
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agents.video_producer import agent, schedule  # noqa: E402
from core.config import ANCHOR_ALIGN, ANCHOR_REFERENCE, Settings  # noqa: E402


class FakeJob:
    def shot_dir(self, idx: int) -> Path:
        return Path(f"/shots/shot_{idx:03d}")


def test_modes() -> None:
    assert schedule.mode_of(0.0) == schedule.MODE_PARALLEL
    assert schedule.mode_of(schedule.TAU_PARALLEL) == schedule.MODE_PARALLEL
    assert schedule.mode_of(0.4) == schedule.MODE_ANCHOR
    assert schedule.mode_of(schedule.TAU_SERIAL) == schedule.MODE_SERIAL
    assert schedule.anchor_role(schedule.MODE_SERIAL) == ANCHOR_ALIGN
    assert schedule.anchor_role(schedule.MODE_ANCHOR) == ANCHOR_REFERENCE
    try:
        schedule.anchor_role(schedule.MODE_PARALLEL)
        raise AssertionError("a parallel boundary has no prompt role")
    except ValueError:
        pass
    print("modes: three bands, two prompt roles")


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
    assert roles == [ANCHOR_REFERENCE, None, ANCHOR_ALIGN], roles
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
    print("fallback: order the shots, but do not demand first-frame alignment")


def test_prompt_legend() -> None:
    shot = {"shotSize": "wide"}
    identity = [{"kind": "character", "subjects": ["老周"]}]

    serial = agent.prompt_for(shot, identity=identity, anchor=Path("/x/last.png"),
                              anchor_role=ANCHOR_ALIGN)
    assert "Picture 1（上一镜的真实末帧）" in serial, serial
    assert "必须与这一帧对齐" in serial, serial
    assert "Picture 2（本镜首帧参考，仅作外观）" in serial, serial
    assert "Picture 3（人物参考" in serial, serial

    anchor = agent.prompt_for(shot, identity=identity, anchor=Path("/x/last.png"),
                              anchor_role=ANCHOR_REFERENCE)
    assert "Picture 1（上一镜的真实末帧，仅作外观参考）" in anchor, anchor
    assert "Picture 2（本镜首帧参考）" in anchor, anchor
    assert "Picture 3（人物参考" in anchor, anchor

    # From window 1 on the first picture is the previous window's last frame; the
    # cross-shot frame is not attached there, so the legend does not name it.
    continued = agent.prompt_for(shot, identity=identity, window=1, window_start=5.0,
                                 window_seconds=5.0, window_count=2,
                                 anchor=Path("/x/last.png"), anchor_role=ANCHOR_ALIGN)
    assert "Picture 1（上一段的最后一帧）" in continued, continued
    assert "Picture 2（本镜首帧参考，仅作外观）" in continued, continued
    assert "Picture 3（人物参考" in continued, continued
    assert "上一镜的真实末帧" not in continued, continued

    # A shot with no incoming anchor attaches no extra frame before its window.
    first = agent.prompt_for(shot, identity=identity, window=1, window_start=5.0,
                             window_seconds=5.0, window_count=2)
    assert "Picture 1（上一段的最后一帧）" in first, first
    assert "Picture 2（人物参考" in first, first
    print("legend: picture numbers follow the attachment order in both roles")


def test_run_wires_roles(tmp: Path, monkeypatch) -> None:
    """The producer hands each shot the frame and the prompt role the plan assigned."""
    scores = {(0, 1): 0.4, (1, 2): 0.0, (2, 3): 0.8}

    def measure(shot_dir: Path, duration: float) -> dict:
        idx = int(Path(shot_dir).name.rsplit("_", 1)[-1])
        return {"first": {"marker": idx}, "last": {"marker": idx}}

    def overlap(before: dict, after: dict) -> dict:
        score = scores[(before["marker"], after["marker"])]
        return {"score": score, "shared": [], "only_before": [], "only_after": []}

    class Job:
        def __init__(self, root: Path):
            self.root = root
            self.marks = []

        def shot_dir(self, idx: int) -> Path:
            path = self.root / f"shot_{idx:03d}"
            path.mkdir(exist_ok=True)
            return path

        def progress(self, *args) -> None:
            pass

        def mark(self, *args, **kwargs) -> None:
            self.marks.append((args, kwargs))

    calls = []

    class FakeWorker:
        def __init__(self, settings, report):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            pass

        def render(self, job, shot, style, film_prompt, anchor=None, anchor_role="reference"):
            calls.append((shot["idx"], anchor.name if anchor else None, anchor_role))
            return {"idx": shot["idx"]}

    monkeypatch.setattr(schedule, "measure", measure)
    monkeypatch.setattr(schedule, "overlap", overlap)
    monkeypatch.setattr(agent, "VideoWorker", FakeWorker)

    shots = [{"idx": index, "shotSize": "wide"} for index in range(4)]
    shot_list = SimpleNamespace(shots=shots, film_prompt="")
    job = Job(tmp)
    for shot in shots:
        out = job.shot_dir(shot["idx"])
        (out / "proxy.mp4").write_bytes(b"x")
        (out / "reference.png").write_bytes(b"x")
        (out / "last_frame.png").write_bytes(b"x")

    settings = Settings.load()
    settings.video_backend = "api"
    records = agent.run(settings, job, SimpleNamespace(script={}), shot_list,
                        report=lambda _: None)

    assert len(records) == 4
    assert set(calls) == {
        (0, None, ANCHOR_REFERENCE),
        (1, "last_frame.png", ANCHOR_REFERENCE),
        (2, None, ANCHOR_REFERENCE),
        (3, "last_frame.png", ANCHOR_ALIGN),
    }, calls
    # Job.mark replaces the stage entry, so only the last write survives.
    final = job.marks[-1][1]
    assert final["done"] == 4
    assert [row["mode"] for row in final["schedule"]["boundaries"]] == ["anchor", "parallel", "serial"]
    assert all(row["reason"] == "" for row in final["schedule"]["boundaries"])
    assert final["schedule"]["levels"] == [[0, 2], [1, 3]], final
    print("run: anchors and prompt roles follow the plan")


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
    test_prompt_legend()
    with tempfile.TemporaryDirectory(prefix="worldmax-run-") as tmp:
        with MonkeyPatch() as patch:
            test_run_wires_roles(Path(tmp), patch)
    print("ALL SCHEDULE TESTS PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())