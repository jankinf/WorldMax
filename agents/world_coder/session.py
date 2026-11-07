"""Driving the coding agent: one ``copilot`` CLI session per world unit.

The CLI runs headless with full tool access in an isolated directory. Its model
credentials point at the same gateway as the rest of WorldMax, so a run needs no
GitHub account — ``COPILOT_PROVIDER_*`` is the BYOK path CodeVideoModel uses.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

from core.config import Settings

AGENT_NAME = "world-coder"
AGENT_FILE = "world-coder.agent.md"


class SessionError(RuntimeError):
    pass


def available() -> bool:
    return shutil.which("copilot") is not None


def environment(settings: Settings) -> dict:
    env = dict(os.environ)
    env.update({
        "COPILOT_PROVIDER_TYPE": "openai",
        "COPILOT_PROVIDER_BASE_URL": settings.base_url,
        "COPILOT_PROVIDER_API_KEY": settings.require_key("the coding agent"),
        "COPILOT_PROVIDER_WIRE_API": settings.coder_provider_wire_api,
        "COPILOT_PROVIDER_MODEL_ID": settings.coder_model,
        "COPILOT_PROVIDER_WIRE_MODEL": settings.coder_model,
    })
    # A relay plus a local proxy is the usual source of hung sessions.
    for name in ("http_proxy", "https_proxy", "all_proxy",
                 "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
        env.pop(name, None)
    return env


def install_agent(work: Path, settings: Settings) -> Path:
    """Copy the agent definition and its skills into the work directory.

    The CLI reads `.github/agents/*.agent.md` and `.github/skills/<name>/SKILL.md`;
    copying them per work directory keeps every session self-contained.
    """
    here = Path(__file__).resolve().parent
    target = work / ".github" / "agents" / AGENT_FILE
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text((here / AGENT_FILE).read_text(encoding="utf-8"), encoding="utf-8")
    skills = here / "skills"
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


def run(work: Path, prompt: str, settings: Settings, *, log_name: str = "coder.log") -> str:
    """One session. Returns the agent's transcript; raises on a non-zero exit."""
    if not available():
        raise SessionError(
            "the `copilot` CLI is not on PATH; WorldMax uses it as its coding agent. "
            "Install it (or put its bin directory on PATH) and re-run.")
    install_agent(work, settings)
    command = [
        "copilot", "-C", str(work),
        "--model", settings.coder_model,
        "--agent", AGENT_NAME,
        "--reasoning-effort", "xhigh",
        "--allow-all-tools", "--no-ask-user", "--autopilot",
        "--prompt", prompt,
    ]
    log = work / "logs" / log_name
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("w", encoding="utf-8") as stream:
        stream.write("$ " + " ".join(command[:-1]) + " <prompt>\n\n")
        stream.flush()
        try:
            proc = subprocess.run(command, cwd=work, env=environment(settings),
                                  stdout=stream, stderr=subprocess.STDOUT,
                                  timeout=settings.coding_timeout, text=True)
        except subprocess.TimeoutExpired as exc:
            raise SessionError(
                f"the coding session in {work} ran past {settings.coding_timeout}s; "
                f"see {log}") from exc
    transcript = log.read_text(encoding="utf-8", errors="replace")
    if proc.returncode != 0:
        tail = "\n".join(transcript.splitlines()[-25:])
        raise SessionError(f"the coding session in {work} exited {proc.returncode}:\n{tail}")
    return transcript


__all__ = ["AGENT_FILE", "AGENT_NAME", "SessionError", "available", "environment",
           "install_agent", "run"]
