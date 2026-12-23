"""Image client for a gateway that accepts reference images.

The gateway follows the OpenAI images API: ``POST /images/generations`` with
``prompt``, ``size`` and an optional ``image`` list of data URIs. Every image in
WorldMax goes through :func:`generate` — portraits, location plates rendered from
the world, props, and each shot's photoreal first frame.
"""

from __future__ import annotations

import base64
import io
import logging
import time
from collections.abc import Sequence
from pathlib import Path

import httpx
from PIL import Image

from worldmax.core.runlog import event
from worldmax.core.config import Settings

MAX_ATTEMPTS = 3
RETRY_BACKOFF = (2.0, 6.0)
TIMEOUT = 300.0


class ImageError(RuntimeError):
    pass


def data_uri(path: str | Path) -> str:
    path = Path(path)
    suffix = path.suffix.lower().lstrip(".") or "png"
    mime = "jpeg" if suffix in ("jpg", "jpeg") else suffix
    return f"data:image/{mime};base64,{base64.b64encode(path.read_bytes()).decode('ascii')}"


def generate(
    settings: Settings,
    prompt: str,
    output: str | Path,
    *,
    references: Sequence[str | Path] | None = None,
    size: tuple[int, int] | str = "1024x1024",
) -> Path:
    """Draw one image to ``output`` as PNG. Refuses to overwrite: a paid call is never repeated."""
    if not prompt or not prompt.strip():
        raise ValueError("the image prompt must not be empty")
    output = Path(output)
    if output.exists():
        raise FileExistsError(f"refusing to repeat a paid image call over {output}")
    payload = {
        "model": settings.image_model,
        "prompt": prompt.strip(),
        "size": size if isinstance(size, str) else f"{size[0]}x{size[1]}",
        "n": 1,
    }
    if settings.image_options == "extended":
        payload.update(sequential_image_generation="disabled", response_format="url", watermark=False)
    if references:
        payload["image"] = [data_uri(path) for path in references]

    data = _request(settings, payload)
    if data.get("b64_json"):
        body = base64.b64decode(data["b64_json"])
    elif data.get("url"):
        with httpx.Client(timeout=TIMEOUT, follow_redirects=True) as client:
            response = client.get(data["url"])
            response.raise_for_status()
            body = response.content
    else:
        raise ImageError(f"the gateway returned neither a url nor base64: {str(data)[:300]}")

    output.parent.mkdir(parents=True, exist_ok=True)
    image = Image.open(io.BytesIO(body)).convert("RGB")
    temporary = output.with_suffix(".partial.png")
    image.save(temporary, format="PNG")
    temporary.replace(output)
    return output


def _request(settings: Settings, payload: dict) -> dict:
    last: Exception | None = None
    with httpx.Client(
        base_url=settings.base_url.rstrip("/"),
        headers={"Authorization": f"Bearer {settings.require_key('the image model')}"},
        timeout=httpx.Timeout(TIMEOUT, connect=30.0),
        trust_env=False,
    ) as client:
        for attempt in range(1, MAX_ATTEMPTS + 1):
            event("image.request", attempt=attempt)
            try:
                response = client.post("/images/generations", json=payload)
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                last = exc
            else:
                if response.status_code < 400:
                    body = response.json()
                    data = body.get("data", body) if isinstance(body, dict) else body
                    if isinstance(data, list) and data:
                        data = data[0]
                    if isinstance(data, dict) and (data.get("url") or data.get("b64_json")):
                        return data
                    raise ImageError("the gateway returned no image URL or base64 data")
                last = ImageError(f"HTTP {response.status_code}: {response.text[:300]}")
                if response.status_code != 429 and response.status_code < 500:
                    raise last
            if attempt < MAX_ATTEMPTS:
                delay = RETRY_BACKOFF[min(attempt - 1, len(RETRY_BACKOFF) - 1)]
                event("image.retry", attempt=attempt, error=type(last).__name__, delay_s=delay)
                logging.warning("image call failed (%s); retrying in %.0fs", type(last).__name__, delay)
                time.sleep(delay)
    raise ImageError(f"image call failed after {MAX_ATTEMPTS} attempts: {last}")


__all__ = ["ImageError", "data_uri", "generate"]
