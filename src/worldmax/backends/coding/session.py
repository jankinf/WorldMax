"""Run the selected coding CLI for editing, code review and visual review."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

from worldmax.core.runlog import event, redact
from . import RESOURCES
from worldmax.core.config import CHROMIUM, CODER_BACKENDS, DEFAULT_CODER_BACKEND, FFMPEG, FFPROBE, Settings

from .cli import SessionError, invoke

AGENT_NAME = "world-coder"
AGENT_FILE = "world-coder.agent.md"
REVIEWER_NAME = "world-reviewer"
REVIEWER_FILE = "reviewer.agent.md"
CODE_REVIEWER_NAME = "code-reviewer"
CODE_REVIEWER_FILE = "code-reviewer.agent.md"


def available(backend: str = DEFAULT_CODER_BACKEND) -> bool:
    return backend in CODER_BACKENDS and shutil.which(backend) is not None


def readiness_problem(settings: Settings) -> str | None:
    """Check local login without reading credential files or making a model request."""
    backend = settings.coder_backend
    if not available(backend):
        return f"Missing coding CLI: {backend}. Check PATH and WORLDMAX_CODER_BACKEND."
    return login_problem(settings)


def login_problem(settings: Settings) -> str | None:
    backend = settings.coder_backend
    # Copilot CLI has no non-interactive login status command.
    if settings.coder_auth == "api" or backend == "copilot":
        return None
    if backend == "codex":
        command = ["codex", "login", "status"]
        hint = "Run 'codex login' and sign in with ChatGPT."
    else:
        command = ["claude", "--setting-sources", "", "auth", "status", "--json"]
        hint = "Run 'claude auth login' and sign in with your Claude account."
    try:
        # Status output can include account identifiers or parts of an API key.
        proc = subprocess.run(
            command,
            env=environment(settings),
            stdin=subprocess.DEVNULL,
            text=True,
            errors="replace",
            capture_output=True,
            timeout=15,
        )
        if proc.returncode == 0:
            if backend == "codex":
                if "logged in using chatgpt" in (proc.stdout + proc.stderr).lower():
                    return None
            else:
                status = json.loads(proc.stdout)
                if (
                    isinstance(status, dict)
                    and status.get("loggedIn") is True
                    and status.get("authMethod") == "claude.ai"
                    and status.get("apiProvider", "firstParty") == "firstParty"
                ):
                    return None
    except (OSError, subprocess.TimeoutExpired, ValueError):
        pass
    return f"Cannot confirm {backend} account login. {hint} No coding API fallback."


def _prepare(work: Path, settings: Settings) -> None:
    # A long job may outlive the login checked at pipeline startup.
    problem = readiness_problem(settings)
    if problem:
        raise SessionError(problem)
    install_agent(work, settings)


def environment(settings: Settings) -> dict:
    # Keep the toolchain and renderer usable without forwarding unrelated credentials.
    allowed = {
        "PATH",
        "HOME",
        "USER",
        "LOGNAME",
        "SHELL",
        "LANG",
        "LC_ALL",
        "LC_CTYPE",
        "TZ",
        "TERM",
        "TMPDIR",
        "TEMP",
        "TMP",
        "SYSTEMROOT",
        "USERPROFILE",
        "APPDATA",
        "LOCALAPPDATA",
        "PATHEXT",
        "VIRTUAL_ENV",
        "CONDA_PREFIX",
        "LD_LIBRARY_PATH",
        "DYLD_LIBRARY_PATH",
        "SSL_CERT_FILE",
        "SSL_CERT_DIR",
        "NODE_EXTRA_CA_CERTS",
        "XDG_CACHE_HOME",
        "XDG_CONFIG_HOME",
        "XDG_DATA_HOME",
        "PLAYWRIGHT_BROWSERS_PATH",
        "WORLDMAX_FFMPEG",
        "WORLDMAX_FFPROBE",
    }
    if settings.coder_auth == "subscription":
        # Preserve the selected CLI's profile and access to the OS credential store.
        allowed.update({"DBUS_SESSION_BUS_ADDRESS", "XDG_RUNTIME_DIR"})
        allowed.update(
            {
                "codex": {"CODEX_HOME"},
                "claude": {"CLAUDE_CONFIG_DIR"},
                "copilot": {"COPILOT_HOME", "COPILOT_GH_HOST", "GH_HOST"},
            }[settings.coder_backend]
        )
    env = {key: value for key, value in os.environ.items() if key.upper() in allowed}
    if CHROMIUM:
        env["WORLDMAX_CHROMIUM"] = CHROMIUM
    env.update(WORLDMAX_FFMPEG=FFMPEG, WORLDMAX_FFPROBE=FFPROBE)
    if settings.coder_backend != "copilot":
        return env
    if settings.coder_auth == "subscription":
        env["COPILOT_DISABLE_LOGIN_SHELL_ENV"] = "1"
        return env
    url, key = settings.coder_endpoint
    env.update(
        {
            "COPILOT_PROVIDER_TYPE": "openai",
            "COPILOT_PROVIDER_BASE_URL": url,
            "COPILOT_PROVIDER_API_KEY": key,
            "COPILOT_PROVIDER_WIRE_API": settings.coder_provider_wire_api,
            "COPILOT_PROVIDER_MODEL_ID": settings.coder_model,
            "COPILOT_PROVIDER_WIRE_MODEL": settings.coder_model,
        }
    )
    return env


def _copilot_failure(settings: Settings, code: int, detail: str) -> SessionError:
    if settings.coder_auth == "subscription":
        return SessionError(
            f"Copilot exited {code}. Check 'copilot login' and your Copilot access. No coding API fallback."
        )
    return SessionError(f"Copilot exited {code}: {redact(detail, settings)}")


def _copilot_model(settings: Settings, effort: str) -> list[str]:
    if settings.coder_auth == "subscription":
        # Override saved BYOK model selections and let Copilot choose the effort.
        return ["--model", "auto"]
    return ["--model", settings.coder_model, "--reasoning-effort", effort]


def install_agent(work: Path, settings: Settings) -> Path:
    """Copy the agent definition and its skills into the work directory.

    The CLI reads `.github/agents/*.agent.md` and `.github/skills/<name>/SKILL.md`;
    copying them per work directory keeps every session self-contained.
    """
    here = RESOURCES
    target = work / ".github" / "agents" / AGENT_FILE
    target.parent.mkdir(parents=True, exist_ok=True)
    for name in (AGENT_FILE, REVIEWER_FILE, CODE_REVIEWER_FILE):
        (work / ".github" / "agents" / name).write_text(
            (here / name).read_text(encoding="utf-8"), encoding="utf-8"
        )
    skills = here / "skills"
    if os.environ.get("WORLDMAX_SKILL", "on") != "off":
        for source in sorted(skills.glob("*/SKILL.md")):
            destination = work / ".github" / "skills" / source.parent.name / "SKILL.md"
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
    tools = here / "tools"
    for source in sorted(tools.glob("*.py")):
        destination = work / "tools" / source.name
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
    return target


def run(
    work: Path,
    prompt: str,
    settings: Settings,
    *,
    log_name: str = "coder.log",
    attachments: list[Path] | None = None,
) -> str:
    """One session. Returns the agent's transcript; raises on a non-zero exit."""
    event("coder.edit")
    _prepare(work, settings)
    if settings.coder_backend != "copilot":
        return invoke(
            work,
            settings,
            environment(settings),
            AGENT_FILE,
            prompt,
            attachments or [],
            log_name,
            editing=True,
        )
    command = [
        "copilot",
        "-C",
        str(work),
        *_copilot_model(settings, "xhigh"),
        "--agent",
        AGENT_NAME,
        "--allow-all-tools",
        "--no-ask-user",
        "--autopilot",
    ]
    for path in attachments or []:
        command += ["--attachment", str(path)]
    command += ["--prompt", prompt]
    log = work / "logs" / log_name
    log.parent.mkdir(parents=True, exist_ok=True)
    try:
        proc = subprocess.run(
            command,
            cwd=work,
            env=environment(settings),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=settings.coding_timeout,
            text=True,
            errors="replace",
        )
    except subprocess.TimeoutExpired as exc:
        raise SessionError(f"the coding session ran past {settings.coding_timeout}s") from exc
    transcript = redact(
        (proc.stdout or "").replace(prompt, "[prompt]") if prompt else (proc.stdout or ""), settings
    )
    log.write_text(f"copilot edit (exit {proc.returncode})\n{transcript}", encoding="utf-8")
    if proc.returncode != 0:
        tail = "\n".join(transcript.splitlines()[-25:])
        raise _copilot_failure(settings, proc.returncode, tail)
    return transcript


REVIEW_PROMPT = """Review the attached renders against the brief below.

The images are **blockout proxies**, rendered from scene code that a painting model
replaces pixel by pixel afterwards. Judge only the structure the proxy carries:
camera and framing, which subjects and props are in frame and where, their scale and
depth order, whether a move or an entrance can be read across frames, and whether the
place is recognisable by its layout.

Do not report appearance. Materials, textures, colours, lighting mood, the exact
silhouette of a small prop, and anything a photoreal repaint supplies are out of
scope: they are deliberately absent and reporting them makes the coder change work
that is thrown away. Do not call a frame wrong for being empty when the brief says it
is empty at that moment.

--- BRIEF ---
"""

# Compress large images to fit the coding CLI attachment limit.
ATTACHMENT_MAX_BYTES = 70_000
ATTACHMENT_MAX_WIDTH = 1280


def _attachment(source: Path, scratch: Path, index: int) -> Path:
    """A smaller copy of ``source`` that the CLI will actually deliver as pixels."""
    from PIL import Image

    if source.stat().st_size <= ATTACHMENT_MAX_BYTES:
        return source
    image = Image.open(source).convert("RGB")
    if image.width > ATTACHMENT_MAX_WIDTH:
        height = round(image.height * ATTACHMENT_MAX_WIDTH / image.width)
        image = image.resize((ATTACHMENT_MAX_WIDTH, height), Image.Resampling.LANCZOS)
    while True:
        target = scratch / f"attach_{index:02d}.png"  # JPEG is not delivered as pixels
        image.save(target, format="PNG", optimize=True)
        if target.stat().st_size <= ATTACHMENT_MAX_BYTES or image.width <= 640:
            return target
        image = image.resize((round(image.width * 0.8), round(image.height * 0.8)), Image.Resampling.LANCZOS)


def review(
    work: Path, images: list[Path], brief: str, settings: Settings, *, log_name: str = "review.log"
) -> str:
    """One read-only reviewer session with the renders attached; returns its verdict text.

    The coder session cannot see images — the CLI's ``read`` tool hands the model a
    text placeholder instead of pixels — but ``--attachment`` does deliver them. So
    the images are attached here, to a session of their own.
    """
    images = [Path(path) for path in images if Path(path).is_file()]
    if not images:
        return ""
    event("coder.review_frames")
    _prepare(work, settings)
    log = work / "logs" / log_name
    log.parent.mkdir(parents=True, exist_ok=True)
    scratch = log.parent / f".{log_name}.attachments"
    scratch.mkdir(parents=True, exist_ok=True)
    try:
        attachments = [_attachment(path, scratch, index) for index, path in enumerate(images)]
        if settings.coder_backend != "copilot":
            return invoke(
                work,
                settings,
                environment(settings),
                REVIEWER_FILE,
                REVIEW_PROMPT + brief,
                attachments,
                log_name,
                editing=False,
            )
        command = [
            "copilot",
            "-C",
            str(work),
            *_copilot_model(settings, "high"),
            "--agent",
            REVIEWER_NAME,
            "--no-ask-user",
            "--silent",
        ]
        for path in attachments:
            command += ["--attachment", str(path)]
        command += ["--prompt", REVIEW_PROMPT + brief]
        try:
            proc = subprocess.run(
                command,
                cwd=work,
                env=environment(settings),
                capture_output=True,
                text=True,
                timeout=settings.coding_timeout,
            )
        except subprocess.TimeoutExpired as exc:
            raise SessionError(f"the review session in {work} ran past {settings.coding_timeout}s") from exc
        text = (proc.stdout or "").strip()
        detail = f"copilot review {len(images)} image(s)\n{text}\n{proc.stderr or ''}"
        log.write_text(redact(detail, settings), encoding="utf-8")
        if proc.returncode != 0:
            raise _copilot_failure(settings, proc.returncode, (proc.stderr or text)[-400:])
        return text
    finally:
        for leftover in scratch.glob("*"):
            leftover.unlink(missing_ok=True)
        scratch.rmdir()


CODE_REVIEW_PROMPT = """Review the blockout source in this directory against the skill.

Read `.github/skills/blockout/SKILL.md` and `.github/skills/world-continuity/SKILL.md`,
then every `.js` file under `case/world/` and `world.json`. Report only violations you
can point at in the code, with the file and the line.

Do not report style, naming or performance. Do not report anything the skill allows
(boxes, cylinders, cones, flat colours, one key light and one fill light).

--- BRIEF ---
"""


def review_code(work: Path, brief: str, settings: Settings, *, log_name: str = "code_review.log") -> str:
    """One read-only session that checks the source against the skill.

    The numeric checks catch what can be spelled as a token (a limb mesh, a texture
    loader). They cannot catch "this prop was modelled in six parts" or "the state was
    implemented as new geometry". This session reads the code and the skill together.
    """
    event("coder.review_code")
    _prepare(work, settings)
    if settings.coder_backend != "copilot":
        return invoke(
            work,
            settings,
            environment(settings),
            CODE_REVIEWER_FILE,
            CODE_REVIEW_PROMPT + brief,
            [],
            log_name,
            editing=False,
        )
    command = [
        "copilot",
        "-C",
        str(work),
        *_copilot_model(settings, "high"),
        "--agent",
        CODE_REVIEWER_NAME,
        "--allow-all-tools",
        "--no-ask-user",
        "--silent",
    ]
    command += ["--prompt", CODE_REVIEW_PROMPT + brief]
    log = work / "logs" / log_name
    log.parent.mkdir(parents=True, exist_ok=True)
    try:
        proc = subprocess.run(
            command,
            cwd=work,
            env=environment(settings),
            capture_output=True,
            text=True,
            timeout=settings.coding_timeout,
        )
    except subprocess.TimeoutExpired as exc:
        raise SessionError(f"the code review session in {work} ran past {settings.coding_timeout}s") from exc
    text = (proc.stdout or "").strip()
    detail = f"copilot code review\n{text}\n{proc.stderr or ''}"
    log.write_text(redact(detail, settings), encoding="utf-8")
    if proc.returncode != 0:
        raise _copilot_failure(settings, proc.returncode, (proc.stderr or text)[-400:])
    return text


def verdict(text: str) -> str:
    """``"ok"``, ``"defects"`` or ``"unknown"`` — what the reviewer actually said."""
    lowered = (text or "").strip().lower()
    if "verdict: ok" in lowered:
        return "ok"
    if "verdict: defects" in lowered:
        return "defects"
    return "unknown"


def defects(verdict: str) -> str:
    """The defect list from a review, or ``""`` when the reviewer accepted the images."""
    text = (verdict or "").strip()
    if not text:
        return ""
    lowered = text.lower()
    if "verdict: defects" not in lowered:
        return ""
    _, _, notes = text.partition("notes:")
    return (notes or text).strip()


__all__ = [
    "AGENT_FILE",
    "AGENT_NAME",
    "CODE_REVIEWER_NAME",
    "REVIEWER_NAME",
    "SessionError",
    "available",
    "defects",
    "environment",
    "install_agent",
    "login_problem",
    "readiness_problem",
    "review",
    "review_code",
    "run",
    "verdict",
]
