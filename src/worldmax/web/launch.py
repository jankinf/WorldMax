"""Serve bundled files or start a Vite development proxy on the requested port."""

import argparse
import asyncio
import os
import shutil
import socket
import sys
import subprocess

import uvicorn
from filelock import FileLock

from worldmax.core.config import ROOT

from . import BUILD_HINT, workspace_ready
from .server import application


async def serve(server, sock, child):
    task = asyncio.create_task(server.serve(sockets=[sock]))
    while child and not task.done():
        if child.poll() is not None and not server.should_exit:
            server.should_exit = True
            await task
            raise SystemExit("Vite exited before the workspace stopped")
        await asyncio.sleep(0.2)
    await task


def prepare_ui(root, *, dev=False):
    """A release archive has no Git metadata and ships a complete bundle."""
    web = root / "web"
    index = web / "dist/index.html"

    def needs_build():
        if not workspace_ready(root):
            return True
        if not (root / ".git").exists():
            return False
        inputs = [
            web / name for name in ("index.html", "package.json", "package-lock.json", "vite.config.ts")
        ]
        for folder in ("src", "public"):
            inputs.extend((web / folder).rglob("*"))
        built = index.stat().st_mtime_ns
        return any(path.exists() and path.stat().st_mtime_ns > built for path in inputs)

    if not dev and not needs_build():
        return
    if not shutil.which("npm") or not shutil.which("node"):
        raise SystemExit(BUILD_HINT)
    with FileLock(web / ".build.lock", timeout=180):
        if not dev and not needs_build():
            return
        dependencies = web / "node_modules/.package-lock.json"
        if (
            not (web / "node_modules/vite").is_dir()
            or not dependencies.exists()
            or (web / "package-lock.json").stat().st_mtime_ns > dependencies.stat().st_mtime_ns
        ):
            subprocess.run(["npm", "ci", "--no-audit", "--no-fund"], cwd=web, stdout=sys.stderr, check=True)
        if not dev:
            subprocess.run(["npm", "run", "build"], cwd=web, stdout=sys.stderr, check=True)
            if not workspace_ready(root):
                raise SystemExit(BUILD_HINT)


def main(args):
    parser = argparse.ArgumentParser(prog="worldmax web")
    parser.add_argument("--dev", action="store_true", help="start the Vite development proxy")
    dev = parser.parse_args(args).dev
    host = os.getenv("WORLDMAX_WEB_HOST") or "127.0.0.1"
    port = int(os.getenv("WORLDMAX_WEB_PORT") or "4174")
    web = ROOT / "web"
    try:
        prepare_ui(ROOT, dev=dev)
    except (OSError, subprocess.CalledProcessError) as exc:
        parser.error(f"{exc}. {BUILD_HINT}")
    app = application(static=not dev)
    address = ("127.0.0.1", 0) if dev else (host, port)
    with socket.create_server(address) as sock:
        url = f"http://{address[0]}:{sock.getsockname()[1]}"
        child = None
        if dev:
            child = subprocess.Popen(
                ["node", "dev.mjs", url, host, str(port)], cwd=web, stdin=subprocess.PIPE
            )
        else:
            print(f"WorldMax web: {url}", flush=True)
        try:
            server = uvicorn.Server(uvicorn.Config(app, log_level="warning", timeout_graceful_shutdown=3))
            asyncio.run(serve(server, sock, child))
        finally:
            if child:
                child.terminate()
                child.wait()
    return 0
