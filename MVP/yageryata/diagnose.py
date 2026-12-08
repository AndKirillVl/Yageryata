"""Проверка доступа к сайтам: python main.py --check."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from .config import CITIES
from .http import ParserError
from .parsers.magnit import MagnitParser
from .parsers.metro import MetroParser

PARSERS = (("METRO", MetroParser), ("Магнит", MagnitParser))


def run_check(
    settings: dict[str, Any], city_name: str = "Пенза", out: Callable[[str], None] = print, query: str = "молоко"
) -> bool:
    """По каждой сети: находится ли магазин в городе и отвечает ли сайт на поиск. True — всё работает."""
    city = CITIES[city_name]
    all_ok = True
    out(f"Проверка сайтов магазинов, город: {city_name}, товар: «{query}»\n")
    for chain, parser_cls in PARSERS:
        out(f"== {chain}")
        parser = parser_cls(settings)
        try:
            store = parser.find_store(city)
            out(f"  магазин: {store.address or store.code}")
            products = parser.search(store, query, 5)
            out(f"  поиск: найдено {len(products)}" + (f", например: {products[0].name} — {products[0].price:.2f} ₽"
                                                       if products else ""))
            if not products:
                all_ok = False
        except ParserError as exc:
            all_ok = False
            out(f"  ОШИБКА — {exc}")
        except Exception as exc:  # noqa: BLE001
            all_ok = False
            out(f"  неожиданная ошибка — {exc.__class__.__name__}: {exc}")
    return all_ok
