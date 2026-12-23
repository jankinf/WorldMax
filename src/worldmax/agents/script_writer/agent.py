"""The script writer: an idea in, a validated plot chain and its screenplay out.

Two passes, one agent, because both answer "what does the story say":

1. **Plot chain** — the skeleton, and the world's identity tables. Validated
   hard (stages, causal edges, setups, no duplicate or unused rows) because the
   world coder builds one object per row.
2. **Screenplay** — dialogue and action written onto each beat, in batches that
   see the previous scene's tail and every character's last lines, so voices do
   not drift across a long film.

A completed plot chain can be reused if screenplay generation fails.
"""

from __future__ import annotations

from typing import Callable

from worldmax.core.runlog import event
from worldmax.core.config import ConfigError, Settings
from worldmax.core.jsonutil import read_json, write_json, write_text
from worldmax.backends.llm import LLMError, chat_json

from . import screenplay_prompts
from .plot_models import PlotChain, PlotRequest, describe
from .plot_prompts import build_messages, repair_prompt
from .screenplay_models import Screenplay, validate_scenes

STAGE = "script"
BATCH_SIZE = 4
VOICE_MEMORY_LINES = 3


# --------------------------------------------------------------------------- plot chain


def write_plot_chain(
    settings: Settings, request: PlotRequest, on_attempt: Callable[[int, str], None] | None = None
) -> PlotChain:
    def accept(payload: dict) -> PlotChain:
        chain = PlotChain.from_dict(payload)
        if len(chain.plots) != request.target_plot_count:
            raise ValueError(f"{len(chain.plots)} beats; exactly {request.target_plot_count} were requested")
        return chain

    return chat_json(
        settings, build_messages(request), accept, attempts=2, repair=repair_prompt, on_attempt=on_attempt
    )


# --------------------------------------------------------------------------- screenplay


def _batches(count: int, size: int = BATCH_SIZE) -> list[list[int]]:
    ids = list(range(1, count + 1))
    groups = [ids[i : i + size] for i in range(0, count, size)]
    if len(groups) > 1 and len(groups[-1]) * 2 < size:  # no lonely last scene
        groups[-2].extend(groups.pop())
    return groups


def _previous_tail(scenes: list[dict], limit: int = 200) -> str:
    if not scenes:
        return ""
    last = scenes[-1]
    parts = [f"[情节 {last['plotId']}] {last['sceneHeading']}", last["actionBlock"][-limit:]]
    parts += [f"{d['character']}：{d['line']}" for d in last.get("dialogues", [])[-2:]]
    return "\n".join(parts)


def _voice_memory(scenes: list[dict]) -> dict[str, list[str]]:
    memory: dict[str, list[str]] = {}
    for scene in scenes:
        for line in scene.get("dialogues", []):
            memory.setdefault(line["character"], []).append(line["line"])
    return {name: lines[-VOICE_MEMORY_LINES:] for name, lines in memory.items()}


def write_screenplay(
    settings: Settings, chain: PlotChain, report: Callable[[str], None] = print
) -> Screenplay:
    scenes: list[dict] = []
    groups = _batches(len(chain.plots))
    for index, plot_ids in enumerate(groups, start=1):
        span = f"beats {plot_ids[0]}-{plot_ids[-1]}"
        messages = screenplay_prompts.messages(
            chain, plot_ids, previous_scene=_previous_tail(scenes), voice_memory=_voice_memory(scenes)
        )
        batch = chat_json(
            settings,
            messages,
            lambda payload, ids=plot_ids: validate_scenes(payload.get("scenes"), chain, ids),
            attempts=2,
            repair=lambda error, ids=plot_ids: screenplay_prompts.repair(error, ids),
            on_attempt=lambda attempt, note, span=span: report(
                f"[script] screenplay batch {index}/{len(groups)} ({span}) {note}"
            ),
        )
        scenes.extend(batch)
    return Screenplay(
        title=chain.title,
        logline=chain.script["logline"],
        genreNote=chain.script.get("toneAndTheme", ""),
        characters=chain.characters,
        scenes=scenes,
    )


# --------------------------------------------------------------------------- stage


def run(
    job,
    *,
    plot_count: int = 8,
    keywords: list[str] | None = None,
    visual_style: str = "cinematic_realism",
    genre: str = "modern_urban",
    protagonist_seed: str = "",
    extra_requirements: str = "",
    settings: Settings | None = None,
    report: Callable[[str], None] = print,
) -> tuple[PlotChain, Screenplay]:
    settings = settings or Settings.load()

    if job.plot_chain_path.is_file():
        chain = load_chain(job)
        event("plot_chain.reused")
        report(f"[script] plot chain kept: {job.plot_chain_path}")
    else:
        request = PlotRequest(
            idea=job.idea,
            target_plot_count=plot_count,
            keywords=keywords or [],
            working_title=job.meta.get("title", ""),
            visual_style=visual_style,
            genre=genre,
            protagonist_seed=protagonist_seed,
            extra_requirements=extra_requirements,
        )
        report(f"[script] writing a {plot_count}-beat plot chain with {settings.text_model}")
        chain = write_plot_chain(
            settings, request, on_attempt=lambda attempt, note: report(f"[script] plot chain {note}")
        )
        write_json(job.plot_chain_path, chain.to_dict())
        report(describe(chain))

    if job.screenplay_path.is_file():
        screenplay = Screenplay.from_dict(read_json(job.screenplay_path))
        event("screenplay.reused")
        report(f"[script] screenplay kept: {job.screenplay_path}")
    else:
        screenplay = write_screenplay(settings, chain, report)
        write_json(job.screenplay_path, screenplay.to_dict())
        write_text(job.script_dir / "screenplay.txt", screenplay.render_text())
        for finding in screenplay.lint():
            report(f"[script] review: {finding}")

    job.mark(
        STAGE,
        model=settings.text_model,
        title=chain.title,
        beats=len(chain.plots),
        characters=len(chain.characters),
        locations=len(chain.locations),
        props=len(chain.props),
    )
    return chain, screenplay


def load_chain(job) -> PlotChain:
    """Load the chain with the validation mode it was saved under."""
    mode = str((job.meta.get("scriptMode") or "generated"))
    return PlotChain.from_dict(read_json(job.plot_chain_path), mode=mode)


def load(job) -> tuple[PlotChain, Screenplay]:
    for path in (job.plot_chain_path, job.screenplay_path):
        if not path.is_file():
            raise FileNotFoundError(f"{path} is missing; run the script stage first")
    return load_chain(job), Screenplay.from_dict(read_json(job.screenplay_path))


__all__ = [
    "STAGE",
    "ConfigError",
    "LLMError",
    "load",
    "load_chain",
    "run",
    "write_plot_chain",
    "write_screenplay",
]
