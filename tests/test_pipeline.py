"""Offline test of the pipeline's orchestration.

No model is called: every agent stage is replaced by a stub that writes the
files the next stage reads. What is exercised is the pipeline itself — the
stage ledger, the status machine, failure recording, resume-after-failure, and
the final join — which is the part that has to be trustworthy when nobody is
watching.

    uv run --locked pytest tests/test_pipeline.py
"""

from __future__ import annotations

import io
import json
import subprocess
import sys
import tempfile
import types
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from PIL import Image  # noqa: E402

import worldmax.app.pipeline as pipeline  # noqa: E402
import worldmax.agents.reference_assets as reference_assets  # noqa: E402
import worldmax.agents.script_writer as script_writer  # noqa: E402
import worldmax.agents.storyboard as storyboard  # noqa: E402
import worldmax.agents.video_producer as video_producer  # noqa: E402
import worldmax.agents.world_coder as world_coder  # noqa: E402
from worldmax.core import ffmpeg  # noqa: E402
from worldmax.core.config import FRAMES, Settings, check_video  # noqa: E402
from worldmax.core.job import Job  # noqa: E402

BEATS = [
    (1, "setup", "钟表店", "清晨"),
    (2, "midpoint", "钟表店", "正午"),
    (3, "resolution", "钟表店", "深夜"),
]


def chain_payload() -> dict:
    return {
        "script": {
            "title": "测试片", "logline": "一个测试", "toneAndTheme": "", "stylePrompt": "cinematic realism",
            "visualStyle": "cinematic_realism", "genre": "modern_urban", "aspectRatio": "16:9",
            "globalCharacters": [{"name": "老周", "role": "主角", "appearance": "六十岁，灰外套", "personality": "沉默"}],
            "globalLocations": [{"name": "钟表店", "description": "木柜台，挂钟墙"}],
            "globalProps": [{"name": "怀表", "description": "黄铜怀表"}],
        },
        "storyArc": {key: "x" for key in ("protagonist", "goal", "motivation", "conflict", "stakes",
                                          "turningPoint", "centralChoice", "characterArc", "ending")},
        "plots": [{
            "plotId": pid, "title": f"情节{pid}", "actionPrompt": "事件", "location": "钟表店",
            "timeOfDay": time_of_day, "involvedCharacters": ["老周"], "plotStage": stage,
            "atmosphere": "mysterious_eerie", "dialogueHint": "", "visualBeat": "",
            "emotionalIntensity": 5, "keyProps": ["怀表"], "propStates": {},
            "locationState": "", "goal": "g", "obstacle": "o", "choice": "c", "consequence": "r",
        } for pid, stage, _, time_of_day in BEATS],
        "relationships": [
            {"fromPlotId": 1, "toPlotId": 2, "type": "causes", "note": ""},
            {"fromPlotId": 2, "toPlotId": 3, "type": "causes", "note": ""},
            {"fromPlotId": 1, "toPlotId": 2, "type": "setup_payoff", "note": ""},
            {"fromPlotId": 1, "toPlotId": 3, "type": "setup_payoff", "note": ""},
        ],
    }


def make_clip(path: Path, frames: int = FRAMES) -> Path:
    """A real 960x544 clip of ``frames`` frames with audio — what a proxy looks like."""
    path.parent.mkdir(parents=True, exist_ok=True)
    seconds = f"{frames / 24:.3f}"
    subprocess.run([
        "ffmpeg", "-v", "error", "-y",
        "-f", "lavfi", "-i", f"testsrc2=size=960x544:rate=24:duration={seconds}",
        "-f", "lavfi", "-i", f"anullsrc=r=32000:cl=mono:d={seconds}",
        "-map", "0:v", "-map", "1:a", "-frames:v", str(frames), "-t", seconds,
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-ar", "32000", "-ac", "1", str(path),
    ], check=True)
    check_video(path, frames=frames)
    return path


# ----------------------------------------------------------------------------- stubs


def stub_script(job, **_):
    from worldmax.agents.script_writer.plot_models import PlotChain
    from worldmax.core.jsonutil import write_json

    chain = PlotChain.from_dict(chain_payload())
    write_json(job.plot_chain_path, chain.to_dict())
    screenplay = types.SimpleNamespace(scenes=[
        {"plotId": plot["plotId"], "sceneHeading": "内景", "synopsis": "s", "actionBlock": "走。",
         "dialogues": []} for plot in chain.plots])
    write_json(job.screenplay_path, {"title": chain.title, "logline": chain.script["logline"],
                                     "genreNote": "", "characters": chain.characters,
                                     "scenes": screenplay.scenes})
    job.mark("script", beats=len(chain.plots))
    return chain, screenplay


def stub_world(job, chain, settings, shot_list=None, report=print):
    from worldmax.core.jsonutil import write_json
    write_json(job.world_manifest_path, {"units": "metres", "up": "y", "locations": [], "characters": [],
                                         "props": []})
    job.mark("world", modules=3)
    return {"locations": [], "characters": [], "props": []}


def stub_storyboard(job, chain, screenplay, *, target_shots, settings, report):
    from worldmax.core.config import shot_timing
    from worldmax.core.jsonutil import write_json
    timing = shot_timing(settings.shot_seconds)
    n = max(1, round(timing.duration / 2))
    step = timing.duration / n
    shots = []
    for index in range(3):
        plot = chain.plots[index]
        shots.append({"idx": index, "plotId": plot["plotId"], "location": plot["location"],
                      "shotSize": "wide", "cameraMove": "static", "lens": 35,
                      "cameraNote": "front", "ffDesc": "f", "motionDesc": "m", "cast": ["老周"],
                      "startTime": round(index * timing.duration, 6), "shotFrames": timing.frames,
                      "props": ["怀表"], "dialogue": [],
                      "beats": [{"t0": round(i * step, 3), "t1": round((i + 1) * step, 3),
                                 "action": "a", "camera": "c"} for i in range(n)],
                      "continuesPrevious": False})
    shots[1]["dialogue"] = [{"character": "老周", "line": "几点了？", "t0": 0.5, "t1": 2}]
    shots[2]["dialogue"] = [{"character": "老周", "line": "午夜。"}]
    write_json(job.shots_path, {"filmPrompt": "fp", "shots": shots})
    job.mark("storyboard", shots=len(shots))
    return storyboard.ShotList(shots=shots, shot_seconds=settings.shot_seconds)


def stub_assets(settings, job, chain, world, report):
    job.mark("assets", characters=1)
    return {"characters": {}, "locations": {}, "props": {}}


def stub_code_shots(job, chain, shot_list, settings, *, limit=None, report=print):
    for shot in shot_list.shots:
        if limit is not None and shot["idx"] >= limit:
            break
        job.progress("shots", shot["idx"], len(shot_list.shots))
        make_clip(job.shot_dir(shot["idx"]) / "proxy.mp4", shot.get("shotFrames", FRAMES))
    job.mark("shots", coded=len(shot_list.shots))
    return [{"idx": shot["idx"]} for shot in shot_list.shots]


def stub_references(settings, job, chain, shot_list, lib, report=print, world=None):
    ready = [shot for shot in shot_list.shots if (job.shot_dir(shot["idx"]) / "proxy.mp4").is_file()]
    for shot in ready:
        Image.new("RGB", (64, 36), "gray").save(job.shot_dir(shot["idx"]) / "reference.png")
    job.mark("references", done=len(ready))
    return []


def stub_video(settings, job, chain, shot_list, *, partial=False, report=print):
    records = []
    for shot in shot_list.shots:
        out = job.shot_dir(shot["idx"])
        if not (out / "proxy.mp4").is_file():
            if partial:
                continue
            raise RuntimeError(f"shot {shot['idx']} has no proxy")
        (out / "video.mp4").write_bytes((out / "proxy.mp4").read_bytes())
        records.append({"idx": shot["idx"]})
    job.mark("video", done=len(records))
    return records


@pytest.fixture(autouse=True)
def offline_pipeline(monkeypatch):
    monkeypatch.setattr(script_writer, "run", stub_script)
    monkeypatch.setattr(world_coder, "build_world", stub_world)
    monkeypatch.setattr(storyboard, "run", stub_storyboard)
    monkeypatch.setattr(reference_assets, "build_library", stub_assets)
    monkeypatch.setattr(world_coder, "code_shots", stub_code_shots)
    monkeypatch.setattr(reference_assets, "run", stub_references)
    monkeypatch.setattr(video_producer, "run", stub_video)
    monkeypatch.setattr(pipeline, "preflight", lambda settings, mode="full": [])


# ----------------------------------------------------------------------------- tests


def completed_job(outputs: Path, settings: Settings) -> Job:
    final = pipeline.run("测试创意", settings=settings, outputs=outputs,
                         params={"plots": 3, "shots": 3}, report=lambda line: None)
    check_video(final, frames=FRAMES * 3)
    chain = json.loads((final.parents[1] / "script" / "plot_chain.json").read_text(encoding="utf-8"))
    assert len(chain["plots"]) == 3
    job = Job.open(final.parents[1])
    assert job.status["state"] == "done", job.status
    for stage in ("script", "world", "storyboard", "assets", "shots", "references", "video", "final"):
        assert job.done(stage), f"{stage} did not finish"
    print("happy path: 8 stages, 726-frame film, status done")
    return job


def test_happy_path_and_resume(tmp_path: Path, settings: Settings, monkeypatch) -> None:
    """A stage fails: the job records it, nothing downstream runs, and a resume finishes."""
    # Simulate a fresh run that dies in the shots stage by archiving shots and failing once.
    job = completed_job(tmp_path, settings)
    job.archive("shots")
    calls = {"n": 0}

    def failing(job, chain, shot_list, settings, *, limit=None, report=print):
        calls["n"] += 1
        job.progress("shots", 1, 3, "shot 001")
        raise RuntimeError("coder session lost")

    monkeypatch.setattr(world_coder, "code_shots", failing)
    try:
        pipeline.run(job=job, settings=settings, report=lambda line: None)
        raise AssertionError("the run should have failed")
    except RuntimeError as exc:
        assert "coder session lost" in str(exc)
    meta = job.meta
    assert meta["status"]["state"] == "failed", meta["status"]
    assert meta["status"]["stage"] == "shots", meta["status"]
    assert "resume with" in meta["status"]["detail"]
    assert not job.done("shots") and not job.done("video"), "a failed stage must not look finished"
    assert not job.lock_path.exists(), "the run lock must be released"
    assert not job.done("final")
    print("failure: stage recorded, downstream not run, lock released")

    monkeypatch.setattr(world_coder, "code_shots", stub_code_shots)
    final = pipeline.run(job=job, settings=settings, report=lambda line: None)
    check_video(final, frames=FRAMES * 3)
    assert job.status["state"] == "done", job.status
    assert calls["n"] == 1
    print("resume: failed stage redone, film completed")


def test_shot_limit_and_completion(tmp_path: Path, settings: Settings) -> None:
    outputs = tmp_path
    final = pipeline.run("试跑", settings=settings, outputs=outputs,
                         params={"plots": 3, "shots": 3, "shots_limit": 2}, report=lambda line: None)
    check_video(final, frames=FRAMES * 2)
    assert final.with_suffix(".srt").read_text(encoding="utf-8") == "1\n00:00:10,583 --> 00:00:12,083\n几点了？\n"
    job = Job.open(final.parents[1])
    assert job.params["shots_limit"] == 2
    print("shots-limit: film joined from 2 clips")

    args = ["--job", str(job.root)]
    for flags, expected in (([], 2), (["--all-shots"], None)):
        with redirect_stdout(io.StringIO()) as buf:
            pipeline.main([*args, *flags, "--dry-run"])
        assert json.loads(buf.getvalue())["params"]["shots_limit"] == expected
        assert job.params["shots_limit"] == 2
    with patch.object(pipeline, "preflight", return_value=["missing dependency"]):
        try:
            pipeline.run(job=job, settings=settings, params={"all_shots": True})
        except RuntimeError:
            assert job.params["shots_limit"] == 2
        else:
            raise AssertionError("preflight should stop the run")
    with redirect_stdout(io.StringIO()):
        pipeline.main([*args, "--all-shots"])
    assert job.params["shots_limit"] is None
    check_video(final, frames=FRAMES * 3)
    assert "00:00:20.167 --> 00:00:30.250\n午夜。" in final.with_suffix(".vtt").read_text(encoding="utf-8")
    print("shots-limit cleared: film completed with the third shot")
    messages = []
    final = pipeline.run(job=job, settings=settings, params={"shots_limit": 1}, report=messages.append)
    check_video(final, frames=FRAMES)
    assert not final.with_suffix(".srt").exists()
    assert job.meta["stages"]["references"]["done"] == 1
    assert job.meta["stages"]["video"]["done"] == 1
    assert (job.shot_dir(2) / "video.mp4").exists()
    assert "--all-shots" in messages[-1]
    print("existing project: only the first shot is selected, later clips are preserved")


def test_dry_run() -> None:
    resolved = pipeline.resolve_params({"plots": 3, "shots": 3}, {"shots": 4, "genre": None})
    assert resolved["shots"] == 4 and resolved["genre"] == "modern_urban"
    try:
        pipeline.resolve_params(None, {"plots": 2})
        raise AssertionError("two beats must be rejected")
    except ValueError:
        pass
    print("dry-run: parameter precedence and bounds")


def test_backend_preflight(tmp_path: Path) -> None:
    outputs = tmp_path
    assert Settings().video_backend == "api"
    local = pipeline.create("local project", outputs=outputs, params={"video_backend": "local"})
    legacy = pipeline.create("legacy project", outputs=outputs)

    with patch.object(pipeline, "preflight", return_value=["stop before generation"]) as check:
        for job, given, expected in ((local, None, "local"), (legacy, None, "api"),
                                     (local, {"video_backend": "api"}, "api")):
            try:
                pipeline.run(job=job, params=given, settings=Settings())
            except RuntimeError as exc:
                assert "stop before generation" in str(exc)
            else:
                raise AssertionError("run should stop at preflight")
            assert check.call_args.args[0].video_backend == expected

    with patch.object(Settings, "load", return_value=Settings()), \
            patch.object(pipeline, "preflight", return_value=[]) as check:
        output = io.StringIO()
        with redirect_stdout(output):
            pipeline.main(["--job", str(local.root), "--dry-run"])
        assert check.call_args.args[0].video_backend == "local"
        assert json.loads(output.getvalue())["video_backend"] == "local"

        output = io.StringIO()
        with redirect_stdout(output):
            pipeline.main(["API project", "--create-only", "--outputs", str(outputs)])
        created = Job.open(json.loads(output.getvalue())["job"])
        assert created.params["video_backend"] == "api"
    print("backend: API default, stored local backend, and explicit override checked before running")


def test_shot_length(settings: Settings) -> None:
    """A 5 s shot is one H3 window, a 15 s shot three; the film length follows."""
    for seconds, frames in ((5, 121), (15, 363)):
        with tempfile.TemporaryDirectory(prefix=f"worldmax-len-{seconds}-") as tmp:
            job = pipeline.create(f"长度测试 {seconds}",
                                  params={"plots": 3, "shots": 3, "shot_seconds": seconds},
                                  outputs=Path(tmp))
            final = pipeline.run(job=job, settings=settings, report=lambda *_: None)
            check_video(final, frames=3 * frames)
            shots = json.loads(job.shots_path.read_text(encoding="utf-8"))["shots"]
            assert shots[0]["shotFrames"] == frames, shots[0]["shotFrames"]
            assert abs(shots[0]["beats"][-1]["t1"] - frames / 24) < 0.1
            print(f"shot length {seconds}s: {3 * frames} frames")


def test_last_frame() -> None:
    """The last *video* frame, even when the audio track outlasts the picture.

    H3 writes generated sound whose container duration can be longer than the
    121-frame picture. The old ``-sseof`` implementation then wrote no frame at
    all while exiting 0, so a multi-window shot silently restarted its action.
    """
    with tempfile.TemporaryDirectory(prefix="worldmax-last-frame-") as tmp:
        clip = Path(tmp) / "clip.mp4"
        subprocess.run([
            "ffmpeg", "-v", "error", "-y",
            "-f", "lavfi", "-i", "testsrc2=size=960x544:rate=24:duration=5.042",
            "-f", "lavfi", "-i", "anullsrc=r=32000:cl=mono:d=5.700",
            "-map", "0:v", "-map", "1:a", "-frames:v", "121", "-t", "5.700",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-ar", "32000", "-ac", "1",
            str(clip),
        ], check=True)
        probe = subprocess.run(
            [sys.executable, "-S", str(ROOT / "src/worldmax/agents/world_coder/tools/probe.py"), "video", str(clip)],
            check=True, capture_output=True, text=True)
        assert "frames 121 " in probe.stdout
        got = ffmpeg.last_frame(clip, Path(tmp) / "last.png")
        expected = Path(tmp) / "expected.png"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(clip),
                        "-vf", "select='eq(n\\,120)'", "-frames:v", "1", str(expected)],
                       check=True)
        from PIL import Image, ImageChops
        left, right = Image.open(got).convert("RGB"), Image.open(expected).convert("RGB")
        assert left.size == right.size and ImageChops.difference(left, right).getbbox() is None
        print("last frame: exact frame 120 with audio past the picture")


if __name__ == "__main__":
    sys.exit(pytest.main([__file__]))
