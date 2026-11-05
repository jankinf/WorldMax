"""Which references a shot gets, and the photoreal first frame the video model starts from.

Image 0 is always the proxy's own first frame — the composition. After it, in
order: the place as it looks in this beat (time of day and state), each visible
character's canon image (the close-up for close shots), each visible prop in its
state. The image model copies identity from those and nothing else.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Callable

from core import ffmpeg, image
from core.config import REFERENCE_SIZE, Settings
from core.jsonutil import read_json, write_json, write_text

from . import prompts
from .library import AssetError, variant_key

STAGE = "references"
MAX_REFERENCES = 8  # including the proxy frame
CLOSE_SIZES = ("medium_close", "close_up", "extreme_close_up")


def entries_for(shot: dict, lib: dict) -> tuple[list[tuple[str, str]], list[str]]:
    """``([(label, path)], dropped)`` — the library images for this shot, most important first."""
    entries: list[tuple[str, str]] = []
    place = lib["locations"].get(shot["location"])
    if place:
        variant = place["variants"].get(variant_key(shot.get("timeOfDay"), shot.get("locationStateId")))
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
                 report: Callable[[str], None] = print) -> dict:
    idx = shot["idx"]
    out = job.shot_dir(idx)
    reference = out / "reference.png"
    record_path = out / "reference_record.json"
    if reference.is_file() and record_path.is_file():
        return read_json(record_path)
    proxy = out / "proxy.mp4"
    if not proxy.is_file():
        raise FileNotFoundError(f"shot {idx} has no proxy.mp4; run the shots stage first")
    entries, dropped = entries_for(shot, lib)
    if dropped:
        report(f"[shot {idx:03d}] reference limit reached; not sent: {dropped}")
    first = ffmpeg.first_frame(proxy, out / "proxy_first.png")
    prompt = prompts.shot_frame(shot, chain, entries)
    write_text(out / "reference_prompt.txt", prompt)
    image.generate(settings, prompt, reference, references=[first] + [Path(p) for _, p in entries],
                   size=REFERENCE_SIZE)
    record = {"idx": idx, "reference": str(reference), "proxyFrame": str(first),
              "library": [{"label": label, "path": path} for label, path in entries],
              "dropped": dropped, "model": settings.image_model}

    # The API backend conditions on a first and a last keyframe. Its tail must be a
    # photoreal frame too: sending the blockout's last frame makes the clip morph
    # back into boxes at the end. The local backend needs no tail (it conditions on
    # the whole proxy), so this is drawn only when it will be used.
    if settings.video_backend == "api":
        tail = out / "reference_last.png"
        tail_prompt = ("This is the LAST frame of the same shot: same scene, same people, "
                       "same place; only pose and position are as in Image 0.\n\n" + prompt)
        image.generate(settings, tail_prompt, tail,
                       references=[ffmpeg.last_frame(proxy, out / "proxy_last.png")]
                       + [Path(p) for _, p in entries], size=REFERENCE_SIZE)
        write_text(out / "reference_last_prompt.txt", tail_prompt)
        record["reference_last"] = str(tail)
    write_json(record_path, record)
    return record


def run(settings: Settings, job, chain, shot_list, lib: dict, *,
        report: Callable[[str], None] = print) -> list[dict]:
    ready = [shot for shot in shot_list.shots if (job.shot_dir(shot["idx"]) / "proxy.mp4").is_file()]
    records: dict[int, dict] = {}
    errors = []
    done = 0
    with ThreadPoolExecutor(max_workers=max(1, settings.image_workers)) as pool:
        futures = {pool.submit(prepare_shot, settings, job, chain, shot, lib, report): shot["idx"] for shot in ready}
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
