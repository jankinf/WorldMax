"""Text model client: one OpenAI-compatible chat endpoint, with repair rounds.

``chat_json`` is how every stage talks to the model: it asks for a JSON object,
validates it with the caller's function, and on a validation error feeds the
failure back as one repair turn. Transport failures retry on their own; a
validation failure is never retried silently, because the fix needs the model to
see what was wrong.
"""

from __future__ import annotations

import logging
import time
from typing import Any, Callable

import httpx

from worldmax.core.runlog import event
from worldmax.core.config import ConfigError, Settings

MAX_ATTEMPTS = 3
RETRY_BACKOFF = (1.0, 4.0)
IDLE_TIMEOUT = 300.0


class LLMError(RuntimeError):
    pass


def _client(settings: Settings) -> httpx.Client:
    return httpx.Client(
        base_url=settings.base_url.rstrip("/"),
        headers={"Authorization": f"Bearer {settings.require_key()}"},
        timeout=httpx.Timeout(IDLE_TIMEOUT, connect=30.0),
        trust_env=False,
    )


def chat(
    settings: Settings,
    messages: list[dict],
    *,
    model: str | None = None,
    temperature: float | None = 0.7,
    max_tokens: int | None = None,
) -> str:
    """One completion. Retries 429/5xx/transport errors; raises :class:`LLMError` otherwise."""
    payload: dict[str, Any] = {
        "model": model or settings.text_model,
        "messages": messages,
        "stream": False,
    }
    if temperature is not None:
        payload["temperature"] = temperature
    if max_tokens is not None:
        payload["max_tokens"] = max_tokens

    last: Exception | None = None
    with _client(settings) as client:
        for attempt in range(1, MAX_ATTEMPTS + 1):
            event("text.request", attempt=attempt)
            try:
                response = client.post("/chat/completions", json=payload)
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                last = exc
            else:
                if response.status_code < 400:
                    return _content(response.json())
                if response.status_code not in (429,) and response.status_code < 500:
                    raise LLMError(_describe(response, settings))
                last = LLMError(_describe(response, settings))
            if attempt < MAX_ATTEMPTS:
                delay = RETRY_BACKOFF[min(attempt - 1, len(RETRY_BACKOFF) - 1)]
                event("text.retry", attempt=attempt, error=type(last).__name__, delay_s=delay)
                logging.warning("text call failed (%s); retrying in %.0fs", type(last).__name__, delay)
                time.sleep(delay)
    raise LLMError(f"text call failed after {MAX_ATTEMPTS} attempts: {last}")


def chat_json(
    settings: Settings,
    messages: list[dict],
    validate: Callable[[dict], Any],
    *,
    attempts: int = 2,
    repair: Callable[[Exception], str],
    on_attempt: Callable[[int, str], None] | None = None,
    model: str | None = None,
    temperature: float | None = 0.7,
) -> Any:
    """Call, parse, validate; on failure append the model's own reply plus a repair turn."""
    from worldmax.core.jsonutil import extract_json_object

    last_error: Exception | None = None
    for attempt in range(1, attempts + 1):
        if on_attempt:
            on_attempt(attempt, f"attempt {attempt}/{attempts}")
        content = chat(settings, messages, model=model, temperature=temperature)
        try:
            return validate(extract_json_object(content))
        except (ValueError, KeyError, TypeError) as exc:
            event("text.invalid", attempt=attempt, error=type(exc).__name__)
            last_error = exc
            if attempt == attempts:
                break
            messages = messages[:2] + [
                {"role": "assistant", "content": content},
                {"role": "user", "content": repair(exc)},
            ]
    raise LLMError(f"model produced no valid payload in {attempts} attempts: {last_error}")


def _content(payload: Any) -> str:
    if not isinstance(payload, dict):
        raise LLMError(f"unexpected reply type {type(payload).__name__}")
    choices = payload.get("choices")
    if not choices:
        raise LLMError(f"reply has no choices: {str(payload)[:400]}")
    message = choices[0].get("message") or {}
    content = message.get("content")
    if isinstance(content, list):  # some gateways return content parts
        content = "".join(part.get("text", "") for part in content if isinstance(part, dict))
    if not isinstance(content, str) or not content.strip():
        raise LLMError(f"reply has no content: {str(payload)[:400]}")
    return content


def _describe(response: httpx.Response, settings: Settings) -> str:
    body = response.text[:400] if response.text else ""
    message = f"HTTP {response.status_code} from {settings.base_url}/chat/completions: {body}"
    if response.status_code in (401, 403):
        message += " — check WORLDMAX_API_KEY"
    return message


__all__ = ["LLMError", "ConfigError", "chat", "chat_json"]
