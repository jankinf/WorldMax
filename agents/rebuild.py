"""Scoped rebuilds for web edits.

The pipeline's own ``--from STAGE`` is stage-order-wide: redoing the storyboard
also throws away the paid asset library, and redoing the script discards an
edited chain. Web edits therefore plan an explicit, artifact-scoped archive and
then let the normal pipeline fill in only what is missing.
"""

from __future__ import annotations

import json
from pathlib import Path

from core.job import Job

# Rebuildable selectors; "script" is deliberately absent (it would discard edits).
FROM_CHOICES = ("screenplay", "world", "storyboard", "assets", "shots", "references", "video", "final")
# Priority for choosing which stale edit to address first: a world rebuild can
# also regenerate the screenplay, so it comes before screenplay.
STALE_ORDER = ("world", "screenplay", "storyboard", "assets", "shots", "references", "video", "final")
DEPENDENCY_ORDER = ("world", "screenplay", "storyboard", "assets", "shots", "references", "video", "final")


def _covers(requested: str, stale: str) -> bool:
    """Does a rebuild from ``requested`` also rebuild the stale ``stale`` stage?"""
    if requested == stale:
        return True
    if requested == "world" and stale == "screenplay":
        return True  # a world rebuild can rewrite a stale screenplay from the chain
    if requested == "media" and stale == "references":
        return True
    if requested in ("shots", "media"):
        start = "shots" if requested == "shots" else "references"
        return DEPENDENCY_ORDER.index(stale) > DEPENDENCY_ORDER.index(start)
    if requested not in DEPENDENCY_ORDER:
        return False
    return DEPENDENCY_ORDER.index(stale) > DEPENDENCY_ORDER.index(requested)


def _shot_dirs(job: Job) -> list[Path]:
    return sorted(job.shots_dir.glob("shot_*")) if job.shots_dir.is_dir() else []


def _shot_count(job: Job) -> int:
    try:
        payload = json.loads(job.shots_path.read_text(encoding="utf-8"))
        return len(payload.get("shots") or [])
    except (OSError, ValueError):
        return len(_shot_dirs(job))


def _counts(job: Job, kind: str, count: int) -> dict:
    total = _shot_count(job)
    coder = image_calls = clips = 0
    if kind in ("screenplay", "world", "storyboard", "assets", "shots"):
        coder = image_calls = clips = total
    elif kind == "references":
        image_calls = clips = total
    elif kind == "video":
        clips = total
    elif kind in ("shots_target", "media"):
        clips = image_calls = count
        coder = count if kind == "shots_target" else 0
    minutes = round(coder * 3 + image_calls * 0.4 + clips * 4 + (2 if kind != "final" else 0))
    return {"shots_restaged": coder, "image_calls": image_calls, "video_clips": clips,
            "coder_sessions": coder, "estimate_minutes": minutes}


def _plan_from(job: Job, stage: str) -> dict:
    if stage not in FROM_CHOICES:
        raise ValueError(f"cannot rebuild from {stage!r}; choose from {FROM_CHOICES}")
    total = _shot_count(job)
    if stage == "screenplay":
        redraw_assets = bool(job.stale.get("assets"))
        label = ("按现有情节链重写剧本、重新分镜、重绘资产并重做全部镜头" if redraw_assets
                 else "按现有情节链重写剧本，并重新分镜、重做全部镜头")
        stages = [{"stage": "storyboard", "shots": list(range(total))}]
        if redraw_assets:
            stages.append({"stage": "assets"})
        stages += [{"stage": "shots", "shots": list(range(total))},
                   {"stage": "references", "shots": list(range(total))},
                   {"stage": "video", "shots": list(range(total))},
                   {"stage": "final"}]
        keep = ["情节链", "世界"] + ([] if redraw_assets else ["资产库"])
    elif stage == "world":
        label = "重建世界、资产库、分镜和全部镜头"
        stages = [{"stage": "world"}, {"stage": "storyboard", "shots": list(range(total))},
                  {"stage": "assets"}, {"stage": "shots", "shots": list(range(total))},
                  {"stage": "references", "shots": list(range(total))},
                  {"stage": "video", "shots": list(range(total))}, {"stage": "final"}]
        if job.stale.get("screenplay"):
            label = "按新情节链重写剧本、重建世界和全部镜头"
            stages.insert(0, {"stage": "screenplay"})
        keep = ["情节链"]
    elif stage == "storyboard":
        redraw_assets = bool(job.stale.get("assets"))
        label = ("重新分镜、重绘资产并重做全部镜头" if redraw_assets
                 else "重新分镜并重做全部镜头（保留世界与已画资产）")
        stages = [{"stage": "storyboard", "shots": list(range(total))}]
        if redraw_assets:
            stages.append({"stage": "assets"})
        stages += [{"stage": "shots", "shots": list(range(total))},
                   {"stage": "references", "shots": list(range(total))},
                   {"stage": "video", "shots": list(range(total))}, {"stage": "final"}]
        keep = ["剧本", "世界"] + ([] if redraw_assets else ["资产库"])
    elif stage == "assets":
        label = "重建资产库，并重做全部镜头"
        stages = [{"stage": "assets"}, {"stage": "shots", "shots": list(range(total))},
                  {"stage": "references", "shots": list(range(total))},
                  {"stage": "video", "shots": list(range(total))}, {"stage": "final"}]
        keep = ["剧本", "世界", "分镜"]
    elif stage == "shots":
        label = "重做全部 proxy，并重做参考帧、视频与成片"
        stages = [{"stage": "shots", "shots": list(range(total))},
                  {"stage": "references", "shots": list(range(total))},
                  {"stage": "video", "shots": list(range(total))}, {"stage": "final"}]
        keep = ["剧本", "世界", "分镜", "资产库"]
    elif stage == "references":
        label = "只重做全部参考帧与视频，保留 proxy"
        stages = [{"stage": "references", "shots": list(range(total))},
                  {"stage": "video", "shots": list(range(total))}, {"stage": "final"}]
        keep = ["剧本", "世界", "分镜", "资产库", "proxy"]
    elif stage == "video":
        label = "只重做全部视频片段，保留 proxy 与参考帧"
        stages = [{"stage": "video", "shots": list(range(total))}, {"stage": "final"}]
        keep = ["剧本", "世界", "分镜", "资产库", "proxy", "参考帧"]
    else:
        label = "只重新拼接成片"
        stages = [{"stage": "final"}]
        keep = ["剧本", "世界", "分镜", "资产库", "镜头", "参考帧", "视频"]
    kind = "screenplay" if stage == "screenplay" else (
        "shots" if stage == "shots" else (
            "media" if stage == "references" else (
                "video" if stage == "video" else stage)))
    return {"ok": True, "label": label, "action": {"type": "stage", "stage": stage},
            "stages": stages, "keep": keep,
            "counts": _counts(job, kind, total)}


def plan(job: Job, *, from_stage: str | None = None, shots: list[int] | None = None,
         media_shots: list[int] | None = None, all_stale: bool = False) -> dict:
    stale = job.stale
    # A targeted request must not leave another stale entry unaddressed.
    if shots:
        existing = stale.get("shots")
        if isinstance(existing, dict):
            if "shots" not in existing:
                return _plan_from(job, "shots")
            shots = sorted({int(value) for value in list(shots) + list(existing.get("shots") or [])})
    if media_shots:
        for key in ("references", "video"):
            existing = stale.get(key)
            if isinstance(existing, dict):
                if "shots" not in existing:
                    return _plan_from(job, key)
                media_shots = sorted({int(value) for value in list(media_shots) + list(existing.get("shots") or [])})
    requested = "shots" if shots else "media" if media_shots else from_stage
    if requested:
        uncovered = [key for key in STALE_ORDER if key in stale and not _covers(requested, key)]
        if uncovered:
            return _plan_from(job, uncovered[0])

    if shots:
        indices = sorted({int(value) for value in shots})
        return {"ok": True, "label": f"重做 {len(indices)} 个受影响镜头（proxy、参考帧、视频）",
                "action": {"type": "shots", "shots": indices},
                "stages": [{"stage": "shots", "shots": indices},
                           {"stage": "references", "shots": indices},
                           {"stage": "video", "shots": indices}, {"stage": "final"}],
                "keep": ["剧本", "世界", "分镜", "资产库", "其他镜头"],
                "counts": _counts(job, "shots_target", len(indices))}
    if media_shots:
        indices = sorted({int(value) for value in media_shots})
        return {"ok": True, "label": f"只重做 {len(indices)} 个受影响镜头的参考帧和视频（保留 proxy）",
                "action": {"type": "media", "shots": indices},
                "stages": [{"stage": "references", "shots": indices},
                           {"stage": "video", "shots": indices}, {"stage": "final"}],
                "keep": ["剧本", "世界", "分镜", "资产库", "proxy"],
                "counts": _counts(job, "media", len(indices))}
    if from_stage:
        return _plan_from(job, from_stage)
    if not stale and not all_stale:
        return {"ok": True, "label": "重新拼接成片", "action": {"type": "stage", "stage": "final"},
                "stages": [{"stage": "final"}],
                "keep": ["剧本", "世界", "分镜", "资产库", "镜头", "参考帧", "视频"],
                "counts": _counts(job, "final", 0)}
    for key in STALE_ORDER:
        entry = stale.get(key)
        if not entry:
            continue
        indices = entry.get("shots") if isinstance(entry, dict) else None
        if key in ("screenplay", "world", "storyboard", "assets"):
            return _plan_from(job, key)
        if key == "shots":
            if isinstance(indices, list):
                return plan(job, shots=indices) if indices else _plan_from(job, "final")
            return _plan_from(job, "shots")
        if key in ("references", "video"):
            if isinstance(indices, list):
                return plan(job, media_shots=indices) if indices else _plan_from(job, "final")
            return _plan_from(job, key)
        return _plan_from(job, "final")
    return _plan_from(job, "final")


def execute(job: Job, request: dict) -> dict:
    selected = plan(job, from_stage=request.get("from"), shots=request.get("shots"),
                    media_shots=request.get("mediaShots") or request.get("media_shots"),
                    all_stale=bool(request.get("all_stale")))
    action = selected["action"]
    archived = None
    if action["type"] == "shots":
        archived = job.archive_shots(action["shots"], media=False)
    elif action["type"] == "media":
        archived = job.archive_shots(action["shots"], media=True)
    else:
        stage = action["stage"]
        if stage == "screenplay":
            paths = [job.screenplay_path, job.script_dir / "screenplay.txt", job.storyboard_dir,
                     *(_shot_dirs(job)), job.final_dir]
            clear = ["screenplay", "storyboard", "shots", "references", "video", "final"]
            if job.stale.get("assets"):
                paths.append(job.assets_dir)
                clear.append("assets")
            archived = job.archive_paths(
                paths, label="screenplay",
                stages=tuple(stage for stage in clear if stage != "screenplay"),
                stale=tuple(clear))
        elif stage == "storyboard":
            paths = [job.storyboard_dir, *(_shot_dirs(job)), job.final_dir]
            clear = ["storyboard", "shots", "references", "video", "final"]
            if job.stale.get("assets"):
                paths.append(job.assets_dir)
                clear.append("assets")
            archived = job.archive_paths(paths, label="storyboard", stages=tuple(clear),
                                         stale=tuple(clear))
        else:
            if stage == "world" and job.stale.get("screenplay"):
                job.archive_paths([job.screenplay_path, job.script_dir / "screenplay.txt"],
                                  label="screenplay", stages=(), stale=("screenplay",))
            archived = job.archive(stage)
    requested = ("shots" if action["type"] == "shots" else
                 "media" if action["type"] == "media" else action["stage"])
    covered = [key for key in STALE_ORDER if _covers(requested, key)]
    if covered:
        job.clear_stale(*covered)
    selected["archived"] = str(archived) if archived else None
    return selected


__all__ = ["FROM_CHOICES", "execute", "plan"]
