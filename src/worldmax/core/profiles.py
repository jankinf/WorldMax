"""Named service profiles: model gateways, coding agents and video services.

``.env`` supplies runtime settings and service defaults. When
``profiles.json`` exists at the repository root, the selected gateway, agent
and video service fill the same flat :class:`Settings` fields the pipeline
reads. Jobs may pin a gateway, agent or video service by id so changing a
default never silently switches a running project's provider.

Secrets live only in ``profiles.json`` (mode 0600) and are never returned by
the public view. Saving with an empty secret keeps the stored one; ids not
present in the file are generated and returned to the caller.
"""

from __future__ import annotations

import json
import re
import sys
import tempfile
import uuid
from dataclasses import replace
from pathlib import Path

from filelock import FileLock

from .config import (
    BOUNDS,
    CHOICES,
    VIDEO_BACKENDS,
    CODER_AUTH_MODES,
    CODER_BACKENDS,
    DEFAULT_CODER_AUTH,
    DEFAULT_CODER_BACKEND,
    ConfigError,
    KEEP_STEPS,
    ROOT,
    SEED,
    Settings,
)

PROFILES_FILE = "profiles.json"
SECTIONS = (("gateways", "gw"), ("agents", "ag"), ("videos", "vd"))
VIDEO_REFERENCES = CHOICES["video_reference"]
H3_MEDIA = CHOICES["h3_media"]
MAX_PROFILES = 50
ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{1,64}$")

GATEWAY_DEFAULTS = {"name": "", "base_url": "", "api_key": "", "text_model": "", "image_model": ""}
AGENT_DEFAULTS = {
    "name": "",
    "backend": DEFAULT_CODER_BACKEND,
    "auth": DEFAULT_CODER_AUTH,
    "gateway_id": "",
    "model": "",
}
VIDEO_DEFAULTS = {
    "name": "",
    "backend": "api",
    "gateway_id": "",
    "model": "",
    "reference": "reference",
    "resolution": "",
    "h3_base_url": "http://127.0.0.1:30053",
    "h3_model": "",
    "h3_steps": 24,
    "h3_media": "inline",
    "model_root": "",
    "text_device": "cuda:1",
    "generation_device": "cuda:0",
    "keep_steps": KEEP_STEPS,
    "seed": SEED,
}
SECTION_DEFAULTS = {"gateways": GATEWAY_DEFAULTS, "agents": AGENT_DEFAULTS, "videos": VIDEO_DEFAULTS}
SECRET_FIELDS = {"gateways": ("api_key",), "agents": (), "videos": ("api_key",)}
NUMERIC_FIELDS = {"videos": ("h3_steps", "keep_steps", "seed")}


def _file(root: Path | None) -> Path:
    return Path(root or ROOT) / PROFILES_FILE


def _text(value, field: str, limit: int = 500) -> str:
    if value is None:
        return ""
    if not isinstance(value, (str, int, float)) or isinstance(value, bool):
        raise ValueError(f"{field} must be text")
    text = str(value).strip()
    if len(text) > limit:
        raise ValueError(f"{field} is too long")
    return text


def _number(value, field: str, default: int) -> int:
    if value is None or value == "":
        return default
    if isinstance(value, (bool, float)):
        raise ValueError(f"{field} must be an integer")
    try:
        number = int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{field} must be an integer") from exc
    if field in BOUNDS:
        minimum, maximum = BOUNDS[field]
        if number < minimum or (maximum is not None and number > maximum):
            raise ValueError(f"{field} is outside the supported range")
    return number


def _url(value: str, field: str, *, required: bool = False) -> str:
    if not value:
        if required:
            raise ValueError(f"{field} is required")
        return ""
    stripped = value.rstrip("/")
    scheme, _, host = stripped.partition("://")
    if not host or scheme not in ("http", "https"):
        raise ValueError(f"{field} must start with http:// or https://")
    return stripped


def _normalize_section(section: str, items, previous: list[dict]) -> list[dict]:
    if items is None:
        items = []
    if not isinstance(items, list):
        raise ValueError(f"{section} must be a list")
    if len(items) > MAX_PROFILES:
        raise ValueError(f"at most {MAX_PROFILES} {section} are supported")
    old = {item["id"]: item for item in previous}
    defaults: dict = SECTION_DEFAULTS[section]
    seen: set[str] = set()
    result = []
    for raw in items:
        if not isinstance(raw, dict):
            raise ValueError(f"each item in {section} must be an object")
        prefix = dict(SECTIONS)[section]
        identifier = _text(raw.get("id"), "id", 64) or f"{prefix}_{uuid.uuid4().hex[:8]}"
        if not ID_PATTERN.fullmatch(identifier) or identifier in seen:
            raise ValueError(f"invalid or duplicate id in {section}: {identifier!r}")
        seen.add(identifier)
        previous_item = old.get(identifier, {})
        item: dict = {"id": identifier}
        for field, default in defaults.items():
            value = raw.get(field, default)
            if field in SECRET_FIELDS[section]:
                # An empty or absent secret keeps the stored value on update.
                secret = _text(value, field)
                item[field] = secret or previous_item.get(field, "")
            elif field in NUMERIC_FIELDS.get(section, ()):
                item[field] = _number(value, field, default)
            else:
                item[field] = _text(value, field)
        if section == "gateways":
            item["base_url"] = _url(item["base_url"], "base_url", required=True)
        elif section == "agents":
            if item["backend"] not in CODER_BACKENDS:
                raise ValueError("backend must be one of " + ", ".join(CODER_BACKENDS))
            if item["auth"] not in CODER_AUTH_MODES:
                raise ValueError("auth must be one of " + ", ".join(CODER_AUTH_MODES))
        else:
            if item["backend"] not in VIDEO_BACKENDS:
                raise ValueError("video backend must be one of " + ", ".join(VIDEO_BACKENDS))
            if item["reference"] not in VIDEO_REFERENCES:
                raise ValueError("video reference must be one of " + ", ".join(map(str, VIDEO_REFERENCES)))
            if item["h3_media"] not in H3_MEDIA:
                raise ValueError("h3_media must be one of " + ", ".join(map(str, H3_MEDIA)))
            if item["backend"] == "h3":
                item["h3_base_url"] = _url(item["h3_base_url"], "h3_base_url", required=True)
            elif item["h3_base_url"]:
                item["h3_base_url"] = _url(item["h3_base_url"], "h3_base_url")
        if not item["name"]:
            raise ValueError(f"every {section[:-1]} needs a name")
        result.append(item)
    return result


def _normalize(data: dict, previous: dict) -> dict:
    if not isinstance(data, dict):
        raise ValueError("profiles must be a JSON object")
    doc: dict = {}
    for section, _ in SECTIONS:
        doc[section] = _normalize_section(section, data.get(section), previous.get(section, []))
    known = {section: {item["id"] for item in doc[section]} for section, _ in SECTIONS}
    for section in ("agents", "videos"):
        for item in doc[section]:
            gateway_id = item["gateway_id"]
            if gateway_id and gateway_id not in known["gateways"]:
                raise ValueError(
                    f"{section} entry {item['id']!r} references a missing gateway {gateway_id!r}"
                )
    raw_defaults = data.get("defaults")
    if raw_defaults is None:
        raw_defaults = {}
    if not isinstance(raw_defaults, dict):
        raise ValueError("defaults must be an object")
    defaults = {}
    for key, section in (("gateway_id", "gateways"), ("agent_id", "agents"), ("video_id", "videos")):
        value = _text(raw_defaults.get(key), key, 64)
        if value and value not in known[section]:
            raise ValueError(f"default {key} references a missing {section[:-1]}: {value!r}")
        defaults[key] = value
    doc["defaults"] = defaults
    doc["version"] = 1
    return doc


def _empty() -> dict:
    return {
        "version": 1,
        "gateways": [],
        "agents": [],
        "videos": [],
        "defaults": {"gateway_id": "", "agent_id": "", "video_id": ""},
    }


def load_profiles(root: Path | None = None) -> dict:
    """The normalized profile document, or an empty one when none was saved yet."""
    path = _file(root)
    if not path.is_file():
        return _empty()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ValueError(f"Cannot read {PROFILES_FILE}: {exc}")
    return _normalize(raw, _empty())


def save_profiles(root: Path | None, data: dict) -> dict:
    """Validate and replace the document atomically, keeping stored secrets."""
    root = Path(root or ROOT)
    path = _file(root)
    with FileLock(root / ".profiles.lock", timeout=5):
        previous = _empty()
        if path.is_file():
            try:
                previous = _normalize(json.loads(path.read_text(encoding="utf-8")), _empty())
            except (OSError, ValueError) as exc:
                raise ValueError(f"Cannot read {PROFILES_FILE}: {exc}")
        doc = _normalize(data, previous)
        with tempfile.TemporaryDirectory(dir=root, prefix=".profiles.") as tmp:
            draft = Path(tmp) / PROFILES_FILE
            draft.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            draft.chmod(0o600)
            draft.replace(path)
    return doc


def public_profiles(root: Path | None = None) -> dict:
    """The profile document without secrets; each entry flags whether a key is stored."""
    doc = load_profiles(root)
    public = {"version": doc["version"], "defaults": doc["defaults"]}
    for section, _ in SECTIONS:
        public[section] = []
        for item in doc[section]:
            row = {key: value for key, value in item.items() if key not in SECRET_FIELDS[section]}
            for secret in SECRET_FIELDS[section]:
                row[f"has_{secret}"] = bool(item.get(secret))
            public[section].append(row)
    return public


def apply_profiles(
    settings: Settings,
    profiles: dict | None = None,
    *,
    gateway_id: str | None = None,
    agent_id: str | None = None,
    video_id: str | None = None,
    root: Path | None = None,
) -> Settings:
    """Fill the flat Settings fields from the selected (or default) profiles.

    Explicit ids that no longer exist raise :class:`ConfigError`: a project
    pinned to a removed service must not silently run on another provider.
    """
    profiles = profiles if profiles is not None else load_profiles(root)
    result = replace(settings)
    defaults = profiles.get("defaults") or {}
    gateways = {item["id"]: item for item in profiles.get("gateways") or []}
    agents = {item["id"]: item for item in profiles.get("agents") or []}
    videos = {item["id"]: item for item in profiles.get("videos") or []}
    for label, value, table in (
        ("gateway", gateway_id, gateways),
        ("agent", agent_id, agents),
        ("video", video_id, videos),
    ):
        if value and value not in table:
            raise ConfigError(f"The selected {label} profile {value!r} does not exist.")

    gateway = gateways.get(gateway_id or defaults.get("gateway_id") or "")
    if gateway:
        result.base_url = gateway.get("base_url", "")
        result.api_key = gateway.get("api_key", "")
        result.text_model = gateway.get("text_model", "")
        result.image_model = gateway.get("image_model", "")

    # A named gateway owns its credentials even when accounts share an endpoint.
    result._profile_keys = tuple(
        sorted(
            {
                k
                for k in (
                    *settings._profile_keys,
                    settings.api_key,
                    settings.video_api_key,
                    settings.coder_api_key,
                    *(g.get("api_key") for g in gateways.values()),
                )
                if k
            },
            key=len,
            reverse=True,
        )
    )
    agent = agents.get(agent_id or defaults.get("agent_id") or "")
    if agent:
        result.coder_backend = agent.get("backend") or DEFAULT_CODER_BACKEND
        result.coder_auth = agent.get("auth") or DEFAULT_CODER_AUTH
        result.coder_model = ""
        result.coder_base_url = ""
        result.coder_api_key = ""
        if result.coder_auth == "api":
            result.coder_model = agent.get("model", "")
            own = gateways.get(agent.get("gateway_id") or "")
            if own:
                if not own.get("api_key") and own is not gateway:
                    raise ConfigError("Set the selected coding gateway API key")
                result.coder_base_url = own.get("base_url", "")
                result.coder_api_key = own.get("api_key", "")

    video = videos.get(video_id or defaults.get("video_id") or "")
    if video:
        backend = video.get("backend") or "api"
        result.video_backend = backend
        if backend == "api":
            result.video_model = video.get("model", "")
            result.video_reference = video.get("reference") or "reference"
            result.video_resolution = video.get("resolution", "")
            result.video_base_url = ""
            result.video_api_key = ""
            own = gateways.get(video.get("gateway_id") or "")
            if own:
                if not own.get("api_key") and own is not gateway:
                    raise ConfigError("Set the selected video gateway API key")
                result.video_base_url = own.get("base_url", "")
                result.video_api_key = own.get("api_key", "")
        elif backend == "h3":
            result.h3_base_url = _url(
                video.get("h3_base_url") or "http://127.0.0.1:30053", "h3_base_url", required=True
            )
            result.h3_model = video.get("h3_model", "")
            result.h3_steps = _number(video.get("h3_steps"), "h3_steps", 24)
            result.h3_media = video.get("h3_media") or "inline"
        elif backend == "local":
            model_root = video.get("model_root") or "models/MiniMax-H3-ref2va"
            path = Path(model_root).expanduser()
            result.model_root = path if path.is_absolute() else Path(root or ROOT) / path
            result.text_device = video.get("text_device") or "cuda:1"
            result.generation_device = video.get("generation_device") or "cuda:0"
            result.keep_steps = _number(video.get("keep_steps"), "keep_steps", KEEP_STEPS)
            result.seed = _number(video.get("seed"), "seed", SEED)
    return result


def main() -> None:
    try:
        if sys.argv[1:] == ["save"]:
            save_profiles(ROOT, json.load(sys.stdin))
        elif sys.argv[1:] != ["read"]:
            raise ValueError("Expected read or save")
        print(json.dumps({"ok": True, **public_profiles(ROOT)}, ensure_ascii=False))
    except (OSError, ValueError, TypeError) as exc:
        print(
            json.dumps(
                {
                    "ok": False,
                    "error": str(exc)
                    if isinstance(exc, ValueError)
                    else "Cannot read or write local profiles",
                },
                ensure_ascii=False,
            )
        )
        sys.exit(1)


if __name__ == "__main__":
    main()
