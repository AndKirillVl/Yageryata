"""Сессии сайтов X5 (Пятёрочка, Перекрёсток): cookie и заголовки, полученные в настоящем браузере.

Сайты X5 отвечают HTTP 403 на запросы без cookie, которые выдаёт браузер после проверки.
Поэтому приложение один раз открывает ваш браузер, вы проходите проверку, а мы сохраняем
cookie в файл data/sessions/<сайт>.json и используем их в запросах.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from .config import SESSION_DIR

# Заголовки браузера, которые не нужно повторять в запросах
_SKIP_HEADERS = {
    "host", "content-length", "connection", "accept-encoding", "cookie", "priority", "te",
    "origin", "referer", "content-type", "accept",
}
_SKIP_PREFIXES = ("sec-fetch-", ":")


def parse_cookie_header(text: str) -> dict[str, str]:
    """Разбирает строку Cookie из браузера («a=1; b=2») в словарь."""
    cookies: dict[str, str] = {}
    for part in text.replace("\n", " ").split(";"):
        name, sep, value = part.strip().partition("=")
        if sep and name.strip():
            cookies[name.strip()] = value.strip()
    return cookies


def clean_headers(headers: dict[str, str]) -> dict[str, str]:
    """Оставляет заголовки, которые стоит повторять (user-agent, x-app-version, auth и т. п.)."""
    result = {}
    for key, value in headers.items():
        low = key.lower()
        if low in _SKIP_HEADERS or low.startswith(_SKIP_PREFIXES):
            continue
        result[low] = value
    return result


def _path(slug: str, base: Path | None = None) -> Path:
    return (base or SESSION_DIR) / f"{slug}.json"


def save_session(
    slug: str, cookies: dict[str, str], headers: dict[str, str] | None = None, base: Path | None = None
) -> None:
    path = _path(slug, base)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {
        "saved_at": datetime.now().strftime("%Y-%m-%d %H:%M"),  # noqa: DTZ005
        "cookies": cookies,
        "headers": clean_headers(headers or {}),
    }
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def load_session(slug: str, base: Path | None = None) -> dict | None:
    """Возвращает {'saved_at', 'cookies', 'headers'} или None, если сессии нет/файл повреждён."""
    path = _path(slug, base)
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or not isinstance(data.get("cookies"), dict) or not data["cookies"]:
        return None
    data.setdefault("headers", {})
    return data


def session_saved_at(slug: str, base: Path | None = None) -> str | None:
    data = load_session(slug, base)
    return str(data.get("saved_at")) if data else None
