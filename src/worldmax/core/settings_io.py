"""One local dotenv store for Web edits and one-time YAML migration."""
from __future__ import annotations

import json
import os
import sys
import tempfile
from dataclasses import fields
from pathlib import Path

from dotenv import dotenv_values
from dotenv.parser import parse_stream
from filelock import FileLock

from .config import CODER_AUTH_MODES, CODER_BACKENDS, ROOT, Settings
from .profiles import apply_profiles, public_profiles
from .workflow import web_contract

KEYS = {item.name: "WORLDMAX_" + item.name.upper() for item in fields(Settings)}
SECRETS = {"api_key", "video_api_key", "coder_api_key"}


def public_settings(root: Path) -> dict:
    stored = dotenv_values(root / ".env", interpolate=False)
    config = {field: stored[key] for field, key in KEYS.items()
              if field not in SECRETS and stored.get(key)}
    overridden = [field for field, key in KEYS.items() if os.getenv(key)]
    # The panel must show the active selection if the process overrides .env.
    for field, choices in (("coder_backend", CODER_BACKENDS), ("coder_auth", CODER_AUTH_MODES)):
        value = os.getenv(KEYS[field])
        if value in choices:
            config[field] = value
    profiles = public_profiles(root)
    # With no default video profile the new-project form must inherit the legacy backend.
    base = Settings(video_backend=config.get("video_backend", "api"))
    effective = apply_profiles(base, profiles, root=root)
    return {
        "config": config,
        "profiles": profiles,
        "workflow": web_contract(),
        "default_coder_backend": effective.coder_backend,
        "default_coder_auth": effective.coder_auth,
        "overridden": overridden,
        **{f"has_{name}": bool(os.getenv(KEYS[name]) or stored.get(KEYS[name])) for name in SECRETS},
        "video_backend": os.getenv(KEYS["video_backend"]) or effective.video_backend,
    }


def save_settings(root: Path, changes: dict, *, migrate: bool = False) -> None:
    """Replace only known settings. Keep unrelated lines, comments and hidden keys."""
    path = root / ".env"
    with FileLock(root / ".env.lock", timeout=5):
        if migrate and path.exists():
            raise ValueError(".env already exists. No settings were overwritten.")
        updates = {}
        for name, value in changes.items():
            if name not in KEYS:
                raise ValueError("Unknown WorldMax setting")
            if name in SECRETS and not value:
                continue
            if not isinstance(value, (str, int)) or any(c in str(value) for c in "\r\n\0"):
                raise ValueError(f"Invalid value for {name}")
            quoted = str(value).replace("\\", "\\\\").replace("'", "\\'")
            updates[KEYS[name]] = f"{KEYS[name]}='{quoted}'\n"

        lines = []
        if path.exists():
            with path.open(encoding="utf-8") as source:
                for binding in parse_stream(source):
                    if binding.error:
                        raise ValueError(f"Invalid .env syntax on line {binding.original.line}")
                    if binding.key not in updates:
                        lines.append(binding.original.string)
        if lines and not lines[-1].endswith("\n"):
            lines.append("\n")
        with tempfile.TemporaryDirectory(dir=root, prefix=".env.") as tmp:
            draft = Path(tmp) / ".env"
            draft.write_text("".join([*lines, *updates.values()]), encoding="utf-8")
            draft.chmod(0o600)
            try:
                Settings.load(tmp)
            except (ValueError, RuntimeError) as exc:
                raise ValueError("Invalid setting. Check backend, coding authentication, reference mode and numbers.") from exc
            draft.replace(path)


def migrate_yaml(root: Path) -> None:
    import yaml

    source = root / "configs" / "worldmax.local.yaml"
    try:
        values = yaml.safe_load(source.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ValueError("Cannot parse the legacy YAML configuration") from exc
    if not isinstance(values, dict):
        raise ValueError("Expected a YAML mapping")
    save_settings(root, values, migrate=True)


def main() -> None:
    try:
        if sys.argv[1:] == ["migrate"]:
            migrate_yaml(ROOT)
            print("Created .env. The original YAML file is unchanged.")
            return
        if sys.argv[1:] == ["save"]:
            save_settings(ROOT, json.load(sys.stdin))
        elif sys.argv[1:] != ["read"]:
            raise ValueError("Expected read, save or migrate")
        print(json.dumps(public_settings(ROOT)))
    except (OSError, ValueError, TypeError) as exc:
        print(json.dumps({"ok": False, "error": str(exc) if type(exc) is ValueError
                          else "Cannot read or write local settings"}))
        sys.exit(1)


if __name__ == "__main__":
    main()
