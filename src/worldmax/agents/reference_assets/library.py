"""The reference library: canon images for every registered object, built from the world.

Order matters, and is fixed:

1. **World stills.** Through ``setView`` the world photographs every location
   from its ``establishing`` camera — plain, and once per (time of day, state) the
   story uses — and every prop, plain and in each state.
2. **Canon images.** Character portraits from text; location and prop images
   repainted from their stills. These run in parallel.
3. **Variants.** Close-ups from the portrait; each location variant from its
   still *and* the canon image of that place; each prop state likewise. Parallel.

A variant is always made with its canon image as a reference, so "the same room
at night, ransacked" is the same room. Nothing on disk is redrawn.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from contextvars import copy_context
from pathlib import Path
from typing import Callable

from worldmax.backends import image
from worldmax.core.runlog import event, span
from worldmax.core.config import REFERENCE_SIZE, Settings
from worldmax.core.jsonutil import read_json, slug, write_json
from worldmax.core.render import render_stills

from . import prompts

PORTRAIT_SIZE = (1024, 1536)
SQUARE_SIZE = (1024, 1024)
NORMAL = "normal"


class AssetError(RuntimeError):
    pass


def variant_key(time_of_day: str | None, state_id: str | None) -> str:
    return f"{slug(time_of_day or '', 'default')}__{state_id or NORMAL}"


# --------------------------------------------------------------------------- per-image overrides


def overrides_path(job) -> Path:
    return job.assets_dir / "overrides.json"


def load_overrides(job) -> dict:
    path = overrides_path(job)
    try:
        payload = read_json(path)
    except (OSError, ValueError):
        return {}
    return payload if isinstance(payload, dict) else {}


def save_overrides(job, overrides: dict) -> None:
    write_json(overrides_path(job), overrides)


def override_key(kind: str, name: str, slot: str) -> str:
    return f"{kind}:{name}:{slot}"


def override_for(overrides: dict, kind: str, name: str, slot: str) -> dict:
    entry = overrides.get(override_key(kind, name, slot))
    return entry if isinstance(entry, dict) else {}


def effective_description(overrides: dict, kind: str, name: str, slot: str, fallback: str) -> str:
    value = str(override_for(overrides, kind, name, slot).get("description") or "").strip()
    return value or fallback


def extra_direction(
    overrides: dict, kind: str, name: str, slot: str, *, description_is_direction: bool = False
) -> str:
    """Prompt text added after the standard prompt: an explicit art-direction override."""
    entry = override_for(overrides, kind, name, slot)
    parts = []
    if description_is_direction and str(entry.get("description") or "").strip():
        parts.append(str(entry["description"]).strip())
    if str(entry.get("promptExtra") or "").strip():
        parts.append(str(entry["promptExtra"]).strip())
    return "\n\n".join(parts)


def with_direction(prompt: str, direction: str) -> str:
    if not direction:
        return prompt
    return f"{prompt}\n\nAdditional direction from the art director (follow it; keep every other rule): {direction}"


def asset_path(job, kind: str, name: str, slot: str) -> Path:
    """Canonical path of one library image; never trust a path supplied by a client."""
    root = job.assets_dir
    stem = slug(name, kind)
    if kind == "character":
        if slot not in ("front", "closeup"):
            raise AssetError(f"character {name!r} has no image slot {slot!r}")
        return root / "characters" / stem / f"{slot}.png"
    if kind == "location":
        folder = root / "locations" / stem
        if slot == "base":
            return folder / "base.png"
        return folder / "variants" / f"{slot}.png"
    if kind == "prop":
        folder = root / "props" / stem
        if slot == "base":
            return folder / "base.png"
        return folder / "states" / f"{slot}.png"
    raise AssetError(f"unknown asset kind {kind!r}")


def render_path(job, kind: str, name: str, slot: str) -> Path:
    """The world still an image was repainted from (missing for character portraits)."""
    stem = slug(name, kind)
    root = job.assets_dir
    if kind == "location":
        folder = root / "locations" / stem
        return folder / ("render.png" if slot == "base" else f"variants/{slot}_render.png")
    if kind == "prop":
        folder = root / "props" / stem
        return folder / ("render.png" if slot == "base" else f"states/{slot}_render.png")
    raise AssetError(f"{kind} images are not repainted from a world still")


def _state_text(world: dict, kind: str, name: str, state_id: str) -> str:
    table = world["storyStates"]["locations" if kind == "location" else "props"].get(name, {})
    return next(s["text"] for s in table.get("states", []) if s["id"] == state_id)


def _location_variants(chain, world: dict) -> dict[str, set[tuple[str, str | None]]]:
    """Every (time of day, state id) each location appears in, excluding its plain look."""
    found: dict[str, set] = {item["name"]: set() for item in chain.locations}
    states = world["storyStates"]["locations"]
    for plot in chain.plots:
        name = plot["location"]
        text = str(plot.get("locationState") or "").strip()
        sid = next((s["id"] for s in states.get(name, {}).get("states", []) if s["text"] == text), None)
        time_of_day = str(plot.get("timeOfDay") or "").strip()
        if time_of_day or sid:
            found[name].add((time_of_day, sid))
    return found


def _parallel(tasks: list[tuple[str, Callable[[], object]]], workers: int, report) -> None:
    if not tasks:
        return
    errors = []

    def draw_one(index, task):
        with span("asset", item=index):
            return task()

    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        futures = {
            pool.submit(copy_context().run, draw_one, i, task): label for i, (label, task) in enumerate(tasks)
        }
        for future in as_completed(futures):
            label = futures[future]
            try:
                future.result()
                report(f"[assets] {label}: done")
            except Exception as exc:  # finish the others; every finished image is kept
                errors.append(f"{label}: {type(exc).__name__}: {exc}")
                report(f"[assets] {label}: FAILED {exc}")
    if errors:
        raise AssetError(
            "some references could not be drawn (re-run to retry only these):\n  " + "\n  ".join(errors)
        )


def build(settings: Settings, job, chain, world: dict, report: Callable[[str], None] = print) -> dict:
    root = job.assets_dir
    overrides = load_overrides(job)
    lib: dict = {"characters": {}, "locations": {}, "props": {}}
    stills: list[tuple[dict, Path]] = []
    first: list[tuple[str, Callable[[], object] | None]] = []
    second: list[tuple[str, Callable[[], object] | None]] = []

    def draw(prompt: str, output: Path, references: list[Path], size) -> Callable | None:
        """A drawing task, or ``None`` when the image is already on disk (never redraw)."""
        if output.is_file():
            event("asset.reused")
            return None
        return lambda: image.generate(settings, prompt, output, references=references, size=size)

    def still(spec: dict, output: Path) -> Path:
        if not output.is_file():
            stills.append((spec, output))
        return output

    for character in chain.characters:
        name = character["name"]
        folder = root / "characters" / slug(name)
        front, close = folder / "front.png", folder / "closeup.png"
        appearance = effective_description(overrides, "character", name, "front", character["appearance"])
        front_character = {**character, "appearance": appearance}
        lib["characters"][name] = {"front": str(front), "closeup": str(close), "description": appearance}
        first.append(
            (
                f"portrait {name}",
                draw(
                    with_direction(
                        prompts.character_front(front_character, chain),
                        extra_direction(overrides, "character", name, "front"),
                    ),
                    front,
                    [],
                    PORTRAIT_SIZE,
                ),
            )
        )
        second.append(
            (
                f"close-up {name}",
                draw(
                    with_direction(
                        prompts.character_closeup(character, chain),
                        extra_direction(
                            overrides, "character", name, "closeup", description_is_direction=True
                        ),
                    ),
                    close,
                    [front],
                    SQUARE_SIZE,
                ),
            )
        )

    variants = _location_variants(chain, world)
    for location in chain.locations:
        name = location["name"]
        folder = root / "locations" / slug(name)
        render = still(
            {"kind": "location", "name": name, "camera": "establishing", "state": None, "timeOfDay": None},
            folder / "render.png",
        )
        base = folder / "base.png"
        description = effective_description(overrides, "location", name, "base", location["description"])
        base_location = {**location, "description": description}
        entry = {"base": str(base), "render": str(render), "description": description, "variants": {}}
        first.append(
            (
                f"place {name}",
                draw(
                    with_direction(
                        prompts.location_base(base_location, chain),
                        extra_direction(overrides, "location", name, "base"),
                    ),
                    base,
                    [render],
                    REFERENCE_SIZE,
                ),
            )
        )
        for time_of_day, sid in sorted(variants[name], key=lambda v: (v[0], v[1] or "")):
            key = variant_key(time_of_day, sid)
            v_render = still(
                {
                    "kind": "location",
                    "name": name,
                    "camera": "establishing",
                    "state": sid,
                    "timeOfDay": time_of_day or None,
                },
                folder / "variants" / f"{key}_render.png",
            )
            v_image = folder / "variants" / f"{key}.png"
            text = _state_text(world, "location", name, sid) if sid else ""
            entry["variants"][key] = {
                "path": str(v_image),
                "render": str(v_render),
                "timeOfDay": time_of_day,
                "stateId": sid,
                "state": text,
            }
            second.append(
                (
                    f"place {name} [{time_of_day or '-'} / {text or '-'}]",
                    draw(
                        with_direction(
                            prompts.location_variant(location, chain, time_of_day, text),
                            extra_direction(overrides, "location", name, key, description_is_direction=True),
                        ),
                        v_image,
                        [v_render, base],
                        REFERENCE_SIZE,
                    ),
                )
            )
        lib["locations"][name] = entry

    for prop in chain.props:
        name = prop["name"]
        folder = root / "props" / slug(name)
        render = still({"kind": "prop", "name": name, "state": None}, folder / "render.png")
        base = folder / "base.png"
        description = effective_description(overrides, "prop", name, "base", prop["description"])
        base_prop = {**prop, "description": description}
        entry = {"base": str(base), "render": str(render), "description": description, "states": {}}
        first.append(
            (
                f"prop {name}",
                draw(
                    with_direction(
                        prompts.prop_base(base_prop, chain), extra_direction(overrides, "prop", name, "base")
                    ),
                    base,
                    [render],
                    SQUARE_SIZE,
                ),
            )
        )
        for state in world["storyStates"]["props"].get(name, {}).get("states", []):
            s_render = still(
                {"kind": "prop", "name": name, "state": state["id"]},
                folder / "states" / f"{state['id']}_render.png",
            )
            s_image = folder / "states" / f"{state['id']}.png"
            entry["states"][state["id"]] = {
                "path": str(s_image),
                "render": str(s_render),
                "state": state["text"],
            }
            second.append(
                (
                    f"prop {name} [{state['text']}]",
                    draw(
                        with_direction(
                            prompts.prop_state(prop, chain, state["text"]),
                            extra_direction(
                                overrides, "prop", name, state["id"], description_is_direction=True
                            ),
                        ),
                        s_image,
                        [s_render, base],
                        SQUARE_SIZE,
                    ),
                )
            )
        lib["props"][name] = entry

    pending_first = [(label, task) for label, task in first if task is not None]
    pending_second = [(label, task) for label, task in second if task is not None]
    report(
        f"[assets] {len(stills)} world stills to take, {len(pending_first) + len(pending_second)} images to draw "
        "(everything else is kept)"
    )
    render_stills(job.world_dir, stills)
    _parallel(pending_first, settings.image_workers, report)
    _parallel(pending_second, settings.image_workers, report)
    write_json(root / "library.json", lib)
    job.mark(
        "assets",
        characters=len(lib["characters"]),
        locations=len(lib["locations"]),
        props=len(lib["props"]),
        drawn=len(pending_first) + len(pending_second),
        model=settings.image_model,
    )
    return lib


def load(job) -> dict:
    path = job.assets_dir / "library.json"
    if not path.is_file():
        raise FileNotFoundError(f"{path} is missing; run the assets stage first")
    return read_json(path)


__all__ = [
    "AssetError",
    "asset_path",
    "build",
    "effective_description",
    "extra_direction",
    "load",
    "load_overrides",
    "override_for",
    "override_key",
    "overrides_path",
    "render_path",
    "save_overrides",
    "variant_key",
    "with_direction",
]
