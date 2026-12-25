"""Translate workspace inputs into validated application operations."""

import base64
import errno
import tempfile
from pathlib import Path

from fastapi import HTTPException

from worldmax.app import editor, pipeline
from worldmax.core.config import Settings, VIDEO_BACKENDS
from worldmax.core.job import Job
from worldmax.core.workflow import DEFAULTS, STAGES


def create(root, body):
    mode = body.get("mode", "idea")
    idea = str(body.get("idea") or "").strip()
    intake = None
    if mode == "script":
        text = str(body.get("script") or "").strip()
        if not 0 < len(text) <= 60000:
            raise HTTPException(400, "Provide a script of up to 60000 characters.")
        idea = idea or text.splitlines()[0][:80]
        intake = dict(mode="text", text=text)
    elif mode == "json":
        bundle = body.get("bundle")
        editor.dispatch("intake_validate", {"bundle": bundle})
        chain = bundle.get("plotChain") or bundle["chain"]
        idea = idea or str(chain["script"].get("title") or "Import")[:80]
        intake = dict(mode="json", bundle=bundle)
    if mode not in ("script", "idea", "json") or not 0 < len(idea) <= 2000:
        raise HTTPException(400, "Provide an idea of up to 2000 characters.")
    given = body.get("params") or {}
    if not isinstance(given, dict):
        raise HTTPException(400, "Invalid job parameters")
    params = {k: v for k, v in given.items() if k in DEFAULTS and v not in (None, "")}
    for key in ("plots", "shots", "shots_limit", "shot_seconds"):
        if key in params:
            params[key] = int(str(params[key]))
    if "keywords" in params:
        words = params["keywords"]
        if not isinstance(words, list) or any(not isinstance(word, str) for word in words):
            raise HTTPException(400, "Expected a list of keywords")
        params["keywords"] = [word.strip() for word in words if word.strip()]
    if "video_backend" in params and params["video_backend"] not in VIDEO_BACKENDS:
        raise HTTPException(400, "Invalid video backend")
    settings, resolved = pipeline.resolve_run(Settings.load(), None, params)
    problems = pipeline.preflight(settings)
    if problems:
        raise HTTPException(422, "WorldMax cannot start\n" + "\n".join(problems))
    # A job becomes visible to the workspace only after intake has committed.
    root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=root, prefix=".intake-") as tmp:
        job = Job.create(idea, title=str(body.get("title") or "")[:80], params=resolved, outputs=Path(tmp))
        if intake:
            editor.dispatch("intake_set", intake, job.root)
        destination = root / job.root.name
        suffix = 1
        while True:
            try:
                job.root.rename(destination)
                break
            except OSError as exc:
                if exc.errno not in (errno.EEXIST, errno.ENOTEMPTY):
                    raise
                destination = root / f"{job.root.name}-{suffix}"
                suffix += 1
    return dict(id=destination.name, job=str(destination), mode=mode)


def asset(job, body):
    payload = {
        k: body.get(k) for k in ("selector", "description", "promptExtra", "prompt", "kind", "name", "slot")
    }
    payload["action"] = body.get("action", "describe")
    with tempfile.TemporaryDirectory() as directory:
        if payload["action"] == "replace":
            encoded = str(body.get("data") or "").split(",", 1)[-1]
            if not encoded:
                raise HTTPException(400, "Missing image data")
            upload = Path(directory) / "upload.png"
            upload.write_bytes(base64.b64decode(encoded, validate=True))
            payload["source"] = str(upload)
        return editor.dispatch("asset", payload, job.root)


def run_flags(body):
    flags = body.get("flags", [])
    stage = body.get("from")
    if stage and stage not in STAGES[1:]:
        raise HTTPException(400, "Invalid restart stage")
    if flags in ([], ["--all-shots"], ["--video-backend", "api"]):
        return flags + (["--from", stage] if stage else [])
    if isinstance(flags, list) and len(flags) == 2 and flags[0] == "--shots-limit":
        number = str(flags[1])
        if number.isdecimal() and int(number) > 0:
            return ["--shots-limit", number] + (["--from", stage] if stage else [])
    raise HTTPException(400, "Unsupported run flags")
