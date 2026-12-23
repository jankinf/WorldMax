"""Serve bundled files or start a Vite development proxy on the requested port."""

import argparse
import asyncio
import hashlib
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


def input_digest(web, *, dependencies=False):
    inputs = [web / "package.json", web / "package-lock.json"]
    if not dependencies:
        inputs.extend(web / name for name in ("index.html", "vite.config.ts", "tsconfig.json"))
        for name in ("src", "public"):
            inputs.extend(sorted((web / name).rglob("*")))
    digest = hashlib.sha256()
    for path in inputs:
        if path.is_file():
            digest.update(path.relative_to(web).as_posix().encode() + b"\0")
            digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def prepare_ui(root, *, dev=False):
    """Only prebuilt releases and minimal runtime installs can omit UI sources."""
    web = root / "web"
    stamp = web / "dist/.worldmax-inputs"

    def needs_build():
        if not workspace_ready(root):
            return True
        if (web / "dist/.worldmax-release").is_file() or not (web / "package-lock.json").is_file():
            return False
        return not stamp.is_file() or stamp.read_bytes() != input_digest(web).encode()

    if not dev and not needs_build():
        return
    if not shutil.which("npm") or not shutil.which("node"):
        raise SystemExit(BUILD_HINT)
    with FileLock(web / ".build.lock", timeout=180):
        if not dev and not needs_build():
            return
        dependencies = web / "node_modules/.worldmax-inputs"
        expected = input_digest(web, dependencies=True).encode()
        if (
            not (web / "node_modules/vite").is_dir()
            or not dependencies.is_file()
            or dependencies.read_bytes() != expected
        ):
            subprocess.run(["npm", "ci", "--no-audit", "--no-fund"], cwd=web, stdout=sys.stderr, check=True)
        dependencies.write_bytes(expected)
        if not dev:
            source = input_digest(web)
            subprocess.run(["npm", "run", "build"], cwd=web, stdout=sys.stderr, check=True)
            if not workspace_ready(root):
                raise SystemExit(BUILD_HINT)
            stamp.write_text(source)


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
