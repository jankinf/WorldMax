"""Non-interactive coding CLIs. Keep role prompts and credentials out of logs."""

from __future__ import annotations

import base64
import json
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from . import RESOURCES
from worldmax.core.config import Settings
from worldmax.core.runlog import redact


class SessionError(RuntimeError):
    pass


def _codex(
    settings: Settings, env: dict, home: Path, prompt: str, images: list[Path], editing: bool
) -> tuple[list[str], str]:
    if editing:
        prompt += (
            "\n\nManaged rendering is enabled. The host pipeline runs Chromium and validates "
            "the render after you deliver source files and result.json. Do not start Chromium "
            "or run render.py from this sandbox. Check framing with tools/probe.py project "
            "and beats. Record browser checks as deferred to the pipeline. Fix issues reported "
            "in REPAIR.md when supplied."
        )
    command = [
        "codex",
        "exec",
        "--ephemeral",
        "--skip-git-repo-check",
        "--color",
        "never",
        "--sandbox",
        "workspace-write" if editing else "read-only",
        "--output-last-message",
        str(home / "answer.txt"),
    ]
    if settings.coder_auth == "subscription":
        # Use stored ChatGPT auth without adopting a custom API provider or MCP servers.
        command.append("--ignore-user-config")
    else:
        url, key = settings.coder_endpoint
        command.extend(["--model", settings.coder_model])
        env.update(CODEX_HOME=str(home), WORLDMAX_CODEX_KEY=key)
        # A temporary profile keeps this run independent of the user's login, MCP
        # servers and provider defaults. The key itself never enters the TOML file.
        (home / "config.toml").write_text(
            'model_provider = "worldmax"\n'
            'approval_policy = "never"\n'
            "[model_providers.worldmax]\n"
            'name = "WorldMax"\n'
            f"base_url = {json.dumps(url)}\n"
            'wire_api = "responses"\n'
            'env_key = "WORLDMAX_CODEX_KEY"\n'
            "[shell_environment_policy]\n"
            'inherit = "all"\n'
            'exclude = ["WORLDMAX_CODEX_KEY"]\n',
            encoding="utf-8",
        )
    for path in images:
        command.extend(["--image", str(path.resolve())])
    return [*command, "-"], prompt


def _claude(
    settings: Settings, env: dict, home: Path, prompt: str, images: list[Path], editing: bool
) -> tuple[list[str], str]:
    env["CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC"] = "1"
    command = [
        "claude",
        "--print",
        "--no-session-persistence",
        "--strict-mcp-config",
        "--setting-sources",
        "",
        "--permission-mode",
        "dontAsk",
    ]
    if settings.coder_auth == "api":
        url, key = settings.coder_endpoint
        # Claude Code appends /v1/messages. Bare mode disables native login.
        env.update(
            ANTHROPIC_BASE_URL=url.removesuffix("/v1"), ANTHROPIC_API_KEY=key, CLAUDE_CONFIG_DIR=str(home)
        )
        command.extend(["--bare", "--model", settings.coder_model])
    tools = ["Read", "Glob", "Grep"] if not images or editing else []
    allowed = tools.copy()
    if editing:
        tools.extend(["Edit", "Write", "Bash"])
        allowed.extend(["Edit", "Write", "Bash(python render.py *)", "Bash(python tools/probe.py *)"])
    command.extend(
        [
            "--tools",
            ",".join(tools),
            "--input-format",
            "stream-json",
            "--output-format",
            "stream-json",
            "--verbose",
        ]
    )
    if allowed:
        command.extend(["--allowedTools", *allowed])
    content = [{"type": "text", "text": prompt}]
    for path in images:
        content.append(
            {
                "type": "image",
                "source": {
                    "type": "base64",
                    "media_type": "image/png",
                    "data": base64.b64encode(path.read_bytes()).decode("ascii"),
                },
            }
        )
    message = {"type": "user", "message": {"role": "user", "content": content}}
    return command, json.dumps(message, ensure_ascii=False) + "\n"


def _claude_result(stdout: str) -> tuple[str, bool]:
    # Only a final result counts. Tool output can itself contain verdict examples.
    for line in reversed(stdout.splitlines()):
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if isinstance(event, dict) and event.get("type") == "result":
            return str(event.get("result") or "").strip(), bool(event.get("is_error"))
    return "", True


def invoke(
    work: Path,
    settings: Settings,
    env: dict,
    role: str,
    prompt: str,
    images: list[Path],
    log_name: str,
    *,
    editing: bool,
) -> str:
    """Use the same role instructions as Copilot, without its YAML metadata."""
    instructions = (RESOURCES / role).read_text(encoding="utf-8").split("---", 2)[-1].strip()
    prompt = instructions + "\n\n" + prompt
    log = work / "logs" / log_name
    log.parent.mkdir(parents=True, exist_ok=True)
    backend = settings.coder_backend
    with TemporaryDirectory(prefix="worldmax-coder-") as tmp:
        home = Path(tmp)
        adapter = {"codex": _codex, "claude": _claude}[backend]
        command, stdin = adapter(settings, env, home, prompt, images, editing)
        try:
            proc = subprocess.run(
                command,
                input=stdin,
                cwd=work,
                env=env,
                capture_output=True,
                text=True,
                errors="replace",
                timeout=settings.coding_timeout,
            )
        except subprocess.TimeoutExpired as exc:
            raise SessionError(f"{backend} timed out after {settings.coding_timeout}s") from exc
        failed = bool(proc.returncode)
        if backend == "codex":
            response = home / "answer.txt"
            text = response.read_text(encoding="utf-8").strip() if response.exists() else ""
        else:
            text, error = _claude_result(proc.stdout)
            failed = failed or error
        # Avoid persisting tool transcripts, embedded images, or an echoed key.
        detail = (proc.stderr or text)[-1200:] if failed else text
        detail = redact(detail.replace(prompt, "[prompt]"), settings)
        log.write_text(f"{backend} {role} (exit {proc.returncode})\n{detail}\n", encoding="utf-8")
        if failed or (not text and not editing):
            raise SessionError(f"{backend} failed to return a result (exit {proc.returncode}). See {log}")
        return text
