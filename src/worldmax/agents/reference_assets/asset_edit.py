"""Editing one reference-library image: replace it, repaint it, or override its description.

The library is canon: every shot reference copies identity from it. So an edit here
is small but consequential — the image file is archived before it is replaced, and
only the shots whose `reference_record.json` actually used that file are marked
stale. Nothing is regenerated automatically; the user chooses the rebuild.
"""

from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Callable

from PIL import Image, ImageOps

from worldmax.backends import image
from worldmax.core.config import REFERENCE_SIZE, Settings
from worldmax.core.jsonutil import read_json, write_json

from . import prompts
from .library import (
    PORTRAIT_SIZE,
    SQUARE_SIZE,
    AssetError,
    asset_path,
    effective_description,
    extra_direction,
    load_overrides,
    override_for,
    override_key,
    render_path,
    save_overrides,
    variant_key,
    with_direction,
)

KIND_CATEGORY = {"character": "characters", "location": "locations", "prop": "props"}
CLOSE_SIZES = ("medium_close", "close_up", "extreme_close_up")


def _default_size(kind: str, slot: str) -> tuple[int, int]:
    if kind == "character":
        return PORTRAIT_SIZE if slot == "front" else SQUARE_SIZE
    if kind == "location":
        return REFERENCE_SIZE
    return SQUARE_SIZE


def resolve(job, lib: dict, selector: dict) -> dict:
    """Resolve a client selector to a canonical target, prompt inputs and references."""
    kind = str(selector.get("kind") or "")
    name = str(selector.get("name") or "")
    slot = str(selector.get("slot") or ("front" if kind == "character" else "base"))
    category = KIND_CATEGORY.get(kind)
    if not category:
        raise AssetError(f"unknown asset kind {kind!r}; use character, location or prop")
    entry = (lib.get(category) or {}).get(name)
    if not isinstance(entry, dict):
        raise AssetError(f"{kind} {name!r} is not in the reference library")
    if kind == "character":
        if slot not in ("front", "closeup"):
            raise AssetError(f"character {name!r} has no slot {slot!r}")
        references = [] if slot == "front" else [asset_path(job, kind, name, "front")]
        time_of_day, state = "", ""
    elif kind == "location":
        if slot == "base":
            references = [render_path(job, kind, name, "base")]
            time_of_day, state = "", ""
        else:
            variant = (entry.get("variants") or {}).get(slot)
            if not variant:
                raise AssetError(f"location {name!r} has no variant {slot!r}")
            references = [render_path(job, kind, name, slot), asset_path(job, kind, name, "base")]
            time_of_day, state = variant.get("timeOfDay") or "", variant.get("state") or ""
    else:
        if slot == "base":
            references = [render_path(job, kind, name, "base")]
            time_of_day, state = "", ""
        else:
            state_entry = (entry.get("states") or {}).get(slot)
            if not state_entry:
                raise AssetError(f"prop {name!r} has no state {slot!r}")
            references = [render_path(job, kind, name, slot), asset_path(job, kind, name, "base")]
            time_of_day, state = "", state_entry.get("state") or ""
    return {
        "kind": kind,
        "name": name,
        "slot": slot,
        "target": asset_path(job, kind, name, slot),
        "references": references,
        "size": _default_size(kind, slot),
        "timeOfDay": time_of_day,
        "state": state,
    }


def _row(rows, name: str, label: str) -> dict:
    row = next((item for item in rows if item.get("name") == name), None)
    if row is None:
        raise AssetError(f"{label} {name!r} is not in the plot chain; edit the chain first")
    return row


def build_prompt(chain, resolved: dict, overrides: dict) -> str:
    kind, name, slot = resolved["kind"], resolved["name"], resolved["slot"]
    if kind == "character":
        character = _row(chain.characters, name, "character")
        if slot == "front":
            description = effective_description(overrides, kind, name, slot, character["appearance"])
            base = prompts.character_front({**character, "appearance": description}, chain)
        else:
            base = prompts.character_closeup(character, chain)
        direction = extra_direction(overrides, kind, name, slot, description_is_direction=slot != "front")
    elif kind == "location":
        location = _row(chain.locations, name, "location")
        if slot == "base":
            description = effective_description(overrides, kind, name, slot, location["description"])
            base = prompts.location_base({**location, "description": description}, chain)
        else:
            base = prompts.location_variant(location, chain, resolved["timeOfDay"], resolved["state"])
        direction = extra_direction(overrides, kind, name, slot, description_is_direction=slot != "base")
    else:
        prop = _row(chain.props, name, "prop")
        if slot == "base":
            description = effective_description(overrides, kind, name, slot, prop["description"])
            base = prompts.prop_base({**prop, "description": description}, chain)
        else:
            base = prompts.prop_state(prop, chain, resolved["state"])
        direction = extra_direction(overrides, kind, name, slot, description_is_direction=slot != "base")
    return with_direction(base, direction)


def _record_path(path_value: str, job) -> Path | None:
    """Library paths are absolute; copied jobs may keep the old root, so fall back to assets/."""
    path = Path(path_value)
    if path.is_absolute():
        try:
            relative = path.resolve().relative_to(job.root.resolve())
            return (job.root / relative).resolve()
        except ValueError:
            pass
    parts = path.parts
    if "assets" in parts:
        index = parts.index("assets")
        return (job.root / Path(*parts[index:])).resolve()
    return None


def affected_shots(job, target: Path, selector: dict | None = None) -> list[int]:
    """Shots whose reference frame used this image; falls back to the shot's cast/place."""
    target = Path(target).resolve()
    shots = []
    try:
        shots = read_json(job.shots_path).get("shots") or []
    except (OSError, ValueError):
        pass
    by_idx = {shot.get("idx"): shot for shot in shots}
    affected: set[int] = set()
    if not job.shots_dir.is_dir():
        return []
    for folder in sorted(job.shots_dir.glob("shot_*")):
        try:
            idx = int(folder.name.split("_", 1)[1])
        except (IndexError, ValueError):
            continue
        record_path = folder / "reference_record.json"
        matched = False
        if record_path.is_file():
            try:
                record = read_json(record_path)
                matched = any(
                    _record_path(item.get("path", ""), job) == target
                    for item in record.get("library") or []
                    if item.get("path")
                )
            except (OSError, ValueError):
                matched = False
        elif selector is not None and (folder / "reference.png").is_file():
            matched = _semantic_match(by_idx.get(idx), selector)
        if matched:
            affected.add(idx)
    return sorted(affected)


def _semantic_match(shot: dict | None, selector: dict) -> bool:
    if not shot:
        return False
    kind, name, slot = selector.get("kind"), selector.get("name"), selector.get("slot")
    if kind == "character":
        close = shot.get("shotSize") in CLOSE_SIZES
        return name in (shot.get("cast") or []) and close == (slot == "closeup")
    if kind == "location":
        if shot.get("location") != name:
            return False
        if slot == "base":
            return True
        return variant_key(shot.get("timeOfDay"), shot.get("locationStateId")) == slot
    if kind == "prop":
        if name not in (shot.get("props") or []):
            return False
        if slot == "base":
            return True
        return (shot.get("propStateIds") or {}).get(name) == slot
    return False


def mark_changed(job, target: Path, selector: dict, reason: str) -> list[int]:
    affected = affected_shots(job, target, selector)
    if affected:
        job.mark_stale(["references", "video", "final"], reason, shots=affected)
    return affected


def save_description(job, selector: dict, description: str | None, prompt_extra: str | None = None) -> dict:
    overrides = load_overrides(job)
    key = override_key(selector["kind"], selector["name"], selector.get("slot", "base"))
    entry = dict(override_for(overrides, selector["kind"], selector["name"], selector.get("slot", "base")))
    if description is not None:
        entry["description"] = str(description)
    if prompt_extra is not None:
        entry["promptExtra"] = str(prompt_extra)
    entry["updated"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    overrides[key] = entry
    save_overrides(job, overrides)
    return entry


def replace(job, selector: dict, source: str | Path, report: Callable[[str], None] = print) -> dict:
    resolved = resolve(job, read_json(job.assets_dir / "library.json"), selector)
    target: Path = resolved["target"]
    try:
        with Image.open(source) as opened:
            opened.load()
            picture = opened.convert("RGB")
    except Exception as exc:
        raise AssetError(f"the uploaded file is not a readable image: {exc}") from exc
    if max(picture.size) > 12000:
        raise AssetError(f"the uploaded image is too large ({picture.size[0]}x{picture.size[1]})")
    if target.is_file():
        with Image.open(target) as current:
            size = current.size
    else:
        size = resolved["size"]
    fitted = ImageOps.fit(picture, size, method=Image.Resampling.LANCZOS)
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_name(f".{target.stem}.upload-{time.time_ns()}.png")
    fitted.save(temp, format="PNG")
    if target.is_file():
        job.archive_paths([target], label="asset", stages=(), stale=())
    os.replace(temp, target)
    report(f"[asset] replaced {resolved['kind']} {resolved['name']} [{resolved['slot']}]")
    affected = mark_changed(job, target, selector, f"{resolved['kind']} {resolved['name']} image replaced")
    return {"target": str(target), "affectedShots": affected, "size": list(size)}


def regenerate(
    settings: Settings, job, chain, lib: dict, request: dict, report: Callable[[str], None] = print
) -> dict:
    selector = {"kind": request.get("kind"), "name": request.get("name"), "slot": request.get("slot")}
    resolved = resolve(job, lib, selector)
    target: Path = resolved["target"]
    missing = [str(path) for path in resolved["references"] if not Path(path).is_file()]
    if missing:
        raise AssetError(
            f"the world stills this image is repainted from are missing: {missing}; "
            "rebuild the assets stage first"
        )
    overrides = load_overrides(job)
    prompt = build_prompt(chain, resolved, overrides)
    extra = str(request.get("prompt") or "").strip()
    if extra:
        prompt = with_direction(prompt, extra)
    if target.is_file():
        with Image.open(target) as current:
            size = current.size
    else:
        size = resolved["size"]
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_name(f".{target.stem}.regen-{time.time_ns()}.png")
    report(
        f"[asset] repainting {resolved['kind']} {resolved['name']} [{resolved['slot']}] "
        f"at {size[0]}x{size[1]}"
    )
    try:
        image.generate(
            settings,
            prompt,
            temp,
            references=[Path(path) for path in resolved["references"]],
            size=f"{size[0]}x{size[1]}",
        )
    except BaseException:
        temp.unlink(missing_ok=True)
        raise
    if target.is_file():
        job.archive_paths([target], label="asset", stages=(), stale=())
    os.replace(temp, target)
    update_library_description(job, lib, resolved, overrides)
    affected = mark_changed(job, target, selector, f"{resolved['kind']} {resolved['name']} image repainted")
    return {"target": str(target), "affectedShots": affected}


def update_library_description(job, lib: dict, resolved: dict, overrides: dict) -> None:
    category = KIND_CATEGORY[resolved["kind"]]
    entry = (lib.get(category) or {}).get(resolved["name"])
    if not isinstance(entry, dict):
        return
    if resolved["slot"] in ("front", "base"):
        description = override_for(overrides, resolved["kind"], resolved["name"], resolved["slot"])
        if str(description.get("description") or "").strip():
            entry["description"] = str(description["description"]).strip()
    write_json(job.assets_dir / "library.json", lib)


__all__ = [
    "affected_shots",
    "build_prompt",
    "mark_changed",
    "regenerate",
    "replace",
    "resolve",
    "save_description",
    "update_library_description",
]
