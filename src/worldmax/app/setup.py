"""Initialize local settings and prepare the browser for rendering."""

import argparse
import os
import subprocess
import sys
from pathlib import Path

from worldmax.backends.coding import session
from worldmax.core import ffmpeg
from worldmax.core.config import CHROMIUM, ROOT, ConfigError, Settings


def initialize(root: Path) -> bool:
    template = (root / ".env.example").read_bytes()
    try:
        fd = os.open(root / ".env", os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        return False
    with os.fdopen(fd, "wb") as target:
        target.write(template)
    return True


def main(args):
    parser = argparse.ArgumentParser(prog="worldmax setup", description=__doc__)
    parser.add_argument("--skip-browser", action="store_true", help="skip Chromium installation")
    options = parser.parse_args(args)
    print("Created .env" if initialize(ROOT) else "Kept existing .env")
    if not options.skip_browser and not CHROMIUM:
        code = subprocess.call([sys.executable, "-m", "playwright", "install", "chromium"])
        if code:
            print("Browser installation failed. Retry setup or set WORLDMAX_CHROMIUM.", file=sys.stderr)
            return code
    if not ffmpeg.available() or ffmpeg.major_version() < 6:
        print("Install FFmpeg 6+ with ffprobe or set WORLDMAX_FFMPEG and WORLDMAX_FFPROBE.")
    try:
        backend = Settings.load().coder_backend
    except (ConfigError, ValueError):
        print("Check your .env values before running doctor.", file=sys.stderr)
        return 1
    if not session.available(backend):
        print(f"Install {backend} or set WORLDMAX_CODER_BACKEND to an available coding CLI.")
    print("Configure the gateway and coding agent in .env (docs/gateway.md), then run ./worldmax doctor.")
    return 0
