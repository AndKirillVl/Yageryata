"""Парсер METRO (online.metro-cc.ru).

Сайт отдаёт страницу поиска уже с карточками товаров, поэтому достаточно обычного запроса:
  GET https://online.metro-cc.ru/search?q=<товар>
Магазин выбирается cookie metroStoreId (в Пензенской области один торговый центр — № 52).
Отметка «мне есть 18 лет» на сайте хранится в cookie is18Confirmed.
Проверено с компьютера команды 30.10.2026: сайт отвечает программе, цены пензенского магазина
отличаются от московских, значит магазин действительно выбирается.
"""

from __future__ import annotations

import html
import re
from typing import Any

from ..http import HttpClient, ParserError
from ..models import City, Product, Store
from ..units import unit_price
from .base import StoreChainParser, nearest_in_city

CHAIN = "METRO"
SITE_URL = "https://online.metro-cc.ru"

# Торговые центры METRO в Пензенской области (номер магазина на сайте, адрес, координаты из данных сайта)
STORES = [
    Store(CHAIN, "52", "Пензенский р-н, с. Засечное, ул. Звёздная, 1", 53.143199, 45.034602),
]

_CARD_RE = re.compile(r'<div id="(?P<id>\d+)" data-sku="\d+" class="[^"]*product-card')
_SUM_RE = re.compile(
    r'product-price__sum-rubles[^>]*>(?P<rub>[^<]*)</span>(?:<!---->)?\s*'
    r'(?:<span[^>]*product-price__sum-penny[^>]*>(?P<pen>[^<]*)</span>)?'
)
_COUNT_RE = re.compile(r'page-search__heading-count[^>]*>\s*(\d[\d\s\xa0]*)')
_ADDRESS_RE = re.compile(r'header-common__address-button-text[^>]*>\s*([^<]+?)\s*</address>')


def _to_number(rub: str, pen: str | None) -> float | None:
    digits = re.sub(r"\D", "", html.unescape(rub or ""))
    if not digits:
        return None
    kop = re.sub(r"\D", "", pen or "")
    return round(float(digits) + (int(kop[:2].ljust(2, "0")) / 100 if kop else 0), 2)


def _price_after(seg: str, marker: str) -> float | None:
    """Цена из первого блока с классом marker (основная или старая цена карточки)."""
    i = seg.find(marker)
    if i < 0:
        return None
    m = _SUM_RE.search(seg, i)
    return _to_number(m.group("rub"), m.group("pen")) if m else None


def parse_search_page(page: str, store: Store) -> list[Product]:
    """Разбирает HTML страницы поиска METRO в список товаров."""
    starts = list(_CARD_RE.finditer(page or ""))
    products: list[Product] = []
    for idx, m in enumerate(starts):
        end = starts[idx + 1].start() if idx + 1 < len(starts) else len(page)
        seg = page[m.start():end]
        title = None
        href = ""
        tag_start = seg.find('data-qa="product-card-name"')
        if tag_start >= 0:
            a_start = seg.rfind("<a ", 0, tag_start)
            a_end = seg.find(">", tag_start)
            tag = seg[a_start:a_end] if a_start >= 0 else ""
            t = re.search(r'title="([^"]+)"', tag)
            h = re.search(r'href="([^"]+)"', tag)
            title = html.unescape(t.group(1)).strip() if t else None
            href = h.group(1) if h else ""
        price = _price_after(seg, "product-unit-prices__actual")
        if not title or price is None or price <= 0:
            continue
        old = _price_after(seg, "product-unit-prices__old")
        up = unit_price(price, title)
        products.append(
            Product(
                chain=CHAIN,
                product_id=m.group("id"),
                name=title,
                price=price,
                old_price=old if old and old > price else None,
                unit_price=up[0] if up else None,
                unit_label=up[1] if up else None,
                url=SITE_URL + href if href.startswith("/") else (href or f"{SITE_URL}/search?q="),
                store_address=store.address,
                in_stock='data-gtm-in-stock="0"' not in seg,
            )
        )
    return products


def page_store_address(page: str) -> str:
    """Адрес магазина, который сайт показывает в шапке (по нему видно, что магазин выбран)."""
    m = _ADDRESS_RE.search(page or "")
    return html.unescape(m.group(1)).strip() if m else ""


class MetroParser(StoreChainParser):
    chain = CHAIN

    def __init__(self, settings: dict[str, Any], adult: bool = False) -> None:
        headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/141.0.0.0 Safari/537.36"
            ),
            "Accept": "text/html,application/xhtml+xml",
            "Accept-Language": "ru-RU,ru;q=0.9",
        }
        self.http = HttpClient(
            CHAIN,
            headers,
            proxy=str(settings.get("proxy") or ""),
            timeout=float(settings["timeout_sec"]),
            min_interval=float(settings["min_interval_sec"]),
        )
        # Ответ на вопрос «Вам есть 18 лет?» передаётся сайту так же, как кнопка на самом сайте
        self.http.session.cookies.set("is18Confirmed", "true" if adult else "false", domain=".metro-cc.ru")

    def find_store(self, city: City) -> Store:
        return nearest_in_city(CHAIN, city, STORES)

    def search(self, store: Store, query: str, limit: int) -> list[Product]:
        self.http.session.cookies.set("metroStoreId", store.code, domain=".metro-cc.ru")
        page = self.http.request_text("GET", f"{SITE_URL}/search", params={"q": query})
        if "product-card" not in page and not _COUNT_RE.search(page):
            raise ParserError(f"{CHAIN}: сайт вернул страницу без списка товаров (возможно, изменилась вёрстка).")
        return parse_search_page(page, store)[:limit]
