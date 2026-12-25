"""Import a script the user already wrote.

Text mode is an extraction job: one pass derives the plot chain (the world's
identity tables and beats) from the script, a second aligns the script's own
scenes and dialogue to those beats. JSON mode validates a structured bundle and
writes it directly — no model call. Either way the normal pipeline continues at
`storyboard`, before building the shared world.
"""

from __future__ import annotations

import time
from typing import Callable

from worldmax.core.workflow import shot_target
from worldmax.core.config import Settings
from worldmax.core.jsonutil import read_json, write_json, write_text
from worldmax.backends.llm import chat_json

from . import intake_prompts
from .plot_models import PlotChain
from .screenplay_models import Screenplay, validate_scenes

MAX_SCRIPT_CHARS = 60_000
BATCH_SIZE = 6


class IntakeError(RuntimeError):
    pass


def _intake_dir(job):
    return job.root / "intake"


def _update_params(job, count: int) -> None:
    params = dict(job.params)
    params["plots"] = max(1, int(count))
    target = int(params.get("shots") or max(16, count))
    params["shots"] = shot_target(count, target)
    job.update_params(params)


def _set_meta(job, chain, mode: str, status: str) -> None:
    def mutate(meta):
        meta["scriptMode"] = "imported"
        meta["intake"] = {"mode": mode, "status": status, "at": time.strftime("%Y-%m-%dT%H:%M:%S")}
        if not str(meta.get("title") or "").strip():
            meta["title"] = chain.title

    job.update_meta(mutate)


def save_text(job, text: str) -> None:
    text = str(text or "")
    if not text.strip():
        raise ValueError("the script text is empty")
    if len(text) > MAX_SCRIPT_CHARS:
        raise ValueError(f"the script is {len(text)} characters; the limit is {MAX_SCRIPT_CHARS}")
    write_text(_intake_dir(job) / "input.txt", text)

    def mutate(meta):
        meta["intake"] = {"mode": "text", "status": "pending", "at": time.strftime("%Y-%m-%dT%H:%M:%S")}

    job.update_meta(mutate)


def _validate(bundle: dict) -> tuple[PlotChain, Screenplay, list[str]]:
    if not isinstance(bundle, dict):
        raise ValueError("the bundle must be a JSON object")
    chain_payload = bundle.get("plotChain") or bundle.get("chain")
    screenplay_payload = bundle.get("screenplay")
    if not isinstance(chain_payload, dict):
        raise ValueError("the bundle needs a `plotChain` object")
    if not isinstance(screenplay_payload, dict):
        raise ValueError("the bundle needs a `screenplay` object")
    chain = PlotChain.from_dict(chain_payload, mode="imported")
    screenplay = Screenplay.from_dict(screenplay_payload)
    screenplay.characters = chain.characters
    validate_scenes(screenplay.scenes, chain, list(range(1, len(chain.plots) + 1)))
    screenplay.title = chain.title
    screenplay.logline = chain.script["logline"]
    warnings = list(chain.validation) + screenplay.lint()
    return chain, screenplay, warnings


def validate_bundle(bundle: dict) -> dict:
    chain, screenplay, warnings = _validate(bundle)
    return {
        "ok": True,
        "warnings": warnings,
        "stats": {
            "beats": len(chain.plots),
            "characters": len(chain.characters),
            "locations": len(chain.locations),
            "props": len(chain.props),
            "scenes": len(screenplay.scenes),
        },
    }


def import_bundle(job, bundle: dict, *, source: str = "web") -> dict:
    chain, screenplay, warnings = _validate(bundle)
    write_json(job.plot_chain_path, chain.to_dict())
    write_json(job.screenplay_path, screenplay.to_dict())
    write_text(job.script_dir / "screenplay.txt", screenplay.render_text())
    write_json(_intake_dir(job) / "input.json", bundle)
    _set_meta(job, chain, "json", "done")
    _update_params(job, len(chain.plots))
    job.mark(
        "script",
        intake="json",
        beats=len(chain.plots),
        characters=len(chain.characters),
        locations=len(chain.locations),
        props=len(chain.props),
    )
    return {
        "warnings": warnings,
        "source": source,
        "stats": {
            "beats": len(chain.plots),
            "characters": len(chain.characters),
            "locations": len(chain.locations),
            "props": len(chain.props),
            "scenes": len(screenplay.scenes),
        },
    }


def _batches(count: int) -> list[list[int]]:
    ids = list(range(1, count + 1))
    groups = [ids[index : index + BATCH_SIZE] for index in range(0, count, BATCH_SIZE)]
    if len(groups) > 1 and len(groups[-1]) * 2 < BATCH_SIZE:
        groups[-2].extend(groups.pop())
    return groups


def _extract_chain(settings: Settings, job, text: str, report: Callable[[str], None]) -> PlotChain:
    params = job.params
    title = str(job.meta.get("title") or "")
    visual_style = str(params.get("style") or "cinematic_realism")
    genre = str(params.get("genre") or "modern_urban")
    extra = str(params.get("extra") or "")
    messages = intake_prompts.chain_messages(
        text, title=title, genre=genre, visual_style=visual_style, extra=extra
    )

    def accept(payload: dict) -> PlotChain:
        script = payload.get("script")
        if not isinstance(script, dict):
            raise ValueError("the extracted plot chain needs a `script` object")
        script["visualStyle"] = visual_style
        script["genre"] = genre
        script["aspectRatio"] = "16:9"
        if not isinstance(script.get("globalProps"), list):
            script["globalProps"] = []
        if not str(script.get("toneAndTheme") or "").strip():
            script["toneAndTheme"] = ""
        if not str(script.get("stylePrompt") or "").strip():
            script["stylePrompt"] = "cinematic realism, 35mm film, natural light, shallow depth of field"
        if title.strip():
            script["title"] = title.strip()
        payload["storyArc"] = payload.get("storyArc") or {}
        payload["relationships"] = payload.get("relationships") or []
        return PlotChain.from_dict(payload, mode="imported")

    report(f"[script] extracting the plot chain from {len(text)} characters of supplied script")
    chain = chat_json(
        settings,
        messages,
        accept,
        attempts=2,
        repair=intake_prompts.chain_repair,
        on_attempt=lambda attempt, note: report(f"[script] plot extraction {note}"),
        temperature=0.2,
    )
    for warning in chain.validation:
        report(f"[script] note: {warning}")
    return chain


def _align_screenplay(settings: Settings, chain, text: str, report: Callable[[str], None]) -> Screenplay:
    scenes: list[dict] = []
    groups = _batches(len(chain.plots))
    for index, plot_ids in enumerate(groups, start=1):
        messages = intake_prompts.scene_messages(chain, text, plot_ids)
        batch = chat_json(
            settings,
            messages,
            lambda payload, ids=plot_ids: validate_scenes(payload.get("scenes"), chain, ids),
            attempts=2,
            repair=lambda error, ids=plot_ids: intake_prompts.scene_repair(error, ids),
            on_attempt=lambda attempt, note, span=f"{plot_ids[0]}-{plot_ids[-1]}": report(
                f"[script] screenplay alignment {index}/{len(groups)} (beats {span}) {note}"
            ),
            temperature=0.2,
        )
        scenes.extend(batch)
    screenplay = Screenplay(
        title=chain.title,
        logline=chain.script["logline"],
        genreNote=chain.script.get("toneAndTheme", ""),
        characters=chain.characters,
        scenes=scenes,
    )
    for finding in screenplay.lint():
        report(f"[script] note: {finding}")
    return screenplay


def import_text(
    job, settings: Settings, report: Callable[[str], None] = print
) -> tuple[PlotChain, Screenplay]:
    path = _intake_dir(job) / "input.txt"
    if not path.is_file():
        raise IntakeError(f"{path} is missing; the script text was not staged")
    text = path.read_text(encoding="utf-8")
    if len(text) > MAX_SCRIPT_CHARS:
        raise IntakeError(f"the script is {len(text)} characters; the limit is {MAX_SCRIPT_CHARS}")

    if job.plot_chain_path.is_file():
        mode = str(job.meta.get("scriptMode") or "imported")
        chain = PlotChain.from_dict(read_json(job.plot_chain_path), mode=mode)
        report(f"[script] extracted plot chain kept: {job.plot_chain_path}")
    else:
        chain = _extract_chain(settings, job, text, report)
        write_json(job.plot_chain_path, chain.to_dict())

    if job.screenplay_path.is_file():
        screenplay = Screenplay.from_dict(read_json(job.screenplay_path))
        report(f"[script] aligned screenplay kept: {job.screenplay_path}")
    else:
        report(f"[script] aligning the supplied script to {len(chain.plots)} beats")
        screenplay = _align_screenplay(settings, chain, text, report)
        write_json(job.screenplay_path, screenplay.to_dict())
        write_text(job.script_dir / "screenplay.txt", screenplay.render_text())

    _set_meta(job, chain, "text", "done")
    _update_params(job, len(chain.plots))
    job.mark(
        "script",
        intake="text",
        model=settings.text_model,
        title=chain.title,
        beats=len(chain.plots),
        characters=len(chain.characters),
        locations=len(chain.locations),
        props=len(chain.props),
    )
    report(f"[script] imported: {len(chain.plots)} beats, {len(screenplay.scenes)} scenes")
    return chain, screenplay


def run(job, settings: Settings, report: Callable[[str], None] = print):
    """Import if the job was created from a script and its artifacts are missing."""
    intake = job.meta.get("intake") or {}
    mode = intake.get("mode")
    if not mode:
        return None
    if job.plot_chain_path.is_file() and job.screenplay_path.is_file():
        return None
    # Once imported, the editable chain is authoritative. The script writer
    # fills a missing screenplay from it, including after a scoped rebuild.
    if intake.get("status") == "done":
        if job.plot_chain_path.is_file():
            return None
        if job.screenplay_path.is_file():
            raise IntakeError("Missing plot chain. Restore it before resuming the edited screenplay.")
    if mode == "text":
        return import_text(job, settings, report)
    if mode == "json":
        path = _intake_dir(job) / "input.json"
        if not path.is_file():
            raise IntakeError(f"{path} is missing; the imported bundle was not staged")
        import_bundle(job, read_json(path), source="json")
        return None
    raise IntakeError(f"unknown intake mode {mode!r}")


__all__ = ["BATCH_SIZE", "IntakeError", "import_bundle", "import_text", "run", "save_text", "validate_bundle"]
