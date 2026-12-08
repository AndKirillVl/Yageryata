"""Проверка доступа к сайтам: python main.py --check. Помогает понять причину ошибки 403."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import requests

from .config import CITIES
from .http import ParserError
from .parsers.magnit import MagnitParser
from .parsers.perekrestok import PerekrestokParser
from .parsers.pyaterochka import PyaterochkaParser
from .sessions import load_session, session_saved_at

_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/127.0.0.0 Safari/537.36"
SITES = (
    ("Пятёрочка", "https://5ka.ru/", "pyaterochka", PyaterochkaParser),
    ("Перекрёсток", "https://www.perekrestok.ru/", "perekrestok", PerekrestokParser),
    ("Магнит", "https://magnit.ru/", None, MagnitParser),
)


def _page_status(url: str, settings: dict[str, Any]) -> str:
    proxy = str(settings.get("proxy") or "")
    proxies = {"http": proxy, "https": proxy} if proxy else None
    try:
        resp = requests.get(url, headers={"User-Agent": _UA}, timeout=float(settings["timeout_sec"]), proxies=proxies)
    except requests.exceptions.RequestException as exc:
        return f"нет соединения ({exc.__class__.__name__})"
    note = ""
    if "проблемы со связью" in resp.text.lower():
        note = " — страница «Проблемы со связью»: заблокирован ваш адрес (VPN/прокси/сеть)"
    elif resp.status_code == 403:
        note = " — защита от ботов, нужна сессия браузера"
    return f"HTTP {resp.status_code}{note}"


def run_check(settings: dict[str, Any], city_name: str = "Пенза", out: Callable[[str], None] = print) -> bool:
    """Печатает отчёт по каждой сети. Возвращает True, если во всех сетях нашёлся магазин."""
    city = CITIES[city_name]
    all_ok = True
    out(f"Проверка доступа, город: {city_name}\n")
    for chain, url, slug, parser_cls in SITES:
        out(f"== {chain}")
        out(f"  главная страница: {_page_status(url, settings)}")
        if slug:
            saved = session_saved_at(slug)
            out(f"  сессия браузера: {'получена ' + saved if saved else 'нет (кнопка «Доступ к сетям»)'}")
            parser = parser_cls(settings, load_session(slug))
        else:
            parser = parser_cls(settings)
        try:
            store = parser.find_store(city)
            out(f"  поиск магазина: успешно — {store.address or store.code}")
        except ParserError as exc:
            all_ok = False
            out(f"  поиск магазина: ОШИБКА — {exc}")
        except Exception as exc:  # noqa: BLE001
            all_ok = False
            out(f"  поиск магазина: неожиданная ошибка — {exc.__class__.__name__}: {exc}")
    return all_ok
