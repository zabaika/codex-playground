"""Shared Telegram Bot API helpers."""

from __future__ import annotations

import json
import os
import re
import stat
import time
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from typing import Any, Callable
from urllib import error, request

from common.http import current_urlopen
from common.json_io import write_json_atomic
from .errors import TelegramApiError


# Telegram Bot API text messages are capped at 4096 characters.
TELEGRAM_TEXT_MESSAGE_MAX_CHARS = 4096
DEFAULT_API_TIMEOUT_SECONDS = 65
# Avoid splitting at the very beginning of a chunk; short prefixes read worse than a hard cut.
MIN_NEWLINE_SPLIT_INDEX = 100
_OBSERVER = ContextVar('bot_api_observer', default=None)


@contextmanager
def observe_calls(*, before, after, sleep):
    """Scope optional observations without changing sender or retry policy."""
    token = _OBSERVER.set((before, after, sleep))
    try:
        yield
    finally:
        _OBSERVER.reset(token)


def _refusal_metadata(response, *, http_status=None):
    if not isinstance(response, dict) or response.get("ok") is not False:
        return {}
    code = response.get("error_code")
    if type(code) is not int or not 400 <= code < 500 or (http_status is not None and code != http_status):
        return {}
    parameters = response.get("parameters")
    delay = parameters.get("retry_after") if isinstance(parameters, dict) else None
    return {"request_outcome": "refused", "error_code": code,
            "retry_after": delay if type(delay) is int and delay >= 0 else None}


def _api_call(
    token: str,
    method: str,
    payload: dict[str, Any] | None = None,
    *,
    timeout_seconds: int = DEFAULT_API_TIMEOUT_SECONDS,
    urlopen_func: Callable[..., Any] | None = None,
) -> Any:
    url = f"https://api.telegram.org/bot{token}/{method}"
    data = None
    headers: dict[str, str] = {}
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = request.Request(url, data=data, headers=headers, method="POST" if data else "GET")
    try:
        send = urlopen_func or current_urlopen() or request.urlopen
        with send(req, timeout=timeout_seconds) as resp:
            response = json.loads(resp.read().decode("utf-8"))
    except TimeoutError:
        raise TelegramApiError(f"Telegram API request timed out while calling {method}.") from None
    except error.HTTPError as exc:
        try:
            # Metadata is optional: truncated/non-JSON/proxy errors remain unknown.
            body = json.loads(exc.read(4096).decode("utf-8"))
        except (ValueError, OSError):
            body = None
        raise TelegramApiError(f"Telegram API HTTP {exc.code} while calling {method}.",
                               **_refusal_metadata(body, http_status=exc.code)) from None
    except error.URLError as exc:
        reason = getattr(exc, "reason", None)
        details = f": {reason}" if reason and "://" not in str(reason) and token not in str(reason) else ""
        raise TelegramApiError(f"Telegram API request failed while calling {method}{details}.") from None
    except (OSError, ValueError):
        raise TelegramApiError(f"Telegram API request failed while calling {method}.") from None
    if not isinstance(response, dict):
        raise TelegramApiError(f"Invalid Telegram response for {method}.")
    if not response.get("ok"):
        description = response.get("description") or "request failed"
        if not isinstance(description, str) or "://" in description or token in description:
            description = "request failed"
        raise TelegramApiError(f"Telegram API error while calling {method}: {description}", **_refusal_metadata(response))
    return response["result"]


def api_call(token, method, payload=None, *,
             timeout_seconds=DEFAULT_API_TIMEOUT_SECONDS, urlopen_func=None):
    observer = _OBSERVER.get()
    identity = observer[0](method, payload) if observer else None
    started = time.monotonic()
    try:
        result = _api_call(token, method, payload, timeout_seconds=timeout_seconds,
                           urlopen_func=urlopen_func)
    except BaseException as exc:
        if observer:
            observer[1](identity, None, exc,
                        max(0, round((time.monotonic() - started) * 1000)))
        raise
    if observer:
        observer[1](identity, result, None,
                    max(0, round((time.monotonic() - started) * 1000)))
    return result


def is_retryable_bot_api_error(exc: BaseException, *, method: str) -> bool:
    message = str(exc)
    if (
        f"Telegram API request failed while calling {method}" in message
        or f"Telegram API request timed out while calling {method}" in message
    ):
        return True
    http_match = re.search(rf"Telegram API HTTP (\d+) while calling {re.escape(method)}\.", message)
    return bool(http_match and 500 <= int(http_match.group(1)) <= 599)


def call_bot_api_with_retry(
    call_func: Callable[[], Any],
    *,
    method: str,
    attempts: int,
    backoff_seconds: int,
    sleep_func: Callable[[float], None] = time.sleep,
    on_failed_attempt: Callable[[int, BaseException], None] | None = None,
) -> Any:
    active_attempts = max(1, attempts)
    for attempt in range(1, active_attempts + 1):
        try:
            return call_func()
        except (Exception, SystemExit) as exc:
            if on_failed_attempt is not None:
                on_failed_attempt(attempt, exc)
            if attempt >= active_attempts or not is_retryable_bot_api_error(exc, method=method):
                raise
            if backoff_seconds > 0:
                observer = _OBSERVER.get()
                delay = backoff_seconds * attempt
                if observer:
                    observer[2](sleep_func, delay)
                else:
                    sleep_func(delay)
    raise RuntimeError("unreachable retry state")


def fetch_updates(
    token: str,
    offset: int | None,
    timeout: int,
    *,
    api_call_func: Callable[..., Any],
    callbacks: bool = False,
) -> list[dict[str, Any]]:
    payload: dict[str, Any] = {"timeout": timeout, "allowed_updates": ["message", "edited_message"]}
    if callbacks:
        payload["allowed_updates"].append("callback_query")
    if offset is not None:
        payload["offset"] = offset
    # The HTTP envelope must outlive Telegram long polling, otherwise a valid
    # long poll can be cut off locally before Telegram returns.
    result = api_call_func(token, "getUpdates", payload, timeout_seconds=timeout + 5)
    if not isinstance(result, list):
        raise TelegramApiError("Unexpected getUpdates payload")
    return result


def read_polling_state(path: Path) -> dict[str, Any] | None:
    """Only a missing entry means first use. Never follow links or wait on a FIFO."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return None
    with os.fdopen(fd, encoding="utf-8") as stream:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise ValueError("Invalid Telegram state file")
        try:
            data = json.load(stream)
        except ValueError:
            raise ValueError("Invalid Telegram state file") from None
    if not isinstance(data, dict):
        raise ValueError("Invalid Telegram state object")
    return data


def load_offset(offset_file: Path) -> int | None:
    data = read_polling_state(offset_file)
    if data is None:
        return None
    if type(data.get("offset")) is not int or data["offset"] < 0:
        raise ValueError("Invalid Telegram offset")
    return data["offset"]


def save_offset(offset_file: Path, offset: int) -> None:
    if type(offset) is not int or offset < 0:
        raise ValueError("Invalid Telegram offset")
    write_json_atomic(offset_file, {"offset": offset})


def append_jsonl_record(jsonl_file: Path, payload: dict[str, Any]) -> None:
    jsonl_file.parent.mkdir(parents=True, exist_ok=True)
    with jsonl_file.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(payload, ensure_ascii=False) + "\n")


def extract_text(update: dict[str, Any]) -> str:
    message = update.get("message") or update.get("edited_message") or {}
    return (
        message.get("text")
        or message.get("caption")
        or f"<non-text message keys={','.join(sorted(message.keys()))}>"
    )


def extract_chat_id(update: dict[str, Any]) -> int | None:
    message = update.get("message") or update.get("edited_message") or {}
    chat = message.get("chat") or {}
    return chat.get("id")


def extract_username(update: dict[str, Any]) -> str:
    message = update.get("message") or update.get("edited_message") or {}
    user = message.get("from") or {}
    return user.get("username") or user.get("first_name") or "unknown"


def extract_user_id(update: dict[str, Any]) -> int | None:
    message = update.get("message") or update.get("edited_message") or {}
    user = message.get("from") or {}
    return user.get("id")


def split_text_chunks(text: str, chunk_size: int) -> list[str]:
    remaining = text.strip() or "<empty response>"
    active_limit = min(TELEGRAM_TEXT_MESSAGE_MAX_CHARS, chunk_size)
    if len(remaining) <= active_limit:
        return [remaining]
    chunks: list[str] = []
    while remaining:
        chunk = remaining[:active_limit]
        split_at = chunk.rfind("\n")
        if split_at > MIN_NEWLINE_SPLIT_INDEX:
            chunk = chunk[:split_at]
        chunks.append(chunk)
        remaining = remaining[len(chunk):].lstrip()
    return chunks
