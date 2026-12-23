"""Local FastAPI service. All mutations use the shared job and settings APIs."""

import asyncio
import json
import os
import shutil
import sys
import tempfile
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from starlette.background import BackgroundTask
from starlette.exceptions import HTTPException as HTTPError

from worldmax.app import diagnostics, editor
from worldmax.core import ffmpeg
from worldmax.core.config import ROOT, ConfigError
from worldmax.core.job import JobBusyError
from worldmax.core.jsonutil import read_json
from worldmax.core.settings_io import public_settings, save_workspace
from worldmax.core.profiles import public_profiles, save_profiles

from . import actions, jobs
from .runs import Runs


async def payload(request: Request, limit=1 << 20):
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > limit:
            raise HTTPException(413, "body too large")
        data.extend(chunk)
    result = json.loads(data or b"{}")
    if not isinstance(result, dict):
        raise HTTPException(400, "Expected a JSON object")
    return result


def application(root=ROOT, outputs=None, static=True):
    runs = Runs()

    @asynccontextmanager
    async def lifespan(app):
        try:
            yield
        finally:
            await runs.shutdown()

    app = FastAPI(openapi_url=None, lifespan=lifespan)
    outputs = Path(outputs or os.getenv("WORLDMAX_OUTPUTS") or root / "outputs").resolve()
    catalog = read_json(root / "web/src/catalog.json")

    def lookup(name):
        return jobs.lookup(outputs, name)

    @app.middleware("http")
    async def local_only(request, call_next):
        origin = request.headers.get("origin")
        if origin and urlsplit(origin).netloc != request.headers.get("host"):
            return JSONResponse({"error": "Cross-origin request denied"}, 403)
        response = await call_next(request)
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(HTTPError)
    async def http_error(request, exc):
        return JSONResponse({"error": exc.detail}, exc.status_code)

    async def invalid(request, exc):
        if (
            isinstance(exc, (JobBusyError, editor.EditorError))
            and getattr(exc, "kind", "conflict") == "conflict"
        ):
            return JSONResponse({"error": str(exc)}, 409)
        if isinstance(exc, OSError):
            return JSONResponse({"error": "Could not read or write workspace files"}, 500)
        if isinstance(exc, (KeyError, TypeError, AttributeError)):
            return JSONResponse({"error": "Invalid input fields"}, 422)
        return JSONResponse({"error": str(exc)}, 422)

    for error in (
        KeyError,
        TypeError,
        AttributeError,
        ValueError,
        ConfigError,
        editor.EditorError,
        editor.AssetError,
        JobBusyError,
        OSError,
    ):
        app.add_exception_handler(error, invalid)

    @app.get("/api/health")
    def health():
        return dict(ok=True, python=sys.executable, repoRoot=str(root))

    @app.get("/api/config")
    def config():
        data = public_settings(root)
        workflow = data["workflow"]
        by_key = {item["key"]: item for item in catalog["stages"]}
        stages = [by_key[key] for key in workflow["stages"]]
        return dict(
            data,
            catalog=dict(catalog, stages=stages, workflow=workflow),
            python=sys.executable,
            repo_root=str(root),
            checkpoint=data["config"].get("model_root", ""),
        )

    @app.put("/api/config")
    async def update(request: Request):
        await asyncio.to_thread(save_workspace, root, await payload(request, 2 << 20))
        return config()

    @app.get("/api/profiles")
    def profiles():
        return {"ok": True, **public_profiles(root)}

    @app.put("/api/profiles")
    async def update_profiles(request: Request):
        await asyncio.to_thread(save_profiles, root, await payload(request, 2 << 20))
        return config()

    @app.get("/api/job/events")
    def job_events(id: str, run: str = "", stage: str = "", shot: int | None = None):
        return diagnostics.history(lookup(id).root, run, stage, shot)

    @app.get("/api/events")
    async def events():
        return StreamingResponse(runs.events(), media_type="text/event-stream")

    @app.get("/api/jobs")
    async def listing():
        return {"jobs": jobs.listing(outputs, runs)}

    @app.get("/api/job")
    async def detail(id: str):
        return jobs.detail(lookup(id), runs)

    @app.get("/api/diagnostics")
    def diagnostics_view(job: str):
        folder = lookup(job).root / "logs"
        if folder.is_symlink():
            return None
        latest = max((p for p in folder.glob("*.jsonl") if not p.is_symlink() and p.is_file()), default=None)
        return diagnostics.summary(latest) if latest else None

    @app.delete("/api/job")
    async def delete(id: str):
        job = lookup(id)
        with runs.reserve(job), job.exclusive():
            shutil.rmtree(job.root)
            runs.errors.pop(id, None)
        runs.send()
        return {"ok": True}

    @app.get("/api/artifact")
    def download(job: str, path: str):
        return FileResponse(
            jobs.artifact(lookup(job), path),
            headers={"Content-Security-Policy": "sandbox", "X-Content-Type-Options": "nosniff"},
        )

    @app.get("/api/subtitled")
    def subtitled(job: str):
        film = lookup(job)
        with film.exclusive():
            video = jobs.artifact(film, "final/final.mp4")
            subtitles = jobs.artifact(film, "final/final.srt")
            temp = tempfile.TemporaryDirectory()
            output = Path(temp.name) / "subtitled.mp4"
            try:
                ffmpeg.burn_subtitles(video, subtitles, output)
            except RuntimeError as exc:
                temp.cleanup()
                raise HTTPException(500, "Subtitle export failed. Check FFmpeg and libass.") from exc
        return FileResponse(output, filename=output.name, background=BackgroundTask(temp.cleanup))

    @app.post("/api/coder/login-check")
    async def login(request: Request):
        return await asyncio.to_thread(editor.dispatch, "coder_login_check", await payload(request, 1024))

    @app.get("/api/script-template")
    def template():
        return editor.dispatch("template", {})["bundle"]

    @app.post("/api/intake/validate")
    async def validate(request: Request):
        return editor.dispatch("intake_validate", await payload(request, 4 << 20))

    @app.post("/api/create", status_code=201)
    async def create(request: Request):
        result = await asyncio.to_thread(actions.create, outputs, await payload(request, 4 << 20))
        runs.send()
        return result

    @app.post("/api/stop")
    async def stop(request: Request):
        runs.stop(str((await payload(request)).get("job", "")))
        return {"ok": True}

    @app.post("/api/rebuild/plan")
    async def plan(request: Request):
        body = await payload(request)
        return await asyncio.to_thread(editor.dispatch, "plan_rebuild", body, lookup(body.get("job")).root)

    @app.post("/api/run")
    async def run(request: Request):
        body = await payload(request)
        job = lookup(body.get("job"))
        with runs.reserve(job):
            if job.stale:
                raise HTTPException(409, "Rebuild pending edits before running this job.")
            return await runs.start(job, *actions.run_flags(body))

    @app.post("/api/rebuild")
    async def rebuild(request: Request):
        body = await payload(request)
        job = lookup(body.get("job"))
        with runs.reserve(job):
            return await runs.start(job, rebuild=body)

    @app.post("/api/edit")
    async def edit(request: Request):
        body = await payload(request, 4 << 20)
        job = lookup(body.get("job"))
        kind = body.get("kind")
        if kind not in ("chain", "screenplay", "storyboard", "rename"):
            raise HTTPException(400, "Unknown edit kind")
        with runs.reserve(job):
            result = await asyncio.to_thread(
                editor.dispatch,
                "rename" if kind == "rename" else f"save_{kind}",
                body.get("payload") or {},
                job.root,
            )
        runs.send()
        return result

    @app.post("/api/asset")
    async def asset(request: Request):
        body = await payload(request, 40 << 20)
        job = lookup(body.get("job"))
        with runs.reserve(job):
            result = await asyncio.to_thread(actions.asset, job, body)
            if body.get("action") == "regenerate_request":
                result.update(await runs.start(job, "--regenerate-asset"))
        runs.send()
        return result

    @app.post("/api/world/revise")
    async def revise(request: Request):
        body = await payload(request)
        job = lookup(body.get("job"))
        with runs.reserve(job):
            result = await asyncio.to_thread(editor.dispatch, "request_world_revision", body, job.root)
            result.update(await runs.start(job, "--revise-world", result["request"]))
        return result

    if static:

        @app.get("/job/{job_id}")
        @app.get("/job/{job_id}/{tab}")
        def workspace_route():
            return FileResponse(root / "web/dist/index.html", headers={"Cache-Control": "no-cache"})

        app.mount("/", StaticFiles(directory=root / "web/dist", html=True))
    return app
