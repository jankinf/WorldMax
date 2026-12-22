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
