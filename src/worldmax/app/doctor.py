"""Shared local readiness checks for the launcher and the pipeline."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Iterator

from worldmax.backends.coding import session
from worldmax.web import BUILD_HINT, workspace_ready
from worldmax.core import ffmpeg
from worldmax.core.config import ROOT, CHROMIUM, CODER_AUTH_MODES, CODER_BACKENDS, VIDEO_BACKENDS, Settings


def tool_checks(settings: Settings, mode: str = "full") -> Iterator[tuple[str, list[str]]]:
    if mode == "image":
        return
    problems = []
    if not ffmpeg.available():
        problems.append(
            "ffmpeg/ffprobe are not usable (the renderer encodes every clip with them); "
            "set WORLDMAX_FFMPEG / WORLDMAX_FFPROBE"
        )
    elif ffmpeg.major_version() < 6:
        problems.append(
            f"ffmpeg is too old ({ffmpeg.version()}); WorldMax needs ffmpeg >= 6 — "
            f"point WORLDMAX_FFMPEG at a newer build"
        )
    yield "FFmpeg and ffprobe", problems
    problems = []
    try:
        from playwright.sync_api import Error as PlaywrightError, sync_playwright
    except ImportError:
        problems.append("playwright is not installed (python -m uv sync --locked)")
    else:
        try:
            with sync_playwright() as playwright:
                playwright.chromium.launch(executable_path=CHROMIUM).close()
        except PlaywrightError as exc:
            detail = next(iter(str(exc).splitlines()), type(exc).__name__)
            problems.append(
                f"Playwright Chromium could not start ({detail}). "
                "Install it with python -m playwright install chromium"
            )
    yield "Playwright Chromium", problems
    problem = session.readiness_problem(settings)
    yield f"{settings.coder_backend} CLI ({settings.coder_auth})", [problem] if problem else []
    if mode == "full" and settings.video_backend == "h3":
        try:
            settings.validate_video()
        except ValueError as exc:
            yield "H3 ref2va", [str(exc)]
    if mode == "full" and settings.video_backend == "local":
        from worldmax.backends.video.local_checks import local_problems

        yield "Local MiniMax-H3", local_problems(settings)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="./worldmax doctor", description=__doc__)
    parser.add_argument("--coder-backend", choices=CODER_BACKENDS)
    parser.add_argument("--coder-auth", choices=CODER_AUTH_MODES)
    parser.add_argument("--video-backend", choices=VIDEO_BACKENDS)
    args = parser.parse_args(argv)
    try:
        settings = Settings.load()
    except (ValueError, RuntimeError):
        print(
            "[FAIL] Invalid configuration. Check backend, authentication, reference mode and numeric fields."
        )
        return 1
    for name, value in vars(args).items():
        if value:
            setattr(settings, name, value)
    print(f"WorldMax local checks · Python {sys.version.split()[0]}")
    failed = False
    if workspace_ready(ROOT):
        print("[OK] Workspace files")
    else:
        print(f"[INFO] Optional Web UI unavailable. {BUILD_HINT}")
    for label, missing in settings.gateway_checks().items():
        if missing:
            failed = True
            print(f"[FAIL] {label} · set " + ", ".join("WORLDMAX_" + name.upper() for name in missing))
        else:
            print(f"[OK] {label} settings")
    for label, errors in tool_checks(settings):
        if errors:
            failed = True
            print(f"[FAIL] {label} · " + " ".join(errors))
        else:
            print(f"[OK] {label}")
    if settings.coder_auth == "subscription" and settings.coder_backend == "copilot":
        print("Copilot installation only. Run copilot login before generation.")
    print("Remote access, model compatibility and quota were not checked.")
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
