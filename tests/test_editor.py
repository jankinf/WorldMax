"""Offline tests for web edits, scoped rebuilds and script intake.

    python3 tests/test_editor.py

No model or image API is called: image generation, the coding sessions and the
LLM are stubbed. What is exercised is the part the web depends on — validation,
scoped archiving, stale flags, asset replacement, and the edit pipeline modes.
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from PIL import Image  # noqa: E402

import agents.pipeline as pipeline  # noqa: E402
import agents.rebuild as rebuild  # noqa: E402
from agents import editor  # noqa: E402
from agents.reference_assets import asset_edit  # noqa: E402
from agents.script_writer import intake  # noqa: E402
from agents.script_writer.agent import load_chain  # noqa: E402
from agents.script_writer.plot_models import PlotChain  # noqa: E402
from agents.world_coder import agent as world_agent  # noqa: E402
from agents.world_coder import contract  # noqa: E402
from core.config import Settings  # noqa: E402
from core.job import Job  # noqa: E402
from core.jsonutil import read_json, write_json  # noqa: E402
from test_pipeline import chain_payload  # noqa: E402


def make_world(chain) -> dict:
    states = contract.story_states(chain)
    locations = []
    for row in chain.locations:
        name = row["name"]
        required = states["locations"][name]
        locations.append({
            "name": name, "module": f"case/world/locations/{name}",
            "bounds": [[-5, 0, -5], [5, 3, 5]],
            "marks": [{"id": mark, "position": [index, 0, 0]}
                      for index, mark in enumerate(("door", "counter", "window"))],
            "cameras": [{"id": camera, "position": [0, 2, 0], "target": [0, 0, 0], "fov": 50}
                        for camera in ("establishing", "close", "side")],
            "states": [state["id"] for state in required["states"]],
            "timesOfDay": list(required["timesOfDay"]),
        })
    props = []
    for row in chain.props:
        name = row["name"]
        props.append({"name": name, "module": f"case/world/props/{name}",
                      "size": [0.1, 0.1, 0.1],
                      "states": [state["id"] for state in states["props"][name]["states"]]})
    return {
        "units": "metres", "up": "y", "locations": locations,
        "characters": [{"name": row["name"], "module": f"case/world/characters/{row['name']}",
                        "height": 1.7} for row in chain.characters],
        "props": props, "registry": contract.registry_entries(chain), "storyStates": states,
        "history": [],
    }


def make_screenplay(chain) -> dict:
    return {
        "title": chain.title, "logline": chain.script["logline"], "genreNote": "",
        "characters": chain.characters,
        "scenes": [{"plotId": plot["plotId"], "sceneHeading": f"内景 · {plot['location']}",
                    "synopsis": "s", "actionBlock": "走。", "dialogues": []}
                   for plot in chain.plots],
    }


def make_shots(chain) -> list[dict]:
    beats = [{"t0": 0.0, "t1": 2.0, "action": "a", "camera": "c"},
             {"t0": 2.0, "t1": 4.0, "action": "b", "camera": "c"},
             {"t0": 4.0, "t1": 6.0, "action": "c", "camera": "c"},
             {"t0": 6.0, "t1": 8.0, "action": "d", "camera": "c"},
             {"t0": 8.0, "t1": 10.083333, "action": "e", "camera": "c"}]
    return [{
        "idx": index, "plotId": plot["plotId"], "location": plot["location"],
        "shotSize": "wide", "cameraMove": "static", "lens": 35, "cameraNote": "front",
        "ffDesc": "f", "beats": [dict(b) for b in beats],
        "cast": list(plot["involvedCharacters"]), "props": [], "dialogue": [], "audioDesc": "",
    } for index, plot in enumerate(chain.plots)]


def make_job(tmp: Path, name: str = "job") -> Job:
    job = Job.create(name, title=name, params={"plots": 3, "shots": 3}, outputs=tmp)
    chain = PlotChain.from_dict(chain_payload())
    write_json(job.plot_chain_path, chain.to_dict())
    write_json(job.screenplay_path, make_screenplay(chain))
    write_json(job.world_manifest_path, make_world(chain))
    write_json(job.shots_path, {"filmPrompt": "fp", "shots": make_shots(chain)})
    for index in range(len(chain.plots)):
        job.shot_dir(index).mkdir(parents=True, exist_ok=True)
        (job.shot_dir(index) / "proxy.mp4").write_bytes(b"proxy")
        (job.shot_dir(index) / "video.mp4").write_bytes(b"video")
        (job.shot_dir(index) / "reference.png").write_bytes(b"reference")
    job.final_dir.mkdir(parents=True, exist_ok=True)
    (job.final_dir / "final.mp4").write_bytes(b"final")
    return job


def test_chain(tmp: Path) -> None:
    job = make_job(tmp, "chain")
    before = job.plot_chain_path.read_text(encoding="utf-8")
    chain = read_json(job.plot_chain_path)
    chain["script"]["title"] = "改过的标题"
    result = editor.save_chain(job, chain)
    assert result["ok"] and result["worldChanged"] is False
    assert job.plot_chain_path.read_text(encoding="utf-8") != before
    assert "storyboard" in job.stale and "world" not in job.stale
    assert "assets" not in job.stale, "a title edit does not change the reference images"
    assert job.meta["scriptMode"] == "edited"

    chain = read_json(job.plot_chain_path)
    chain["script"]["globalCharacters"][0]["appearance"] = "新外套，红色围巾"
    result = editor.save_chain(job, chain)
    assert result["assetsChanged"] is True and "assets" in job.stale

    broken = read_json(job.plot_chain_path)
    broken["plots"][0]["location"] = "火星"
    body = job.plot_chain_path.read_text(encoding="utf-8")
    try:
        editor.save_chain(job, broken)
        raise AssertionError("an unknown location must be rejected")
    except ValueError:
        pass
    assert job.plot_chain_path.read_text(encoding="utf-8") == body


def test_screenplay(tmp: Path) -> None:
    job = make_job(tmp, "screenplay")
    screenplay = read_json(job.screenplay_path)
    screenplay["scenes"][0]["dialogues"] = [{"character": "陌生人", "line": "你好"}]
    before = job.screenplay_path.read_text(encoding="utf-8")
    try:
        editor.save_screenplay(job, screenplay)
        raise AssertionError("a speaker outside the beat cast must be rejected")
    except ValueError:
        pass
    assert job.screenplay_path.read_text(encoding="utf-8") == before

    screenplay["scenes"][0]["dialogues"] = [{"character": "老周", "line": "你好"}]
    result = editor.save_screenplay(job, screenplay)
    assert result["ok"] and "storyboard" in job.stale
    assert (job.script_dir / "screenplay.txt").is_file()


def test_storyboard(tmp: Path) -> None:
    job = make_job(tmp, "storyboard")
    shots = read_json(job.shots_path)["shots"]
    shots[1]["ffDesc"] = "改过的首帧"
    result = editor.save_storyboard(job, {"filmPrompt": "fp", "shots": shots})
    assert result["affectedShots"] == [1]
    stored = read_json(job.shots_path)
    assert stored["shots"][1]["ffDesc"] == "改过的首帧"
    assert abs(stored["shots"][1]["startTime"] - 10.0833) < 0.01
    assert job.stale["shots"]["shots"] == [1]

    copy = dict(stored["shots"][1])
    shots = stored["shots"][:2] + [copy] + stored["shots"][2:]
    result = editor.save_storyboard(job, {"filmPrompt": "fp", "shots": shots})
    assert result["affectedShots"] == [2, 3]
    assert read_json(job.shots_path)["count"] == 4
    assert job.params["shots"] == 4

    # Appending a duplicate of the last beat's last shot, then deleting it, leaves
    # every remaining shot untouched — but the old final still contains it.
    stored = read_json(job.shots_path)
    shots = stored["shots"] + [dict(stored["shots"][-1])]
    result = editor.save_storyboard(job, {"filmPrompt": "fp", "shots": shots})
    assert result["affectedShots"] == [4]
    shots = read_json(job.shots_path)["shots"][:4]
    result = editor.save_storyboard(job, {"filmPrompt": "fp", "shots": shots})
    assert result["affectedShots"] == []
    assert "final" in job.stale


def test_rebuild(tmp: Path) -> None:
    job = make_job(tmp, "rebuild")
    job.mark_stale(["screenplay", "storyboard", "shots", "references", "video", "final"],
                   "剧本已编辑", source="screenplay")
    plan = rebuild.plan(job, all_stale=True)
    assert plan["action"]["type"] == "stage" and plan["action"]["stage"] == "screenplay"
    rebuild.execute(job, {"all_stale": True})
    assert not job.stale
    assert not job.storyboard_dir.exists()
    assert not job.shot_dir(0).exists()
    assert job.assets_dir.parent == job.root  # sanity
    assert job.plot_chain_path.is_file(), "a screenplay rebuild must keep the edited chain"
    assert (job.script_dir / "screenplay.json").exists() is False


def test_storyboard_redraws_changed_assets(tmp: Path) -> None:
    job = make_job(tmp, "storyboard-assets")
    job.assets_dir.mkdir(parents=True, exist_ok=True)
    (job.assets_dir / "library.json").write_text("{}", encoding="utf-8")
    job.mark_stale(["storyboard", "assets", "shots", "references", "video", "final"],
                   "appearance changed")
    plan = rebuild.plan(job, all_stale=True)
    assert plan["action"]["stage"] == "storyboard"
    assert any(stage["stage"] == "assets" for stage in plan["stages"])
    rebuild.execute(job, {"all_stale": True})
    assert not job.assets_dir.exists(), "changed descriptions must force a redraw"
    assert not job.storyboard_dir.exists()


def test_screenplay_redraws_changed_assets(tmp: Path) -> None:
    job = make_job(tmp, "screenplay-assets")
    job.assets_dir.mkdir(parents=True, exist_ok=True)
    (job.assets_dir / "library.json").write_text("{}", encoding="utf-8")
    job.mark_stale(["screenplay", "storyboard", "assets", "shots", "references", "video", "final"],
                   "chain changed appearance and invalidated the screenplay")
    plan = rebuild.plan(job, all_stale=True)
    assert plan["action"]["stage"] == "screenplay"
    assert any(stage["stage"] == "assets" for stage in plan["stages"])
    rebuild.execute(job, {"all_stale": True})
    assert not job.assets_dir.exists()
    assert not job.screenplay_path.exists()


def test_targeted_rebuild(tmp: Path) -> None:
    job = make_job(tmp, "targeted")
    job.mark_stale(["shots", "references", "video", "final"], "分镜已编辑", shots=[1])
    plan = rebuild.plan(job, all_stale=True)
    assert plan["action"] == {"type": "shots", "shots": [1]}
    rebuild.execute(job, {"all_stale": True})
    assert not job.shot_dir(1).exists()
    assert job.shot_dir(0).exists() and job.shot_dir(2).exists()
    assert not job.stale


def test_asset_replace(tmp: Path) -> None:
    job = make_job(tmp, "asset")
    chain = load_chain(job)
    front = job.assets_dir / "characters" / "老周" / "front.png"
    close = job.assets_dir / "characters" / "老周" / "closeup.png"
    front.parent.mkdir(parents=True)
    Image.new("RGB", (64, 96), "grey").save(front)
    Image.new("RGB", (64, 64), "grey").save(close)
    write_json(job.assets_dir / "library.json", {
        "characters": {"老周": {"front": str(front), "closeup": str(close), "description": "old"}},
        "locations": {}, "props": {},
    })
    write_json(job.shot_dir(0) / "reference_record.json",
               {"library": [{"label": "close", "path": str(close)}]})
    write_json(job.shot_dir(1) / "reference_record.json",
               {"library": [{"label": "old", "path": str(front)}]})
    write_json(job.shot_dir(2) / "reference_record.json",
               {"library": [{"label": "close", "path": str(close)}]})
    source = tmp / "upload.png"
    Image.new("RGB", (32, 48), "red").save(source)
    result = asset_edit.replace(job, {"kind": "character", "name": "老周", "slot": "front"}, source)
    assert result["affectedShots"] == [1]
    assert front.is_file() and Image.open(front).size == (64, 96)
    assert job.stale["references"]["shots"] == [1]
    archived = list((job.root / "archive").glob("**/assets/characters/*/front.png"))
    assert archived, "the previous image must be archived"


def test_asset_regenerate(tmp: Path, settings: Settings) -> None:
    job = make_job(tmp, "asset-regen")
    front = job.assets_dir / "characters" / "老周" / "front.png"
    close = job.assets_dir / "characters" / "老周" / "closeup.png"
    front.parent.mkdir(parents=True)
    Image.new("RGB", (64, 96), "grey").save(front)
    Image.new("RGB", (64, 64), "grey").save(close)
    write_json(job.assets_dir / "library.json", {
        "characters": {"老周": {"front": str(front), "closeup": str(close), "description": "old"}},
        "locations": {}, "props": {},
    })
    for index in range(3):
        write_json(job.shot_dir(index) / "reference_record.json",
                   {"library": [{"label": "front", "path": str(front)}]})
    asset_edit.save_description(job, {"kind": "character", "name": "老周", "slot": "front"},
                                "新描述：红色外套")
    seen = {}

    def fake_generate(_settings, prompt, output, references=None, size="1024x1024"):
        seen.update(prompt=prompt, size=size, references=references)
        output = Path(output)
        output.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (64, 96), "blue").save(output)
        return output

    original = asset_edit.image.generate
    asset_edit.image.generate = fake_generate
    try:
        result = asset_edit.regenerate(settings, job, load_chain(job),
                                       read_json(job.assets_dir / "library.json"),
                                       {"kind": "character", "name": "老周", "slot": "front", "prompt": ""},
                                       report=lambda _line: None)
    finally:
        asset_edit.image.generate = original
    assert "红色外套" in seen["prompt"]
    assert seen["size"] == "64x96"
    assert result["affectedShots"] == [0, 1, 2]
    assert Image.open(front).getpixel((0, 0))[2] > 200
    assert job.stale["references"]["shots"] == [0, 1, 2]


def test_intake_bundle(tmp: Path) -> None:
    bundle = editor.template({})["bundle"]
    job = Job.create("bundle", title="", params={"plots": 8, "shots": 16}, outputs=tmp)
    result = intake.import_bundle(job, bundle)
    assert result["stats"]["beats"] == 3
    assert job.plot_chain_path.is_file() and job.screenplay_path.is_file()
    assert job.params["plots"] == 3 and 3 <= job.params["shots"] <= 12
    assert job.meta["scriptMode"] == "imported" and job.meta["title"] == "示例短片"
    assert job.done("script")


def test_intake_text(tmp: Path, settings: Settings) -> None:
    job = Job.create("text", title="", params={"plots": 8, "shots": 16}, outputs=tmp)
    intake.save_text(job, "清晨，老周在钟表店里等一通电话。")

    def fake_chat(_settings, messages, validate, **_kwargs):
        if "剧本整理员" in messages[0]["content"]:
            scenes = [{"plotId": plot["plotId"], "sceneHeading": "内景 · 钟表店",
                       "synopsis": "s", "actionBlock": "走。", "dialogues": []}
                      for plot in chain_payload()["plots"]]
            return validate({"scenes": scenes})
        return validate(json.loads(json.dumps(chain_payload())))

    original = intake.chat_json
    intake.chat_json = fake_chat
    try:
        chain, screenplay = intake.import_text(job, settings, report=lambda _line: None)
    finally:
        intake.chat_json = original
    assert len(chain.plots) == 3 and len(screenplay.scenes) == 3
    assert job.meta["scriptMode"] == "imported" and job.params["plots"] == 3
    assert job.plot_chain_path.is_file() and job.screenplay_path.is_file()


def test_stale_merge(tmp: Path) -> None:
    job = make_job(tmp, "stale")
    job.mark_stale(["references"], "all")
    job.mark_stale(["references"], "one", shots=[1])
    assert "shots" not in job.stale["references"], "a narrower edit must not narrow an all-shots edit"
    job.mark_stale(["references"], "two", shots=[0, 2])
    assert "shots" not in job.stale["references"]


def test_pipeline_guard_and_modes(tmp: Path, settings: Settings) -> None:
    job = make_job(tmp, "pipeline")
    job.mark_stale(["storyboard"], "edited")
    original_preflight = pipeline.preflight
    pipeline.preflight = lambda _settings, mode="full": []
    try:
        try:
            pipeline.run(job=job, settings=settings, report=lambda _line: None)
            raise AssertionError("a normal run with stale edits must be refused")
        except ValueError as exc:
            assert "not rebuilt" in str(exc)

        calls = {}
        original_revise = pipeline.world_coder.revise_world
        pipeline.world_coder.revise_world = lambda job, chain, text, settings, report: calls.setdefault("world", text)
        request = job.root / "world" / "REVISE.request.md"
        request.parent.mkdir(parents=True, exist_ok=True)
        request.write_text("把柜台靠窗", encoding="utf-8")
        pipeline.run(job=job, settings=settings, report=lambda _line: None,
                     revise_world=request, allow_stale=True)
        assert calls["world"] == "把柜台靠窗"
        assert job.status["state"] == "done"
        pipeline.world_coder.revise_world = original_revise

        calls.clear()
        original_regen = pipeline.asset_edit.regenerate
        original_lib = pipeline.reference_assets.load_library
        pipeline.asset_edit.regenerate = lambda settings, job, chain, lib, request, report: calls.setdefault("asset", request)
        pipeline.reference_assets.load_library = lambda job: {}
        job.assets_dir.mkdir(parents=True, exist_ok=True)
        write_json(job.assets_dir / "regenerate_request.json",
                   {"kind": "character", "name": "老周", "slot": "front"})
        pipeline.run(job=job, settings=settings, report=lambda _line: None,
                     regenerate_asset=True, allow_stale=True)
        assert calls["asset"]["name"] == "老周"
        assert not (job.assets_dir / "regenerate_request.json").exists()
        pipeline.asset_edit.regenerate = original_regen
        pipeline.reference_assets.load_library = original_lib
    finally:
        pipeline.preflight = original_preflight


def test_world_revision(tmp: Path, settings: Settings) -> None:
    job = make_job(tmp, "world-revision")
    chain = load_chain(job)
    original_run, original_verify = world_agent.session.run, world_agent._verify_world

    def deliver(*_args, **_kwargs):
        # A session that delivers writes result.json; the pipeline now checks it.
        (job.world_dir / "result.json").write_text(
            json.dumps({"status": "candidate", "limits": []}), encoding="utf-8")

    world_agent.session.run = deliver
    world_agent._verify_world = lambda *args, **kwargs: []
    try:
        result = world_agent.revise_world(job, chain, "把柜台靠窗", settings, report=lambda _line: None)
        assert result["storyboardValid"] is True
        assert list((job.root / "archive").glob("*world-before-revision"))
        assert job.stale.get("assets")
    finally:
        world_agent.session.run, world_agent._verify_world = original_run, original_verify

    fresh = make_job(tmp, "world-revision-fail")
    chain = load_chain(fresh)
    original_run, original_verify = world_agent.session.run, world_agent._verify_world
    world_agent.session.run = lambda *args, **kwargs: None
    world_agent._verify_world = lambda *args, **kwargs: ["still broken"]
    repairs = settings.coder_repairs
    settings.coder_repairs = 0
    try:
        try:
            world_agent.revise_world(fresh, chain, "弄坏它", settings, report=lambda _line: None)
            raise AssertionError("the revision should fail verification")
        except world_agent.WorldError:
            pass
        assert fresh.world_manifest_path.is_file(), "the previous world must be restored"
    finally:
        world_agent.session.run, world_agent._verify_world = original_run, original_verify
        settings.coder_repairs = repairs


def main() -> int:
    settings = Settings.load()
    settings.video_backend = "api"
    with tempfile.TemporaryDirectory(prefix="worldmax-editor-test-") as tmp:
        tmp = Path(tmp)
        test_chain(tmp)
        test_screenplay(tmp)
        test_storyboard(tmp)
        test_rebuild(tmp)
        test_storyboard_redraws_changed_assets(tmp)
        test_screenplay_redraws_changed_assets(tmp)
        test_targeted_rebuild(tmp)
        test_asset_replace(tmp)
        test_asset_regenerate(tmp, settings)
        test_intake_bundle(tmp)
        test_intake_text(tmp, settings)
        test_stale_merge(tmp)
        test_pipeline_guard_and_modes(tmp, settings)
        test_world_revision(tmp, settings)
    print("ALL EDITOR TESTS PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
