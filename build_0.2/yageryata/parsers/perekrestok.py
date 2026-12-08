"""Парсер «Перекрёстка» (входит в X5 Клуб). Использует тот же API, что и сайт perekrestok.ru.

Эндпоинты (по открытым клиентам API; структура ответов может меняться):
  GET /shop                          — магазины рядом с точкой (сортировка по расстоянию)
  PUT /delivery/mode/pickup/{id}     — выбрать магазин для сессии (цены зависят от магазина)
  GET /catalog/search/all            — поиск товаров по тексту (textQuery)
Цены в ответе — в копейках. Сайт защищён антиботом: нужна сессия браузера (см. sessions.py).
"""

from __future__ import annotations

from typing import Any
from urllib.parse import quote

from ..http import HttpClient, ParserError
from ..models import City, Product, Store
from ..sessions import parse_cookie_header
from ..units import unit_price
from .base import StoreChainParser, nearest_in_city

CHAIN = "Перекрёсток"
SITE_URL = "https://www.perekrestok.ru"
API_URL = f"{SITE_URL}/api/customer/1.4.1.0"
# Значения balanceState, при которых товара нет в наличии (остальные — «много», «мало» и т. п.)
OUT_OF_STOCK = {"none", "out", "out_of_stock", "empty", "absent", "no"}


def parse_shops(payload: Any) -> list[Store]:
    """Разбирает ответ GET /shop. Координаты в ответе идут в порядке [долгота, широта]."""
    content = payload.get("content") if isinstance(payload, dict) else None
    items = content.get("items") if isinstance(content, dict) else None
    shops: list[Store] = []
    for raw in items if isinstance(items, list) else []:
        if not isinstance(raw, dict) or raw.get("id") is None or raw.get("isCatalogAvailable") is False:
            continue
        coords = (raw.get("location") or {}).get("coordinates") or []
        lon, lat = (coords + [None, None])[:2] if isinstance(coords, list) else (None, None)
        shops.append(
            Store(chain=CHAIN, code=str(raw["id"]), address=str(raw.get("address") or raw.get("title") or ""),
                  lat=lat, lon=lon)
        )
    return shops


def product_url(raw: dict[str, Any], name: str) -> str:
    master = raw.get("masterData") or {}
    plu, slug = master.get("plu"), master.get("slug")
    category = (raw.get("category") or raw.get("primaryCategory") or {}).get("id")
    if plu and slug and category:
        return f"{SITE_URL}/cat/{category}/p/{slug}-{plu}"
    return f"{SITE_URL}/cat/search?search={quote(name)}"


def parse_products(payload: Any, store: Store) -> list[Product]:
    """Разбирает ответ GET /catalog/search/all (товары лежат в content.products)."""
    content = payload.get("content") if isinstance(payload, dict) else None
    items = content.get("products") if isinstance(content, dict) else None
    result: list[Product] = []
    for raw in items if isinstance(items, list) else []:
        if not isinstance(raw, dict):
            continue
        name = str(raw.get("title") or "").strip()
        tag = raw.get("priceTag") or {}
        kopecks = tag.get("price")
        if not name or not isinstance(kopecks, (int, float)) or kopecks <= 0:
            continue
        price = round(kopecks / 100, 2)
        gross = tag.get("grossPrice")
        old_price = round(gross / 100, 2) if isinstance(gross, (int, float)) and gross > kopecks else None
        up = unit_price(price, name)
        pid = str((raw.get("masterData") or {}).get("plu") or raw.get("id") or "")
        result.append(
            Product(
                chain=CHAIN,
                product_id=pid,
                name=name,
                price=price,
                old_price=old_price,
                unit_price=up[0] if up else None,
                unit_label=up[1] if up else None,
                url=product_url(raw, name),
                store_address=store.address,
                in_stock=str(raw.get("balanceState") or "").lower() not in OUT_OF_STOCK,
            )
        )
    return result


class PerekrestokParser(StoreChainParser):
    chain = CHAIN

    def __init__(self, settings: dict[str, Any], session: dict | None = None) -> None:
        headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/127.0.0.0 Safari/537.36"
            ),
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": "ru-RU,ru;q=0.9",
            "Origin": SITE_URL,
            "Referer": f"{SITE_URL}/",
        }
        self.http = HttpClient(
            CHAIN,
            headers,
            proxy=str(settings.get("proxy") or ""),
            timeout=float(settings["timeout_sec"]),
            min_interval=float(settings["min_interval_sec"]),
        )
        self.http.apply_session({"cookies": parse_cookie_header(str(settings.get("perekrestok_cookie") or ""))})
        self.http.apply_session(session)
        self._selected_shop: str | None = None

    def find_store(self, city: City) -> Store:
        payload = self.http.request_json(
            "GET",
            f"{API_URL}/shop",
            params={
                "orderBy": "distance",
                "orderDirection": "asc",
                "page": 1,
                "perPage": 10,
                "lat": city.lat,
                "lng": city.lon,
            },
        )
        shops = parse_shops(payload)
        if not shops:
            raise ParserError(f"{CHAIN}: в городе {city.name} не найдено магазинов.")
        return nearest_in_city(CHAIN, city, shops)

    def _select_shop(self, store: Store) -> None:
        """Цены зависят от магазина, который выбран в сессии, поэтому выбираем его перед поиском."""
        if self._selected_shop != store.code:
            self.http.request_json("PUT", f"{API_URL}/delivery/mode/pickup/{store.code}")
            self._selected_shop = store.code

    def search(self, store: Store, query: str, limit: int) -> list[Product]:
        self._select_shop(store)
        payload = self.http.request_json(
            "GET",
            f"{API_URL}/catalog/search/all",
            params={"textQuery": query, "entityTypes[]": ["product"]},
        )
        return parse_products(payload, store)[:limit]
