"""Read structured events without loading settings or starting a job."""

import argparse
import json
from collections import Counter
from pathlib import Path

from worldmax.core.runlog import level


def events(path):
    with path.open(encoding="utf-8", errors="replace") as stream:
        for line in stream:
            try:
                row = json.loads(line)
            except ValueError:
                continue  # An interrupted writer can leave a partial line.
            if isinstance(row, dict) and isinstance(row.get("event"), str):
                yield row


def summary(path):
    counts = Counter()
    stages = {}
    result = {"run_id": path.stem, "status": "unfinished"}
    for row in events(path):
        name = row["event"]
        counts[name] += 1
        if name == "run.start":
            result["operation"] = row.get("operation")
        if name in ("run.done", "run.interrupted", "run.failed"):
            result.update(status=name.split(".")[1], elapsed_ms=row.get("elapsed_ms"))
        if name.startswith("stage.") and "elapsed_ms" in row and "stage" in row:
            stages[row["stage"]] = row["elapsed_ms"]
        if level(row) == "error" and "first_error" not in result:
            result["first_error"] = {
                k: row[k] for k in ("event", "error", "stage", "shot", "frames") if k in row
            }
    result.update(stage_ms=stages, counts=dict(counts))
    return result


def main(command, args):
    parser = argparse.ArgumentParser(prog=f"worldmax {command}", description=__doc__)
    parser.add_argument("job", type=Path, metavar="DIR")
    parser.add_argument("--all", action="store_true", help="include earlier executions")
    if command == "logs":
        parser.add_argument("--level", choices=("info", "warning", "error"))
    parsed = parser.parse_args(args)
    paths = sorted((parsed.job / "logs").glob("*.jsonl"))
    if not paths:
        parser.error("No structured logs in this job")
    if command == "inspect":
        result = [summary(path) for path in paths] if parsed.all else summary(paths[-1])
        print(json.dumps(result, indent=2))
        return 0
    for path in paths if parsed.all else paths[-1:]:
        for row in events(path):
            severity = level(row)
            if not parsed.level or severity == parsed.level:
                detail = " ".join(
                    f"{k}={row[k]}" for k in ("stage", "shot", "attempt", "elapsed_ms", "error") if k in row
                )
                prefix = f"{path.stem} " if parsed.all else ""
                print(f"{prefix}{row.get('time', '-')} {severity.upper():7} {row['event']} {detail}".rstrip())
    return 0


def history(root: Path, run="", stage="", shot=None, *, limit=2000):
    """Return a bounded tail of recent structured events for the workspace."""
    from collections import deque

    folder = root / "logs"
    files = (
        []
        if folder.is_symlink()
        else sorted(path for path in folder.glob("*.jsonl") if not path.is_symlink() and path.is_file())
    )
    matched = deque(maxlen=limit)
    truncated = len(files) > 20
    runs = []
    cap = 4 << 20
    for path in files[-20:]:
        try:
            with path.open("rb") as stream:
                offset = max(0, stream.seek(0, 2) - cap)
                stream.seek(offset)
                lines = stream.read(cap).splitlines()
        except OSError:
            continue
        if offset:
            lines = lines[1:]
            truncated = True
        info: dict | None = None
        for line in lines:
            try:
                row = json.loads(line)
            except (ValueError, RecursionError):
                continue
            if not isinstance(row, dict) or not isinstance(row.get("event"), str):
                continue
            entry: dict = {
                key: value[:400] if isinstance(value, str) else value
                for key, value in row.items()
                if isinstance(value, (str, int, float, bool)) and key != "frames"
            }
            entry["time"] = str(entry.get("time", ""))
            entry["run_id"] = path.stem
            frames = row.get("frames")
            if isinstance(frames, list):
                entry["frames"] = [
                    {
                        k: str(frame.get(k, ""))[:200] if k != "line" else frame.get(k)
                        for k in ("file", "line", "function")
                    }
                    for frame in frames[-6:]
                    if isinstance(frame, dict)
                ]
            if info is None:
                info = dict(
                    run_id=path.stem, operation=entry.get("operation", ""), count=0, started=entry["time"]
                )
                runs.append(info)
            info["count"] += 1
            info["ended"] = entry["time"]
            if (
                (run and path.stem != run)
                or (stage and entry.get("stage") != stage)
                or (shot is not None and entry.get("shot") != shot)
            ):
                continue
            truncated |= len(matched) == limit
            matched.append(entry)
    return dict(runs=runs[::-1], events=list(matched), truncated=truncated)
