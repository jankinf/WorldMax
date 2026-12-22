"""Serve bundled files or start a Vite development proxy on the requested port."""

import argparse
import asyncio
import os
import socket
import subprocess

import uvicorn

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


def main(args):
    parser = argparse.ArgumentParser(prog="worldmax web")
    parser.add_argument("--dev", action="store_true", help="start the Vite development proxy")
    dev = parser.parse_args(args).dev
    host = os.getenv("WORLDMAX_WEB_HOST") or "127.0.0.1"
    port = int(os.getenv("WORLDMAX_WEB_PORT") or "4174")
    web = ROOT / "web"
    if dev and not (web / "node_modules/vite").exists():
        subprocess.run(["npm", "ci", "--no-audit", "--no-fund"], cwd=web, check=True)
    if not dev and not workspace_ready(ROOT):
        parser.error(BUILD_HINT)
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
