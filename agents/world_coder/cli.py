"""Non-interactive coding CLIs. Keep role prompts and credentials out of logs."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from core.config import Settings


class SessionError(RuntimeError):
    pass


def _codex(settings: Settings, env: dict, home: Path, prompt: str, images: list[Path],
           editing: bool) -> tuple[list[str], str]:
    url, key = settings.coder_endpoint
    env.update(CODEX_HOME=str(home), WORLDMAX_CODEX_KEY=key)
    # A temporary profile keeps this run independent of the user's login, MCP
    # servers and provider defaults. The key itself never enters the TOML file.
    (home / "config.toml").write_text(
        'model_provider = "worldmax"\n'
        'approval_policy = "never"\n'
        '[model_providers.worldmax]\n'
        'name = "WorldMax"\n'
        f'base_url = {json.dumps(url)}\n'
        'wire_api = "responses"\n'
        'env_key = "WORLDMAX_CODEX_KEY"\n'
        '[shell_environment_policy]\n'
        'inherit = "all"\n'
        'exclude = ["WORLDMAX_CODEX_KEY"]\n', encoding="utf-8")
    command = ["codex", "exec", "--ephemeral", "--skip-git-repo-check", "--color", "never",
               "--model", settings.coder_model, "--sandbox", "workspace-write" if editing else "read-only",
               "--output-last-message", str(home / "answer.txt")]
    for path in images:
        command.extend(["--image", str(path.resolve())])
    return [*command, "-"], prompt


def invoke(work: Path, settings: Settings, env: dict, role: str, prompt: str, images: list[Path],
           log_name: str, *, editing: bool) -> str:
    """Use the same role instructions as Copilot, without its YAML metadata."""
    instructions = Path(__file__).with_name(role).read_text(encoding="utf-8").split("---", 2)[-1].strip()
    prompt = instructions + "\n\n" + prompt
    log = work / "logs" / log_name
    log.parent.mkdir(parents=True, exist_ok=True)
    backend = settings.coder_backend
    with TemporaryDirectory(prefix="worldmax-coder-") as tmp:
        home = Path(tmp)
        command, stdin = _codex(settings, env, home, prompt, images, editing)
        try:
            proc = subprocess.run(command, input=stdin, cwd=work, env=env, capture_output=True,
                                  text=True, errors="replace", timeout=settings.coding_timeout)
        except subprocess.TimeoutExpired as exc:
            raise SessionError(f"{backend} timed out after {settings.coding_timeout}s") from exc
        response = home / "answer.txt"
        text = response.read_text(encoding="utf-8").strip() if response.exists() else ""
        # Avoid persisting tool transcripts, embedded images, or an echoed key.
        detail = text if proc.returncode == 0 else proc.stderr[-1200:]
        for secret in (settings.api_key, settings.coder_api_key, settings.video_api_key):
            if secret:
                detail = detail.replace(secret, "[redacted]")
        log.write_text(f"{backend} {role} (exit {proc.returncode})\n{detail}\n", encoding="utf-8")
        if proc.returncode or (not text and not editing):
            raise SessionError(f"{backend} failed to return a result (exit {proc.returncode}). See {log}")
        return text
