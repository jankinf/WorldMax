"""Deterministic web edits: validate, write, archive and mark stale.

Long or paid work (repainting an asset, revising the world) is *requested* here and
run by the pipeline, so it holds the run lock and streams through the web log.
This module only does fast, local mutations. stdio contract: JSON in on stdin,
one JSON object out on stdout, all human logs on stderr.
"""

from __future__ import annotations

import argparse
import copy
import json
import sys
import time
from pathlib import Path

from worldmax.core.runlog import recording
from worldmax.app import rebuild
from worldmax.agents.reference_assets import asset_edit
from worldmax.agents.reference_assets.library import AssetError
from worldmax.agents.script_writer.agent import load_chain
from worldmax.agents.script_writer.plot_models import PlotChain
from worldmax.agents.script_writer.screenplay_models import Screenplay, validate_scenes
from worldmax.agents.storyboard.models import validate as validate_storyboard
from worldmax.agents.world_coder import contract
from worldmax.backends.coding import session
from worldmax.core.workflow import shot_target
from worldmax.core.config import CODER_BACKENDS, Settings
from worldmax.core.fingerprint import shot_inputs
from worldmax.core.job import Job, JobBusyError
from worldmax.core.jsonutil import read_json, write_json, write_text

ACTIONS = (
    "save_chain",
    "save_screenplay",
    "save_storyboard",
    "intake_set",
    "intake_validate",
    "template",
    "coder_login_check",
    "asset",
    "archive",
    "rename",
    "plan_rebuild",
    "request_world_revision",
)


class EditorError(RuntimeError):
    def __init__(self, message: str, kind: str = "validation"):
        super().__init__(message)
        self.kind = kind


def _stderr(line: str) -> None:
    print(line, file=sys.stderr)


def _update_params(job: Job, plots: int | None = None, shots: int | None = None) -> None:
    params = dict(job.params)
    if plots is not None:
        params["plots"] = max(1, int(plots))
    count = max(1, int(params.get("plots") or 1))
    target = int(shots if shots is not None else (params.get("shots") or max(16, count)))
    params["shots"] = shot_target(count, target)
    job.update_params(params)


def _stale_result(job: Job, **extra) -> dict:
    return {"ok": True, "stale": job.stale, **extra}


# --------------------------------------------------------------------------- chain


def _world_inputs(chain) -> dict:
    return {"registry": contract.registry_entries(chain), "storyStates": contract.story_states(chain)}


def _asset_inputs(chain) -> dict:
    """The chain fields the reference library is drawn from (descriptions, states, style)."""
    return {
        "characters": [(row["name"], row.get("appearance", "")) for row in chain.characters],
        "locations": [(row["name"], row.get("description", "")) for row in chain.locations],
        "props": [(row["name"], row.get("description", "")) for row in chain.props],
        "style": (chain.script.get("visualStyle"), chain.script.get("stylePrompt")),
        "variants": [
            (
                plot.get("plotId"),
                plot.get("timeOfDay"),
                plot.get("locationState"),
                tuple(sorted((plot.get("propStates") or {}).items())),
            )
            for plot in chain.plots
        ],
    }


def _screenplay_valid(job: Job, chain) -> bool | None:
    if not job.screenplay_path.is_file():
        return None
    try:
        payload = read_json(job.screenplay_path)
        validate_scenes(
            copy.deepcopy(payload.get("scenes") or []), chain, list(range(1, len(chain.plots) + 1))
        )
        return True
    except (OSError, ValueError, KeyError, TypeError):
        return False


def _storyboard_valid(job: Job, chain) -> bool | None:
    if not job.shots_path.is_file():
        return None
    try:
        validate_storyboard(
            copy.deepcopy(read_json(job.shots_path)), chain, int(job.params.get("shot_seconds") or 10)
        )
        return True
    except (OSError, ValueError, KeyError, TypeError):
        return False


def save_chain(job: Job, payload: dict) -> dict:
    old = None
    if job.plot_chain_path.is_file():
        try:
            old = read_json(job.plot_chain_path)
        except (OSError, ValueError):
            old = None
    old_chain = None
    if old is not None:
        try:
            old_chain = PlotChain.from_dict(old, mode="edited")
        except (ValueError, KeyError, TypeError):
            old_chain = None
    chain = PlotChain.from_dict(payload, mode="edited")
    write_json(job.plot_chain_path, chain.to_dict())
    job.update_meta(lambda meta: meta.__setitem__("scriptMode", "edited"))
    _update_params(job, plots=len(chain.plots))

    inputs = _world_inputs(chain)
    world_changed = old_chain is None or _world_inputs(old_chain) != inputs
    world_problems: list[str] = []
    if job.world_manifest_path.is_file():
        try:
            world_problems = contract.check_manifest(job.world_dir, chain, inputs["storyStates"])
        except (OSError, ValueError) as exc:
            world_problems = [str(exc)]
        if world_problems:
            world_changed = True
    else:
        world_changed = True
    assets_changed = old_chain is None or world_changed or _asset_inputs(old_chain) != _asset_inputs(chain)

    screenplay_valid = _screenplay_valid(job, chain)
    storyboard_valid = _storyboard_valid(job, chain)
    stale = (["world"] if world_changed else []) + ["storyboard"]
    if assets_changed:
        stale.append("assets")
    stale += ["shots", "references", "video", "final"]
    if screenplay_valid is False:
        stale.append("screenplay")
    job.mark_stale(stale, "情节链已编辑", source="chain")
    from_stage = "world" if world_changed else ("screenplay" if screenplay_valid is False else "storyboard")
    return _stale_result(
        job,
        warnings=chain.validation,
        worldChanged=world_changed,
        assetsChanged=assets_changed,
        worldProblems=world_problems,
        screenplayValid=screenplay_valid,
        storyboardValid=storyboard_valid,
        affectedShots=[],
        rebuild={"from": from_stage},
    )


# --------------------------------------------------------------------------- screenplay


def save_screenplay(job: Job, payload: dict) -> dict:
    if not job.plot_chain_path.is_file():
        raise EditorError("the plot chain is missing; edit or generate it first", "conflict")
    chain = load_chain(job)
    screenplay = Screenplay.from_dict(payload)
    screenplay.characters = chain.characters
    validate_scenes(screenplay.scenes, chain, list(range(1, len(chain.plots) + 1)))
    write_json(job.screenplay_path, screenplay.to_dict())
    write_text(job.script_dir / "screenplay.txt", screenplay.render_text())
    job.mark_stale(["storyboard", "shots", "references", "video", "final"], "剧本已编辑", source="screenplay")
    job.clear_stale("screenplay")
    return _stale_result(
        job,
        warnings=screenplay.lint(),
        screenplayValid=True,
        affectedShots=[],
        rebuild={"from": "storyboard"},
    )


# --------------------------------------------------------------------------- storyboard


def _changed_shots(old: list[dict], new: list[dict]) -> list[int]:
    if len(old) != len(new):
        first = min(len(old), len(new))
        for index in range(min(len(old), len(new))):
            if shot_inputs(old[index]) != shot_inputs(new[index]):
                first = index
                break
        return list(range(first, len(new)))
    return [index for index in range(len(new)) if shot_inputs(old[index]) != shot_inputs(new[index])]


def save_storyboard(job: Job, payload: dict) -> dict:
    if not job.plot_chain_path.is_file():
        raise EditorError("the plot chain is missing; edit or generate it first", "conflict")
    shots = payload.get("shots") if isinstance(payload, dict) else None
    if not isinstance(shots, list) or not shots:
        raise EditorError("storyboard payload must contain a non-empty shots list")
    for index, shot in enumerate(shots):
        if not isinstance(shot, dict):
            raise EditorError(f"shots[{index}] must be an object")
        shot["idx"] = index
    chain = load_chain(job)
    film_prompt = payload.get("filmPrompt")
    if not film_prompt and job.shots_path.is_file():
        film_prompt = read_json(job.shots_path).get("filmPrompt")
    if not film_prompt:
        film_prompt = "；".join(
            p
            for p in (chain.title, chain.script.get("logline", ""), chain.script.get("stylePrompt", ""))
            if p
        )
    shot_list = validate_storyboard(
        {"filmPrompt": film_prompt or "", "shots": shots, "warnings": payload.get("warnings") or []},
        chain,
        int(job.params.get("shot_seconds") or 10),
    )
    previous_prompt = film_prompt
    old_shots: list[dict] = []
    if job.shots_path.is_file():
        try:
            previous = read_json(job.shots_path)
            old_shots = previous.get("shots") or []
            previous_prompt = previous.get("filmPrompt")
        except (OSError, ValueError):
            old_shots = []
    affected = _changed_shots(old_shots, shot_list.shots)
    orphans = [job.shot_dir(index) for index in range(len(shot_list.shots), len(old_shots))]
    job.check_pending_tasks(orphans)
    write_json(job.shots_path, shot_list.to_dict())
    _update_params(job, shots=shot_list.count)

    if orphans:
        job.archive_paths(orphans, label="deleted-shots", stages=(), stale=())
    if affected:
        job.mark_stale(
            ["shots", "references", "video", "final"], "分镜已编辑", shots=affected, source="storyboard"
        )
    elif len(old_shots) != len(shot_list.shots):
        # A trailing shot was removed: no remaining shot needs restaging, but the
        # old final still contains it.
        job.mark_stale(["final"], "分镜删除了镜头", source="storyboard")
    if previous_prompt != film_prompt:
        job.mark_stale(["video", "final"], "全片提示词已编辑", source="storyboard")
    rebuild_hint = {"shots": affected} if affected else {"from": "final"}
    return _stale_result(
        job, warnings=shot_list.warnings, affectedShots=affected, storyboardValid=True, rebuild=rebuild_hint
    )


# --------------------------------------------------------------------------- intake


def intake_set(job: Job, payload: dict) -> dict:
    mode = str(payload.get("mode") or "text")
    from worldmax.agents.script_writer import intake

    if mode == "text":
        text = str(payload.get("text") or "")
        if not text.strip():
            raise EditorError("the script text is empty")
        intake.save_text(job, text)
        return _stale_result(job, intake={"mode": "text"})
    if mode == "json":
        bundle = payload.get("bundle")
        if not isinstance(bundle, dict):
            raise EditorError("the bundle must be a JSON object")
        result = intake.import_bundle(job, bundle, source="editor")
        return _stale_result(job, **result)
    raise EditorError(f"unknown intake mode {mode!r}")


def intake_validate(job, payload: dict) -> dict:
    from worldmax.agents.script_writer import intake

    bundle = payload.get("bundle")
    if not isinstance(bundle, dict):
        raise EditorError("the bundle must be a JSON object")
    return intake.validate_bundle(bundle)


# --------------------------------------------------------------------------- assets


def asset_action(job: Job, payload: dict) -> dict:
    action = str(payload.get("action") or "")
    selector = payload.get("selector")
    if not isinstance(selector, dict):
        selector = {
            "kind": payload.get("kind"),
            "name": payload.get("name"),
            "slot": payload.get("slot") or "base",
        }
    selector = {key: selector.get(key) for key in ("kind", "name", "slot")}
    if action == "describe":
        entry = asset_edit.save_description(
            job, selector, payload.get("description"), payload.get("promptExtra")
        )
        return _stale_result(job, override=entry, affectedShots=[])
    if action == "replace":
        source = str(payload.get("source") or "")
        if not source or not Path(source).is_file():
            raise EditorError("the uploaded image is missing")
        if payload.get("description") is not None or payload.get("promptExtra") is not None:
            asset_edit.save_description(job, selector, payload.get("description"), payload.get("promptExtra"))
        result = asset_edit.replace(job, selector, source, report=_stderr)
        return _stale_result(job, **result, rebuild={"mediaShots": result["affectedShots"]})
    if action == "regenerate_request":
        if payload.get("description") is not None or payload.get("promptExtra") is not None:
            asset_edit.save_description(job, selector, payload.get("description"), payload.get("promptExtra"))
        request = {
            "kind": selector["kind"],
            "name": selector["name"],
            "slot": selector["slot"],
            "prompt": str(payload.get("prompt") or ""),
            "requested": time.strftime("%Y-%m-%dT%H:%M:%S"),
        }
        path = job.assets_dir / "regenerate_request.json"
        write_json(path, request)
        return _stale_result(job, request=str(path), affectedShots=[])
    raise EditorError(f"unknown asset action {action!r}")


def request_world_revision(job: Job, payload: dict) -> dict:
    instruction = str(payload.get("instruction") or "").strip()
    if not instruction:
        raise EditorError("the world revision instruction is empty")
    if len(instruction) > 4000:
        raise EditorError("the world revision instruction is longer than 4000 characters")
    if not job.world_manifest_path.is_file():
        raise EditorError("the world is not built yet", "conflict")
    if job.stale.get("world"):
        raise EditorError(
            "the chain changed the world's inputs; rebuild the world before revising it", "conflict"
        )
    path = job.world_dir / "REVISE.request.md"
    write_text(path, instruction + "\n")
    return _stale_result(job, request=str(path))


# --------------------------------------------------------------------------- archive / rebuild


def rename_job(job: Job, payload: dict) -> dict:
    title = payload.get("title")
    if not isinstance(title, str) or not 1 <= len(title.strip()) <= 100 or not title.strip().isprintable():
        raise EditorError("expected a title of 1 to 100 printable characters")
    job.update_meta(lambda meta: meta.update(displayTitle=title.strip()))
    return {"title": title.strip()}


def archive_action(job: Job, payload: dict) -> dict:
    shots = payload.get("shots") or []
    media = bool(payload.get("media"))
    if not isinstance(shots, list) or not shots:
        raise EditorError("no shots were selected")
    archived = job.archive_shots([int(value) for value in shots], media=media)
    return _stale_result(job, archived=str(archived) if archived else None)


def plan_rebuild(job: Job, payload: dict) -> dict:
    return rebuild.plan(
        job,
        from_stage=payload.get("from"),
        shots=payload.get("shots") or None,
        video_shots=payload.get("videoShots") or payload.get("video_shots") or None,
        media_shots=payload.get("mediaShots") or payload.get("media_shots") or None,
        all_stale=bool(payload.get("all_stale")),
    )


# --------------------------------------------------------------------------- template


def template(_payload: dict) -> dict:
    chain = {
        "script": {
            "title": "示例短片",
            "logline": "一个人在下雨的房间里等一通不会来的电话。",
            "toneAndTheme": "克制、孤独",
            "stylePrompt": "cinematic realism, 35mm film, soft window light",
            "visualStyle": "cinematic_realism",
            "genre": "modern_urban",
            "aspectRatio": "16:9",
            "globalCharacters": [
                {
                    "name": "林默",
                    "role": "主角",
                    "appearance": "三十岁，短发，灰色毛衣，左手无名指有一圈浅印",
                    "personality": "沉默",
                }
            ],
            "globalLocations": [
                {"name": "旧公寓", "description": "小客厅，木地板，窗边一张桌子和一部老式电话"}
            ],
            "globalProps": [{"name": "电话", "description": "黑色拨盘电话，听筒有磨损"}],
        },
        "storyArc": {},
        "plots": [
            {
                "plotId": 1,
                "title": "等",
                "actionPrompt": "林默坐在窗边，看着电话",
                "location": "旧公寓",
                "timeOfDay": "傍晚",
                "involvedCharacters": ["林默"],
                "plotStage": "setup",
                "atmosphere": "sad_desolate",
                "emotionalIntensity": 3,
                "keyProps": ["电话"],
                "propStates": {"电话": "安静地放着"},
                "locationState": "",
                "goal": "等电话",
                "obstacle": "电话不响",
                "choice": "继续等",
                "consequence": "天色变暗",
                "visualBeat": "窗边的侧脸与电话",
            },
            {
                "plotId": 2,
                "title": "响",
                "actionPrompt": "电话响了一声又停",
                "location": "旧公寓",
                "timeOfDay": "夜晚",
                "involvedCharacters": ["林默"],
                "plotStage": "midpoint",
                "atmosphere": "mysterious_eerie",
                "emotionalIntensity": 7,
                "keyProps": ["电话"],
                "propStates": {"电话": "听筒被拿起"},
                "locationState": "灯只开了一盏",
                "goal": "接电话",
                "obstacle": "对方挂断",
                "choice": "回拨",
                "consequence": "无人接听",
                "visualBeat": "手停在拨盘上",
            },
            {
                "plotId": 3,
                "title": "放下",
                "actionPrompt": "林默把听筒放回去，关灯",
                "location": "旧公寓",
                "timeOfDay": "深夜",
                "involvedCharacters": ["林默"],
                "plotStage": "resolution",
                "atmosphere": "sad_desolate",
                "emotionalIntensity": 4,
                "keyProps": ["电话"],
                "propStates": {"电话": "听筒归位"},
                "locationState": "只剩窗外路灯",
                "goal": "接受",
                "obstacle": "没有答案",
                "choice": "离开",
                "consequence": "房间暗下来",
                "visualBeat": "黑场前的最后一盏灯",
            },
        ],
        "relationships": [
            {"fromPlotId": 1, "toPlotId": 2, "type": "causes", "note": "等待引出电话"},
            {"fromPlotId": 2, "toPlotId": 3, "type": "causes", "note": "挂断引出放下"},
            {"fromPlotId": 1, "toPlotId": 2, "type": "setup_payoff", "note": "电话"},
            {"fromPlotId": 1, "toPlotId": 3, "type": "setup_payoff", "note": "等待的结果"},
        ],
    }
    screenplay = {
        "title": chain["script"]["title"],
        "logline": chain["script"]["logline"],
        "genreNote": "",
        "characters": chain["script"]["globalCharacters"],
        "scenes": [
            {
                "plotId": plot["plotId"],
                "sceneHeading": f"内景 · {plot['location']} · {plot['timeOfDay']}",
                "synopsis": plot["actionPrompt"],
                "actionBlock": f"{plot['actionPrompt']}。",
                "dialogues": [],
            }
            for plot in chain["plots"]
        ],
    }
    PlotChain.from_dict(chain, mode="imported")
    return {"ok": True, "bundle": {"version": 1, "plotChain": chain, "screenplay": screenplay}}


# --------------------------------------------------------------------------- entry point


def coder_login_check(payload: dict) -> dict:
    """Check a selection before saving it. Never return CLI output or account details."""
    backend = payload.get("backend")
    if backend not in CODER_BACKENDS:
        raise EditorError("Unknown coding CLI")
    if not session.available(backend):
        return {"status": "missing"}
    if session.login_problem(Settings(coder_backend=backend, coder_auth="subscription")):
        return {"status": "unavailable"}
    return {"status": "runtime" if backend == "copilot" else "signed_in"}


def dispatch(action, payload, root=None):
    """Share locking, validation and recording across editor entry points."""
    handlers = {
        "save_chain": save_chain,
        "save_screenplay": save_screenplay,
        "save_storyboard": save_storyboard,
        "intake_set": intake_set,
        "intake_validate": intake_validate,
        "asset": asset_action,
        "archive": archive_action,
        "rename": rename_job,
        "plan_rebuild": plan_rebuild,
        "request_world_revision": request_world_revision,
    }
    if action == "template":
        return template(payload)
    if action == "coder_login_check":
        return coder_login_check(payload)
    if action == "intake_validate":
        return intake_validate(None, payload)
    if not root:
        raise EditorError("--job is required for this action", "conflict")
    job = Job.open(root)
    if action == "plan_rebuild":
        return plan_rebuild(job, payload)
    try:
        with job.exclusive(), recording(job.root, action):
            return handlers[action](job, payload)
    except JobBusyError as exc:
        raise EditorError(str(exc), "conflict") from exc


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(
        prog="python -m worldmax.app.editor", description="WorldMax web edit operations (JSON on stdin)"
    )
    parser.add_argument("--job", type=Path, help="job directory")
    parser.add_argument("--action", required=True, choices=ACTIONS)
    args = parser.parse_args(argv)
    try:
        payload = json.loads(sys.stdin.read() or "{}")
    except json.JSONDecodeError as exc:
        print(
            json.dumps(
                {"ok": False, "kind": "validation", "error": f"invalid JSON: {exc}"}, ensure_ascii=False
            )
        )
        sys.exit(2)

    try:
        result = dispatch(args.action, payload, args.job)
    except EditorError as exc:
        print(json.dumps({"ok": False, "kind": exc.kind, "error": str(exc)}, ensure_ascii=False))
        sys.exit(2 if exc.kind == "validation" else 1)
    except (AssetError, ValueError, KeyError, TypeError) as exc:
        print(json.dumps({"ok": False, "kind": "validation", "error": str(exc)}, ensure_ascii=False))
        sys.exit(2)
    except Exception as exc:  # noqa: BLE001 - the web needs one JSON error, not a traceback
        import traceback

        traceback.print_exc(file=sys.stderr)
        print(
            json.dumps(
                {"ok": False, "kind": "io", "error": f"{type(exc).__name__}: {exc}"}, ensure_ascii=False
            )
        )
        sys.exit(1)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
