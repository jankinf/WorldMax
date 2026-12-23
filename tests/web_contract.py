"""Exercise the workspace HTTP contract in an isolated job directory."""
import os
import subprocess
import tempfile
from pathlib import Path

import httpx


def check(client, root):
    assert client.get("/api/jobs").json() == {"jobs": []}
    assert client.post("/api/create", json={}).status_code == 400
    bundle = client.get("/api/script-template").json()
    assert client.post("/api/intake/validate", json={"bundle": bundle}).is_success
    created = client.post("/api/create", json={"mode": "json", "bundle": bundle})
    assert created.status_code == 201, created.status_code
    job = created.json()["id"]
    assert client.get("/api/jobs").json()["jobs"][0]["id"] == job
    params = {"id": job}
    assert client.get("/api/job", params=params).json()["chain"] == bundle["plotChain"]
    summary = client.get("/api/diagnostics", params={"job": job}).json()
    assert summary["operation"] == "intake_set" and summary["status"] == "done"
    assert client.post("/api/stop", json={"job": job}).status_code == 409
    assert client.post("/api/run", json={"job": job, "from": "script"}).status_code == 400
    assert client.get("/api/job", params={"id": ".."}).status_code == 400
    artifact = {"job": job, "path": "../outside.txt"}
    (root / "outside.txt").write_text("private")
    assert client.get("/api/artifact", params=artifact).status_code == 404
    assert client.delete("/api/job", params=params).is_success
    assert not (root / job).exists()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        env = dict(os.environ, WORLDMAX_OUTPUTS=tmp, WORLDMAX_WEB_HOST="127.0.0.1", WORLDMAX_WEB_PORT="0")
        tools = Path(tmp)
        for name in ("codex", "ffmpeg", "ffprobe"):
            tool = tools / name
            tool.write_text("#!/bin/sh\necho 'ffmpeg version 6'\n")
            tool.chmod(0o700)
        env["PATH"] = tmp + os.pathsep + env["PATH"]
        env.update(WORLDMAX_CODER_AUTH="api", WORLDMAX_CODER_BACKEND="codex", WORLDMAX_VIDEO_BACKEND="api",
                   WORLDMAX_FFMPEG="ffmpeg", WORLDMAX_FFPROBE="ffprobe")
        for prefix in ("", "VIDEO_", "CODER_"):
            env[f"WORLDMAX_{prefix}BASE_URL"] = "https://offline.invalid"
            env[f"WORLDMAX_{prefix}API_KEY"] = "offline"
        for model in ("TEXT", "IMAGE", "CODER", "VIDEO"):
            env[f"WORLDMAX_{model}_MODEL"] = "fixture"
        with subprocess.Popen(["./worldmax", "web"], env=env, stdout=subprocess.PIPE, text=True) as server:
            try:
                url = server.stdout.readline().split()[2]
                with httpx.Client(base_url=url, trust_env=False, timeout=20) as client:
                    check(client, Path(tmp))
            finally:
                server.terminate()
