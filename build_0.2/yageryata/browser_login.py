"""Получение сессии сайта X5 через настоящий браузер пользователя (Edge или Chrome).

Приложение открывает окно браузера с сайтом магазина. Если сайт показывает проверку
(«я не робот», «Проблемы со связью»), её проходит пользователь сам. Как только страница
начинает отвечать, мы сохраняем cookie и заголовки запросов к API (см. sessions.py).
Модуль playwright подключается только здесь и нужен лишь для этой кнопки.
"""

from __future__ import annotations

import os
import time
from collections.abc import Callable
from dataclasses import dataclass

from .sessions import save_session


class BrowserLoginError(Exception):
    """Не удалось получить сессию; текст можно показать пользователю."""


@dataclass(frozen=True)
class Site:
    slug: str
    chain: str
    start_url: str
    api_marker: str  # часть адреса запросов к API, по которой узнаём, что сайт заработал
    cookie_domains: tuple[str, ...]


SITES: dict[str, Site] = {
    "pyaterochka": Site("pyaterochka", "Пятёрочка", "https://5ka.ru/catalog/", "5d.5ka.ru/api", ("5ka.ru",)),
    "perekrestok": Site(
        "perekrestok", "Перекрёсток", "https://www.perekrestok.ru/", "/api/customer/", ("perekrestok.ru",)
    ),
}


def _launch(pw, log: Callable[[str], None]):
    """Запускает видимый браузер: свой из YAGERYATA_BROWSER, иначе установленный Edge, затем Chrome."""
    custom = os.environ.get("YAGERYATA_BROWSER")
    attempts: list[dict] = [{"executable_path": custom}] if custom else [{"channel": "msedge"}, {"channel": "chrome"}]
    last: Exception | None = None
    for options in attempts:
        try:
            return pw.chromium.launch(headless=False, **options)
        except Exception as exc:  # noqa: BLE001 — разные браузеры падают по-разному
            last = exc
            log(f"Не удалось запустить браузер {options}: {exc.__class__.__name__}")
    raise BrowserLoginError(
        "Не найден Microsoft Edge или Google Chrome. Установите один из них или вставьте cookie вручную "
        f"(кнопка «Вставить cookie»). Подробности: {last}"
    )


def capture_session(
    slug: str,
    *,
    timeout_sec: int = 240,
    log: Callable[[str], None] = print,
    start_url: str | None = None,
) -> int:
    """Открывает сайт в браузере, ждёт, пока он заработает, и сохраняет сессию. Возвращает число cookie."""
    site = SITES[slug]
    try:
        from playwright.sync_api import Error as PlaywrightError
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise BrowserLoginError(
            "Не установлен модуль playwright. Выполните в папке проекта: pip install playwright"
        ) from exc

    seen_headers: dict[str, str] = {}
    ok_responses = 0

    with sync_playwright() as pw:
        browser = _launch(pw, log)
        try:
            context = browser.new_context()
            page = context.new_page()

            def on_request(request) -> None:
                if site.api_marker in request.url:
                    seen_headers.update(request.headers)

            def on_response(response) -> None:
                nonlocal ok_responses
                if site.api_marker in response.url and 200 <= response.status < 300:
                    ok_responses += 1

            page.on("request", on_request)
            page.on("response", on_response)
            log(f"{site.chain}: открываю сайт в браузере. Если появится проверка — пройдите её в этом окне.")
            try:
                page.goto(start_url or site.start_url, wait_until="domcontentloaded", timeout=60_000)
            except PlaywrightError as exc:
                log(f"Страница открылась с ошибкой ({exc.__class__.__name__}), жду проверку…")

            deadline = time.monotonic() + timeout_sec
            while ok_responses == 0 and time.monotonic() < deadline:
                try:
                    page.wait_for_timeout(500)
                except PlaywrightError as exc:
                    raise BrowserLoginError("Окно браузера было закрыто до получения доступа.") from exc
            if ok_responses == 0:
                raise BrowserLoginError(
                    f"{site.chain}: за {timeout_sec} с сайт так и не заработал (проверка не пройдена или "
                    "ваш адрес заблокирован — отключите VPN/прокси либо смените сеть)."
                )
            cookies = {
                c["name"]: c["value"]
                for c in context.cookies()
                if any(c["domain"].lstrip(".").endswith(d) for d in site.cookie_domains)
            }
        finally:
            browser.close()

    if not cookies:
        raise BrowserLoginError(f"{site.chain}: сайт не выдал cookie.")
    save_session(slug, cookies, seen_headers)
    log(f"{site.chain}: сессия сохранена (cookie: {len(cookies)}).")
    return len(cookies)
