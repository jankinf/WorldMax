"""Read-only views of a job on disk."""

from pathlib import Path

from fastapi import HTTPException

from worldmax.core.job import Job
from worldmax.core.jsonutil import read_json


def lookup(root: Path, name: str) -> Job:
    if (
        not isinstance(name, str)
        or not name
        or name in (".", "..")
        or Path(name).name != name
        or "\0" in name
    ):
        raise HTTPException(400, "invalid job id")
    folder = root / name
    if folder.is_symlink() or not (folder / "job.json").is_file() or (folder / "job.json").is_symlink():
        raise HTTPException(404, "job not found")
    return Job(folder)


def artifact(job, path):
    file = (job.root / path).resolve()
    if not file.is_relative_to(job.root) or not file.is_file():
        raise HTTPException(404, "artifact not found")
    return file


def optional(path):
    try:
        return read_json(path)
    except (OSError, ValueError):
        return None


def tail(folder):
    try:
        with (folder / "run.log").open("rb") as stream:
            offset = max(0, stream.seek(0, 2) - 256 * 1024)
            stream.seek(offset)
            lines = stream.read(256 * 1024).decode("utf-8", "replace").splitlines()
            return [line for line in lines[int(bool(offset)) :] if line][-600:]
    except OSError:
        return []


def listing(root, runs):
    if not root.is_dir():
        return []
    result = []
    for folder in sorted(root.iterdir(), reverse=True):
        if folder.name in ("archive", "gui") or folder.is_symlink() or not folder.is_dir():
            continue
        if (folder / "job.json").is_symlink():
            continue
        meta = optional(folder / "job.json")
        if not isinstance(meta, dict):
            continue
        item = {k: meta.get(k, "") for k in ("title", "idea", "created")}
        item["title"] = meta.get("displayTitle") or item["title"]
        for key, rel in (
            ("updated", "job.json"),
            ("final", "final/final.mp4"),
            ("first", "shots/shot_000/video.mp4"),
            ("reference", "shots/shot_000/reference.png"),
        ):
            try:
                item[key] = (folder / rel).stat().st_mtime_ns // 1000000
            except OSError:
                pass
        item.update({k: meta.get(k) or {} for k in ("params", "stages", "status", "stale")})
        result.append(dict(item, id=folder.name, intake=meta.get("intake"), **runs.state(Job(folder))))
    return result


def library_view(library):
    def relative(path):
        return "assets/" + path.rsplit("/assets/", 1)[1] if path and "/assets/" in path else path

    result = {}
    for kind in ("characters", "locations", "props"):
        result[kind] = []
        for name, entry in library.get(kind, {}).items():
            item = {"name": name, "description": entry.get("description", "")}
            for key in ("base", "front", "closeup"):
                if key in entry:
                    item[key] = relative(entry[key])
            if kind == "locations":
                item["variants"] = [
                    dict(key=k, path=relative(v["path"]), timeOfDay=v.get("timeOfDay"), state=v.get("state"))
                    for k, v in entry.get("variants", {}).items()
                ]
            if kind == "props":
                item["states"] = [
                    dict(id=k, path=relative(v["path"]), text=v.get("state"))
                    for k, v in entry.get("states", {}).items()
                ]
            result[kind].append(item)
    return result


def detail(job, runs):
    root = job.root
    board = optional(root / "storyboard/shots.json")
    shots = (board or {}).get("shots", [])
    for shot in shots:
        base = Path("shots") / f"shot_{shot['idx']:03d}"
        shot["files"] = {
            Path(name).stem: (base / name).as_posix()
            for name in ("proxy.mp4", "reference.png", "video.mp4")
            if (root / base / name).is_file()
        }
    timing = None
    if board:
        timing = dict(
            frames=board.get("shotFrames"),
            seconds=board.get("shotSeconds"),
            requested=board.get("requestedSeconds"),
            count=board.get("count"),
            beats=len(shots[0].get("beats", [])) if shots else 0,
        )
    library = optional(root / "assets/library.json")
    try:
        version = job.final_video_path.stat().st_mtime_ns // 1000000
    except OSError:
        version = None
    return dict(
        id=root.name,
        meta=job.meta,
        **runs.state(job),
        chain=optional(root / "script/plot_chain.json"),
        screenplay=optional(root / "script/screenplay.json"),
        world=optional(root / "world/world.json"),
        shots=shots,
        finalVersion=version,
        hasSubtitles=(job.final_dir / "final.vtt").is_file(),
        shotTiming=timing,
        assets=library_view(library) if library else None,
        assetOverrides=optional(root / "assets/overrides.json") or {},
        log=runs.logs(job) or tail(root),
    )
