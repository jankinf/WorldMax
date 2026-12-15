"""Which references a shot gets, and the photoreal first frame the video model starts from.

Image 0 is always the proxy's own first frame — the composition. After it, in
order: the place as it looks in this beat (time of day and state), each visible
character's canon image (the close-up for close shots), each visible prop in its
state. The image model copies identity from those and nothing else.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from contextvars import copy_context

from pathlib import Path
from typing import Callable

from PIL import Image

from worldmax.backends import image
from worldmax.core import ffmpeg, runlog
from worldmax.core.fingerprint import fingerprint, shot_inputs
from worldmax.core.config import REFERENCE_SIZE, Settings
from worldmax.core.jsonutil import read_json, write_json, write_text

from . import prompts
from .library import AssetError, variant_key

STAGE = "references"
MAX_REFERENCES = 8  # the image model's input budget: proxy frame + library images
CLOSE_SIZES = ("medium_close", "close_up", "extreme_close_up")

# How many subjects share one contact sheet. A reference is not a hint in the video
# model — it is a block of vision tokens in the same packed sequence the clip is
# denoised in, so packing four subjects per sheet keeps that sequence short.
SHEET_CELLS = 4
SHEET_CELL = 768          # one cell; a 2x2 sheet is therefore 1536x1536


def _sheet(paths: list[str], output: Path, columns: int) -> Path:
    """Lay the subject images out in ``columns`` columns, one subject per cell.

    The grid follows the subject count: one subject is one tile, two sit side by side,
    three or four form a 2x2. A sheet is square only when it is full — an empty cell is
    wasted resolution, and the model reads the sheet as one picture.
    """
    rows = max(1, (len(paths) + columns - 1) // columns)
    sheet = Image.new("RGB", (SHEET_CELL * columns, SHEET_CELL * rows), (128, 128, 128))
    for index, path in enumerate(paths):
        with Image.open(path) as source:
            tile = source.convert("RGB")
        # contain, not cover: a full body must not be cropped to fit the cell
        scale = min(SHEET_CELL / tile.width, SHEET_CELL / tile.height)
        tile = tile.resize((max(1, round(tile.width * scale)), max(1, round(tile.height * scale))),
                           Image.Resampling.LANCZOS)
        x = (index % columns) * SHEET_CELL + (SHEET_CELL - tile.width) // 2
        y = (index // columns) * SHEET_CELL + (SHEET_CELL - tile.height) // 2
        sheet.paste(tile, (x, y))
    output.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(output)
    return output


def identity_groups(shot: dict, lib: dict, entries: list[tuple[str, str]],
                    out_dir: Path | None = None) -> list[dict]:
    """Group this shot's library images into the appearance images the video model gets.

    Only what this shot shows is packed, and nothing is packed when there is nothing
    to pack:

    * the place is its own image, always — one shot is one place, and it is the layout
      and material reference, so it is never squeezed into a cell;
    * characters are packed four per sheet, in the shot's cast order: two characters
      make one side-by-side image, one character keeps his own image untouched;
    * props are packed four per sheet the same way; a single prop keeps its own image.

    ``out_dir`` is where the sheets are written; without it the groups describe the
    layout but no file is composed.
    """
    groups: list[dict] = []
    by_subject: dict[tuple[str, str], dict] = {}
    for label, path in entries:
        # entries_for emits "the place <name> — ...", "<name> — ...", "the object <name> — ...",
        # and the place label continues with " as it looks in this shot — ...", so the
        # " — " split alone would swallow the following words into the subject name.
        head = label.split(" — ")[0]
        if head.startswith("the place "):
            kind = "location"
            subject = head[len("the place "):].split(" as it looks")[0].strip()
        elif head.startswith("the object "):
            kind, subject = "prop", head[len("the object "):].strip()
        else:
            kind, subject = "character", head.strip()
        key = (kind, subject)
        if key in by_subject:                     # another view of the same subject
            by_subject[key]["paths"].append(path)
            by_subject[key]["labels"].append(label)
            continue
        group = {"subject": subject, "kind": kind, "paths": [path], "labels": [label]}
        by_subject[key] = group
        groups.append(group)

    # The place is a single image, never packed. Characters and props are packed four
    # per sheet in the shot's own order — only the ones this shot shows.
    sheets: list[dict] = []
    for kind in ("location", "character", "prop"):
        of_kind = [g for g in groups if g["kind"] == kind]
        if not of_kind:
            continue
        if kind == "location":
            group = of_kind[0]
            sheet = {"kind": kind, "subjects": [group["subject"]],
                     "paths": group["paths"][:1], "labels": group["labels"][:1]}
            if out_dir is not None:
                sheet["sheet"] = str(_sheet(sheet["paths"], out_dir / "sheet_location_1.png",
                                            columns=1)) if len(sheet["paths"]) > 1 else \
                                 sheet["paths"][0]
            sheets.append(sheet)
            continue
        for start in range(0, len(of_kind), SHEET_CELLS):
            chunk = of_kind[start:start + SHEET_CELLS]
            sheet = {"kind": kind,
                     "subjects": [g["subject"] for g in chunk],
                     "paths": [p for g in chunk for p in g["paths"]],
                     "labels": [label for g in chunk for label in g["labels"]]}
            if out_dir is not None:
                # One subject is passed through untouched: there is nothing to pack.
                if len(sheet["paths"]) == 1:
                    sheet["sheet"] = sheet["paths"][0]
                else:
                    columns = 1 if len(sheet["paths"]) == 2 else 2
                    name = f"sheet_{kind}_{start // SHEET_CELLS + 1}.png"
                    sheet["sheet"] = str(_sheet(sheet["paths"], out_dir / name, columns))
            sheets.append(sheet)
    return sheets


def resolve_state_ids(shot: dict, world: dict) -> list[str]:
    """Fill ``locationStateId`` / ``propStateIds`` from the world if the caller did not.

    The storyboard runs before the world exists, so it cannot record state ids; the
    shot coder fills them when it stages the shot. Any other caller — a re-run of the
    reference stage, a hand-driven repair — may pass the storyboard's own object
    instead, and then every lookup silently falls back to the plain image: the frame
    is painted as an unchanged room while the story says the room is empty. Resolving
    them here makes the reference stage correct on its own, and reports every lookup
    that had to fall back.
    """
    from worldmax.agents.world_coder.contract import state_id

    table = world.get("storyStates") or {}
    warnings: list[str] = []
    if not shot.get("locationStateId") and shot.get("locationState"):
        sid = state_id(table, "location", shot.get("location", ""), shot.get("locationState"))
        if sid:
            shot["locationStateId"] = sid
        else:
            warnings.append(f"the place has no state for {shot['locationState']!r}")
    ids = dict(shot.get("propStateIds") or {})
    for name, text in (shot.get("propStates") or {}).items():
        if name in ids or not text:
            continue
        sid = state_id(table, "prop", name, text)
        if sid:
            ids[name] = sid
        else:
            warnings.append(f"{name} has no state for {text!r}")
    if ids:
        shot["propStateIds"] = ids
    return warnings


def entries_for(shot: dict, lib: dict, world: dict | None = None,
                report: Callable[[str], None] | None = None) -> tuple[list[tuple[str, str]], list[str]]:
    """``([(label, path)], dropped)`` — the library images for this shot, most important first."""
    say = report or (lambda _line: None)
    if world:
        for warning in resolve_state_ids(shot, world):
            say(f"[shot {shot['idx']:03d}] {warning}; using the plain image")

    entries: list[tuple[str, str]] = []
    place = lib["locations"].get(shot["location"])
    if place:
        key = variant_key(shot.get("timeOfDay"), shot.get("locationStateId"))
        variant = place["variants"].get(key)
        if variant is None and (shot.get("timeOfDay") or shot.get("locationStateId")):
            # The story asks for a changed room and the library has no picture of it.
            # Painting from the base still works, but the frame will not match the
            # beat; say so instead of letting it pass as correct.
            available = ", ".join(sorted(place["variants"].keys())) or "none"
            say(f"[shot {shot['idx']:03d}] no scene variant for {key!r} "
                f"(have: {available}); using the base image")
        path = variant["path"] if variant else place["base"]
        entries.append((f"the place {shot['location']} as it looks in this shot — copy its materials, "
                        "colours and set dressing", path))
    view = "closeup" if shot.get("shotSize") in CLOSE_SIZES else "front"
    for name in shot.get("cast", []):
        portrait = lib["characters"].get(name)
        if portrait:
            entries.append((f"{name} — copy face, hair, build and outfit", portrait[view]))
    for name in shot.get("props", []):
        prop = lib["props"].get(name)
        if prop:
            sid = (shot.get("propStateIds") or {}).get(name)
            path = prop["states"][sid]["path"] if sid and sid in prop["states"] else prop["base"]
            entries.append((f"the object {name} — copy its look", path))
    keep = entries[:MAX_REFERENCES - 1]
    dropped = [label.split(" — ")[0] for label, _ in entries[MAX_REFERENCES - 1:]]
    missing = [path for _, path in keep if not Path(path).is_file()]
    if missing:
        raise AssetError(f"shot {shot['idx']}: library images missing {missing}; run the assets stage")
    return keep, dropped


def prepare_shot(settings: Settings, job, chain, shot: dict, lib: dict,
                 report: Callable[[str], None] = print, world: dict | None = None) -> dict:
    idx = shot["idx"]
    out = job.shot_dir(idx)
    reference = out / "reference.png"
    record_path = out / "reference_record.json"
    proxy = out / "proxy.mp4"
    if not proxy.is_file():
        raise FileNotFoundError(f"shot {idx} has no proxy.mp4; run the shots stage first")
    entries, dropped = entries_for(shot, lib, world, report)
    version = fingerprint(shot_inputs(shot), [proxy, *(Path(p) for _, p in entries)])
    record = read_json(record_path) if record_path.is_file() else {}
    if record.get("inputVersion", version) != version:
        raise AssetError(f"Inputs changed for shot {idx + 1}. Rebuild its reference frames before resuming.")
    tail = out / "reference_last.png"
    keyframes = settings.video_backend == "api" and settings.video_reference == "keyframes"
    for frame in ([reference, tail] if keyframes else [reference]):
        if frame.is_file():
            try:
                with Image.open(frame) as cached:
                    cached.load()
            except OSError as exc:
                raise AssetError(f"Invalid cached frame {frame}. Rebuild the reference frames explicitly.") from exc
    if reference.is_file() and record_path.is_file() and (not keyframes or tail.is_file()):
        # The record is only reusable if it still carries every field the video stage
        # reads. A record written before the appearance sheets existed has no
        # ``identity``, and returning it as-is would silently send the video model no
        # appearance reference at all. Recompute those fields from the existing image
        # instead of repainting: the painted frame is still correct.
        if record.get("identity") is None or any(
                not Path(item.get("sheet", "")).is_file() for item in record["identity"]):
            record["identity"] = identity_groups(shot, lib, entries, out)
            record["dropped"] = dropped
            write_json(record_path, record)
            report(f"[shot {idx:03d}] appearance sheets composed from the existing reference")
        runlog.event("reference.reused")
        return record
    if dropped:
        report(f"[shot {idx:03d}] reference limit reached; not sent: {dropped}")
    first = ffmpeg.first_frame(proxy, out / "proxy_first.png")
    # The appearance the image model is given, and the appearance the video model will
    # be given, are the same composed sheets: place alone, characters packed four per
    # sheet, props packed four per sheet, restricted to what this shot shows. One
    # decision, made once, so the painted frame and the clip cannot disagree about
    # what the film is supposed to look like.
    identity = identity_groups(shot, lib, entries, out)
    evidence = [sheet["sheet"] for sheet in identity
                if Path(sheet["sheet"]).is_file() and Path(sheet["sheet"]) not in
                {str(Path(first))}]
    prompt = prompts.shot_frame(shot, chain, identity)
    write_text(out / "reference_prompt.txt", prompt)
    if not reference.is_file():
        image.generate(settings, prompt, reference, references=[first] + [Path(p) for p in evidence],
                       size=REFERENCE_SIZE)
    record = {"inputVersion": version, "idx": idx, "reference": str(reference), "proxyFrame": str(first),
              "library": [{"label": label, "path": path} for label, path in entries],
              "dropped": dropped, "model": settings.image_model, "identity": identity}

    # Persist first-frame provenance even if the following paid call fails.
    write_json(record_path, record)
    # The tail frame exists only for the ``keyframes`` API mode, which sends a first
    # and a last still and no proxy video — there the tail is the shot's only t=end
    # constraint. Every other path carries motion with the proxy clip and needs no
    # tail, so it is not drawn and not paid for.
    if keyframes:
        tail_prompt = ("This is the LAST frame of the same shot: same scene, same people, "
                       "same place; only pose and position are as in Image 0.\n\n" + prompt)
        if not tail.is_file():
            image.generate(settings, tail_prompt, tail,
                           references=[ffmpeg.last_frame(proxy, out / "proxy_last.png")]
                           + [Path(p) for _, p in entries], size=REFERENCE_SIZE)
        write_text(out / "reference_last_prompt.txt", tail_prompt)
        record["reference_last"] = str(tail)
    write_json(record_path, record)
    return record


def run(settings: Settings, job, chain, shot_list, lib: dict, *,
        report: Callable[[str], None] = print, world: dict | None = None) -> list[dict]:
    """Paint every shot's first frame, in parallel.

    ``world`` lets each shot resolve its own state ids, so a caller that hands over the
    storyboard's shot objects (which predate the world) still gets the right scene
    variant instead of silently falling back to the unchanged place.
    """
    ready = [shot for shot in shot_list.shots if (job.shot_dir(shot["idx"]) / "proxy.mp4").is_file()]
    records: dict[int, dict] = {}
    errors = []
    done = 0

    def prepare(shot):
        with runlog.span("reference", shot=shot["idx"]):
            return prepare_shot(settings, job, chain, shot, lib, report, world)

    with ThreadPoolExecutor(max_workers=max(1, settings.image_workers)) as pool:
        futures = {pool.submit(copy_context().run, prepare, shot): shot["idx"]
                   for shot in ready}
        for future in as_completed(futures):
            idx = futures[future]
            try:
                records[idx] = future.result()
                done += 1
                job.progress(STAGE, done, len(ready), f"shot {idx:03d}: {done}/{len(ready)}")
                report(f"[shot {idx:03d}] reference ready")
            except Exception as exc:
                errors.append(f"shot {idx}: {type(exc).__name__}: {exc}")
    if errors:
        raise AssetError("some shot references failed (re-run to retry only these):\n  " + "\n  ".join(errors))
    job.mark(STAGE, done=len(records), total=len(shot_list.shots))
    return [records[idx] for idx in sorted(records)]


__all__ = ["MAX_REFERENCES", "STAGE", "entries_for", "prepare_shot", "run"]
