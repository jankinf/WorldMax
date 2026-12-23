"""Build one ordered archive plan for both the Web preview and its execution."""

from __future__ import annotations

import hashlib
import json

from worldmax.core.job import REFERENCE_FILES, STAGES, VIDEO_FILES, Job
from worldmax.core.jsonutil import read_json

# A screenplay can be rewritten without discarding an edited plot chain.
FROM_CHOICES = ("screenplay", *STAGES[1:])
SCOPED = ("shots", "references", "video")
LABELS = {
    "screenplay": "按现有情节链重写剧本，并重新分镜、重做全部镜头",
    "storyboard": "重新分镜并重做全部镜头（保留世界与已画资产）",
    "world": "重建世界、资产库和全部镜头",
    "assets": "重建资产库，并重做全部镜头",
    "shots": "重做全部 proxy，并重做参考帧、视频与成片",
    "references": "只重做全部参考帧与视频，保留 proxy",
    "video": "只重做全部视频片段，保留 proxy 与参考帧",
    "final": "只重新拼接成片",
}
KEEP = {
    "screenplay": "剧本",
    "storyboard": "分镜",
    "world": "世界",
    "assets": "资产库",
    "shots": "proxy",
    "references": "参考帧",
    "video": "视频",
}


def _indices(job: Job) -> set[int]:
    if job.shots_path.is_file():
        return {shot["idx"] for shot in read_json(job.shots_path)["shots"]}
    return {int(p.name[5:]) for p in job.shots_dir.glob("shot_*") if p.name[5:].isdigit()}


def _dependent_proxies(job: Job, indices: set[int], affected: set[int]) -> None:
    """A staged shot can use the preceding proxy even at a parallel video cut."""
    if not affected:
        return
    for idx in sorted(indices - affected):
        if idx - 1 in affected:
            manifest = job.shot_dir(idx) / "manifest.json"
            if manifest.is_file() and read_json(manifest).get("continuity"):
                affected.add(idx)


def _dependent_clips(job: Job, indices: set[int], affected: set[int]) -> None:
    """Follow actual anchor attachments, including chains across serial cuts."""
    if not affected:
        return
    schedule = job.meta.get("stages", {}).get("video", {}).get("schedule", {})
    linked = {
        row["after"] for row in schedule.get("boundaries", []) if row.get("mode") in ("serial", "anchor")
    }
    for idx in sorted(indices - affected):
        if idx - 1 not in affected:
            continue
        record = job.shot_dir(idx) / "video.json"
        data = read_json(record) if record.is_file() else {}
        if data.get("anchorAttached", bool(data.get("anchor")) or idx in linked):
            affected.add(idx)


def plan(
    job: Job,
    *,
    from_stage: str | None = None,
    shots: list[int] | None = None,
    media_shots: list[int] | None = None,
    video_shots: list[int] | None = None,
    all_stale: bool = False,
) -> dict:
    """Every request also covers pending edits, even when their scopes differ."""
    if from_stage is not None and from_stage not in FROM_CHOICES:
        raise ValueError(f"cannot rebuild from {from_stage!r}")
    indices = _indices(job)
    stale = job.stale
    if all_stale and not stale:
        raise ValueError("The project changed. Reopen the rebuild preview.")
    full = {key for key, value in stale.items() if key not in SCOPED or "shots" not in value}
    if from_stage:
        full.add(from_stage)
    if unknown := full.difference(FROM_CHOICES):
        raise ValueError(f"unknown stale stages: {sorted(unknown)}")
    # A valid world and asset library can survive reboarding. A changed world
    # requires new assets, but only an invalidated storyboard needs replanning.
    if "screenplay" in full:
        full.add("storyboard")
    if "world" in full:
        full.add("assets")
    if full.intersection({"storyboard", "assets"}):
        full.add("shots")

    requested = {
        "shots": set(shots or ()),
        "references": set(media_shots or ()),
        "video": set(video_shots or ()),
    }
    for values in requested.values():
        if not values <= indices:
            raise ValueError("Unknown shot in rebuild request")
    scopes = {}
    affected = set()
    for key in SCOPED:
        affected.update(requested.get(key, ()))
        affected.update(indices.intersection(stale.get(key, {}).get("shots", [])))
        if key in full:
            full.update(SCOPED[SCOPED.index(key) :])
            affected.update(indices)
        if key == "shots":
            _dependent_proxies(job, indices, affected)
        if key == "video":
            _dependent_clips(job, indices, affected)
        scopes[key] = sorted(affected)

    full.add("final")
    stages = []
    for key in FROM_CHOICES:
        if key in full or scopes.get(key):
            row: dict = {"stage": key}
            if key in SCOPED:
                row["shots"] = scopes[key]
            stages.append(row)
    first = stages[0]["stage"]
    keep = ["情节链", *(label for key, label in KEEP.items() if key not in full and not scopes.get(key))]
    action = {"type": "stage", "stage": first}
    label = LABELS[first]
    if first in SCOPED and first not in full:
        action = {"type": "shots" if first == "shots" else "media", "shots": scopes[first]}
        label = "重做受影响的镜头"
    elif first == "screenplay" and "assets" in full:
        label = "按现有情节链重写剧本、重新分镜、重绘资产并重做全部镜头"
    elif first == "storyboard" and "assets" in full:
        label = "重新分镜、重绘资产并重做全部镜头"
    if "world" in full and "storyboard" in full:
        label = (
            "按新情节链重写剧本、重建世界和全部镜头"
            if "screenplay" in full
            else "重建世界、资产库、分镜和全部镜头"
        )
    counts = {
        "shots_restaged": len(scopes["shots"]),
        "coder_sessions": len(scopes["shots"]),
        "image_calls": len(scopes["references"]),
        "video_clips": len(scopes["video"]),
    }
    # Atomically replaced input files change even for two edits in one second.
    version = hashlib.sha256(json.dumps(stages, sort_keys=True).encode())
    for path in (
        job.root / "job.json",
        job.plot_chain_path,
        job.screenplay_path,
        job.shots_path,
        job.world_manifest_path,
        job.assets_dir / "library.json",
        job.assets_dir / "overrides.json",
    ):
        if path.is_file():
            version.update(path.read_bytes())
    return {
        "ok": True,
        "label": label,
        "action": action,
        "stages": stages,
        "keep": keep,
        "counts": counts,
        "revision": version.hexdigest(),
    }


def execute(job: Job, request: dict) -> dict:
    selected = plan(
        job,
        from_stage=request.get("from"),
        shots=request.get("shots"),
        video_shots=request.get("videoShots") or request.get("video_shots"),
        media_shots=request.get("mediaShots") or request.get("media_shots"),
        all_stale=bool(request.get("all_stale")),
    )
    if "revision" in request and request["revision"] != selected["revision"]:
        raise ValueError("The project changed. Reopen the rebuild preview.")
    stages = {row["stage"]: set(row.get("shots", ())) for row in selected["stages"]}
    paths = []
    if "screenplay" in stages:
        paths.extend([job.screenplay_path, job.script_dir / "screenplay.txt"])
    for key in ("storyboard", "world", "assets"):
        if key in stages:
            paths.append(job.root / key)
    # Check *all* affected tasks before moving any files. Each folder is either
    # moved whole or contributes just the invalidated files, never both.
    folders = {idx: job.shot_dir(idx) for idx in stages.get("video", ())}
    job.check_pending_tasks(folders.values())
    for idx, folder in folders.items():
        if idx in stages.get("shots", ()):
            paths.append(folder)
        else:
            patterns = VIDEO_FILES
            if idx in stages.get("references", ()):
                patterns += REFERENCE_FILES
            paths.extend(path for pattern in patterns for path in folder.glob(pattern))
    paths.append(job.final_dir)
    archived = job.archive_paths(
        paths, label=next(iter(stages)), stages=tuple(stages), stale=tuple(job.stale)
    )
    selected["archived"] = str(archived) if archived else None
    return selected


__all__ = ["FROM_CHOICES", "execute", "plan"]
