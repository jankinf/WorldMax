"""Exercise the Python workspace without Node, a login or live services."""

import asyncio
import sys

import httpx

from worldmax.core.job import Job
from worldmax.web import jobs, runs, server


def test_tail_bounds_and_multibyte_text(tmp_path):
    (tmp_path / "run.log").write_text("镜" * 100000 + "\n" + "test\n" * 700 + "latest\n")
    assert jobs.tail(tmp_path) == ["test"] * 599 + ["latest"]


def test_job_boundaries_and_video_ranges(tmp_path):
    job = Job.create("fixture", outputs=tmp_path)
    video = job.root / "example.mp4"
    video.write_bytes(b"0123456789")
    other = tmp_path / "private"
    other.write_text("private")
    (job.root / "outside").symlink_to(other)
    (tmp_path / "alias").symlink_to(job.root)

    async def check():
        app = server.application(outputs=tmp_path, static=False)
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            name = job.root.name
            for path in ("../private", "outside", str(other)):
                assert (
                    await client.get("/api/artifact", params={"job": name, "path": path})
                ).status_code == 404
            response = await client.get(
                "/api/artifact", params={"job": name, "path": video.name}, headers={"Range": "bytes=2-4"}
            )
            assert response.status_code == 206 and response.content == b"234"
            assert (await client.delete("/api/job?id=alias")).status_code == 404
            request = {"job": name, "flags": ["--job", "other"]}
            assert (await client.post("/api/run", json=request)).status_code == 400
            assert (
                await client.post("/api/stop", json=request, headers={"Origin": "http://other"})
            ).status_code == 403
            with job.exclusive():
                assert (await client.delete("/api/job", params={"id": name})).status_code == 409
                assert (await client.post("/api/stop", json=request)).status_code == 409
            assert job.root.exists()

    asyncio.run(check())


def test_watch_worker_and_stop_only_owned_process(tmp_path, monkeypatch):
    spawn = asyncio.create_subprocess_exec

    async def fake(*args, **kwargs):
        return await spawn(
            sys.executable,
            "-u",
            "-c",
            "import time; print('ready mock-video-key Bearer token'); time.sleep(10)",
            **kwargs,
        )

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake)
    monkeypatch.setattr(runs.Settings, "load", lambda: runs.Settings(video_api_key="mock-video-key"))

    async def check():
        registry = runs.Runs()
        job = Job.create("fixture", outputs=tmp_path)
        events = registry.events()
        assert "hello" in await anext(events)
        await registry.start(job)
        try:
            assert "jobs_changed" in await anext(events)
            log = await asyncio.wait_for(anext(events), 3)
            assert "ready" in log and "mock-video-key" not in log and "token" not in log
            assert "mock-video-key" not in str(registry.logs(job))
            assert registry.state(job)["running"]
        finally:
            registry.stop(job.root.name)
            await asyncio.wait_for(asyncio.gather(*registry.watchers), 3)
            await events.aclose()
        assert not registry.state(job)["running"]
        assert not registry.subscribers

    asyncio.run(check())


def test_workspace_settings_never_echo_keys(tmp_path, monkeypatch):
    from worldmax.core.config import ROOT

    catalog = tmp_path / "web/src/catalog.json"
    catalog.parent.mkdir(parents=True)
    catalog.write_bytes((ROOT / "web/src/catalog.json").read_bytes())
    secrets = {"api_key": "fixture-1", "video_api_key": "fixture-2", "coder_api_key": "fixture-3"}
    for key in secrets:
        monkeypatch.delenv("WORLDMAX_" + key.upper(), raising=False)

    async def check():
        app = server.application(root=tmp_path, static=False)
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            for response in (await client.put("/api/config", json=secrets), await client.get("/api/config")):
                assert response.is_success
                assert all(response.json()["has_" + key] for key in secrets)
                assert not any(value in response.text for value in secrets.values())

    asyncio.run(check())


def test_shutdown_reaps_workers_and_leaves_external_job_alone(tmp_path, monkeypatch):
    import os
    from fastapi import HTTPException
    import pytest

    spawn = asyncio.create_subprocess_exec

    async def stubborn(*args, **kwargs):
        program = "import signal,time; signal.signal(signal.SIGTERM, signal.SIG_IGN); print('ready'); time.sleep(30)"
        return await spawn(sys.executable, "-u", "-c", program, **kwargs)

    monkeypatch.setattr(asyncio, "create_subprocess_exec", stubborn)
    monkeypatch.setattr(runs, "STOP_GRACE", 0.1)
    monkeypatch.setattr(runs, "ACK_TIMEOUT", 0.15)
    monkeypatch.setattr(runs.Settings, "load", lambda: runs.Settings())

    async def check():
        registry = runs.Runs()
        job = Job.create("managed", outputs=tmp_path)
        external = Job.create("other", outputs=tmp_path)
        events = registry.events()
        await anext(events)
        with external.exclusive():
            await registry.start(job)
            await anext(events)
            assert "ready" in await asyncio.wait_for(anext(events), 4)
            child = registry.active[job.root.name]
            with pytest.raises(HTTPException) as conflict, registry.reserve(job):
                pytest.fail("active job accepted a duplicate start")
            assert conflict.value.status_code == 409
            with pytest.raises(HTTPException) as timeout:
                other = Job.create("timeout", outputs=tmp_path)
                await registry.start(other, rebuild={"revision": "test"})
            assert timeout.value.status_code == 504
            await asyncio.wait_for(registry.shutdown(), 4)
            assert child.returncode is not None
            assert not registry.active and not registry.watchers and not registry.stopping
            assert external.running_pid == os.getpid()
            await events.aclose()

    asyncio.run(check())


def test_import_publish_is_atomic(tmp_path, monkeypatch):
    from worldmax.web import actions
    import pytest

    monkeypatch.setattr(actions.pipeline, "preflight", lambda settings: [])
    monkeypatch.setattr(actions.Settings, "load", lambda: actions.Settings())
    bundle = actions.editor.template({})["bundle"]
    bundle["chain"] = bundle.pop("plotChain")
    body = dict(mode="json", bundle=bundle)
    dispatch = actions.editor.dispatch

    def fail_intake(action, *args):
        if action == "intake_set":
            assert jobs.listing(tmp_path, runs.Runs()) == []
            raise ValueError("failed intake")
        return dispatch(action, *args)

    monkeypatch.setattr(actions.editor, "dispatch", fail_intake)
    with pytest.raises(ValueError, match="failed intake"):
        actions.create(tmp_path, body)
    assert not list(tmp_path.iterdir())
    monkeypatch.setattr(actions.editor, "dispatch", dispatch)
    first, second = actions.create(tmp_path, body), actions.create(tmp_path, body)
    assert first["id"] != second["id"]
    for item in (first, second):
        assert Job.open(item["job"]).plot_chain_path.is_file()


def test_shutdown_reaps_descendant_after_leader_exits(tmp_path, monkeypatch):
    import os
    import signal
    from pathlib import Path
    import pytest

    if not sys.platform.startswith("linux"):
        pytest.skip("checks process state via Linux procfs")
    spawn = asyncio.create_subprocess_exec
    ready = tmp_path / "ready"
    descendant = (
        "import time,signal,os; from pathlib import Path; "
        "signal.signal(signal.SIGTERM,signal.SIG_IGN); "
        f"Path({str(ready)!r}).write_text(str(os.getpid())); time.sleep(10)"
    )
    leader = (
        "import subprocess,sys,time; "
        f"subprocess.Popen([sys.executable,'-c',{descendant!r}], "
        "stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL); time.sleep(10)"
    )

    async def fake(*args, **kwargs):
        return await spawn(sys.executable, "-c", leader, **kwargs)

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake)
    monkeypatch.setattr(runs, "STOP_GRACE", 0.15)
    monkeypatch.setattr(runs.Settings, "load", lambda: runs.Settings())

    async def check():
        registry = runs.Runs()
        job = Job.create("managed", outputs=tmp_path)
        await registry.start(job)
        group = registry.active[job.root.name].pid
        try:
            for _ in range(150):
                if ready.exists() and ready.stat().st_size:
                    break
                await asyncio.sleep(0.02)
            pid = int(ready.read_text())
            assert os.getpgid(pid) == group
            await asyncio.wait_for(registry.shutdown(), 3)
            for _ in range(50):
                try:
                    if Path(f"/proc/{pid}/stat").read_text().split()[2] == "Z":
                        return
                except FileNotFoundError:
                    return
                await asyncio.sleep(0.01)
            pytest.fail("worker descendant survived shutdown")
        finally:
            try:
                os.killpg(group, signal.SIGKILL)
            except ProcessLookupError:
                pass

    asyncio.run(check())


def test_workspace_save_validates_both_files_and_protects_secrets(tmp_path):
    from worldmax.core.config import ROOT

    catalog = tmp_path / "web/src/catalog.json"
    catalog.parent.mkdir(parents=True)
    catalog.write_bytes((ROOT / "web/src/catalog.json").read_bytes())

    async def check():
        app = server.application(root=tmp_path, static=False)
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            gateway = dict(name="test", base_url="https://test.invalid", api_key="private-fixture")
            body = dict(profiles={"gateways": [gateway]}, image_workers=2)
            saved = await client.put("/api/config", json=body)
            for response in (saved, await client.get("/api/profiles"), await client.get("/api/config")):
                assert response.is_success
                assert "private-fixture" not in response.text
            assert saved.json()["profiles"]["gateways"][0]["has_api_key"]
            before = {name: (tmp_path / name).read_bytes() for name in [".env", "profiles.json"]}
            gateway["name"] = "changed"
            body["image_workers"] = "1.5"
            invalid = await client.put("/api/config", json=body)
            assert invalid.status_code == 422
            for name, content in before.items():
                assert (tmp_path / name).read_bytes() == content

    asyncio.run(check())


def test_event_history_filters_first_shot_and_ignores_broken_entries(tmp_path):
    job = Job.create("events", outputs=tmp_path)
    logs = job.root / "logs"
    logs.mkdir(exist_ok=True)
    (logs / "a.jsonl").write_text('{"event":"old","shot":0}\n')
    (logs / "b.jsonl").write_text(
        'broken\n{"event":"ready","shot":0,"stage":"shots"}\n{"event":"next","shot":1}\n{"event":'
    )
    (logs / "c.jsonl").symlink_to(logs / "b.jsonl")

    async def check():
        app = server.application(outputs=tmp_path, static=False)
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            params = dict(id=job.root.name, run="b", shot=0, stage="shots")
            response = await client.get("/api/job/events", params=params)
            assert response.is_success
            data = response.json()
            assert [r["run_id"] for r in data["runs"]] == ["b", "a"]
            assert [e["event"] for e in data["events"]] == ["ready"]

    asyncio.run(check())
