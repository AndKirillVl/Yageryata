"""Поиск по всем сетям и сравнение цен."""

from __future__ import annotations

import logging
import re
from collections.abc import Mapping

from .config import CITIES
from .http import ParserError
from .models import Product, SearchResult, Store
from .parsers.base import StoreChainParser

log = logging.getLogger(__name__)

# Расширенные русские формы названий алкоголя (безалкогольные напитки не скрываются)
_ALCOHOL_RE = re.compile(
    r"\b(пив\w*|вин[оа]\b|винн\w*|водк\w*|конья\w*|виск\w*|ром\b|джин\b|текил\w*"
    r"|лик[её]р\w*|шампанск\w*|игрист\w*|сидр\w*|медовух\w*|настойк\w*|бренди\b"
    r"|вермут\w*|портвейн\w*|кальвадос\w*|грапп\w*|абсент\w*|саке\b|слабоалкогольн\w*"
    r"|алкогольн\w*|пунш\w*|глинтвейн\w*|чач\w*|браг\w*)",
    re.IGNORECASE,
)


def is_alcohol(name: str) -> bool:
    text = name.casefold().replace("ё", "е")
    non_alcoholic = ("безалкогол" in text or "винный уксус" in text or "винная пробка" in text)
    return not non_alcoholic and bool(_ALCOHOL_RE.search(text))


# Кэш выбранных магазинов: (сеть, город) -> Store. Нужен, чтобы не искать магазин при каждом поиске.
StoreCache = dict[tuple[str, str], Store]


def run_search(
    query: str,
    city_name: str,
    parsers: Mapping[str, StoreChainParser],
    limit: int,
    store_cache: StoreCache | None = None,
    demo: bool = False,
    adult: bool = True,
) -> SearchResult:
    """Ищет товар во всех сетях. Сбой одной сети не мешает показать результаты другой."""
    query = query.strip()
    if not query:
        raise ValueError("Введите название товара.")
    if city_name not in CITIES:
        raise ValueError(f"Неизвестный город: {city_name}")
    city = CITIES[city_name]
    cache = store_cache if store_cache is not None else {}

    products: list[Product] = []
    errors: dict[str, str] = {}
    stores: dict[str, Store] = {}
    for chain, parser in parsers.items():
        try:
            store = cache.get((chain, city_name))
            if store is None:
                store = parser.find_store(city)
                cache[(chain, city_name)] = store
            stores[chain] = store
            products.extend(parser.search(store, query, limit))
        except ParserError as exc:
            log.warning("%s: %s", chain, exc)
            errors[chain] = str(exc)
        except Exception as exc:  # noqa: BLE001 — непредвиденный формат ответа не должен ронять приложение
            log.exception("%s: непредвиденная ошибка при поиске «%s»", chain, query)
            errors[chain] = f"{chain}: неожиданная ошибка разбора ответа ({exc.__class__.__name__}: {exc})"
    hidden = 0
    if not adult:
        kept = [p for p in products if not is_alcohol(p.name)]
        hidden = len(products) - len(kept)
        products = kept
    return SearchResult(query, city_name, products, errors, stores, demo, hidden)


SORT_BEST = "Выгодные сначала"
SORT_AZ = "А–Я"
SORT_ZA = "Я–А"
SORT_PRICE_ASC = "Цена: дешёвые сначала"
SORT_PRICE_DESC = "Цена: дорогие сначала"
SORT_MODES = (SORT_BEST, SORT_AZ, SORT_ZA, SORT_PRICE_ASC, SORT_PRICE_DESC)


def _best_key(p: Product) -> tuple[float, float]:
    """Сначала по цене за кг/л (если известна), затем по цене."""
    return (p.unit_price if p.unit_price is not None else float("inf"), p.price)


def _name_key(p: Product) -> tuple[str, float]:
    return (p.name.casefold().replace("ё", "е"), p.price)


def sort_products(products: list[Product], mode: str = SORT_BEST) -> list[Product]:
    """Сортирует товары: по выгодности, по названию (А–Я / Я–А) или по цене."""
    if mode == SORT_AZ:
        return sorted(products, key=_name_key)
    if mode == SORT_ZA:
        return sorted(products, key=_name_key, reverse=True)
    if mode == SORT_PRICE_ASC:
        return sorted(products, key=lambda p: (p.price, _name_key(p)))
    if mode == SORT_PRICE_DESC:
        return sorted(products, key=lambda p: (-p.price, _name_key(p)))
    return sorted(products, key=_best_key)


def _best(items: list[Product]) -> Product | None:
    in_stock = [p for p in items if p.in_stock] or items
    if not in_stock:
        return None
    with_unit = [p for p in in_stock if p.unit_price is not None]
    if with_unit:
        return min(with_unit, key=lambda p: p.unit_price)  # type: ignore[arg-type,return-value]
    return min(in_stock, key=lambda p: p.price)


def best_per_chain(products: list[Product]) -> dict[str, Product]:
    """Самый выгодный товар каждой сети."""
    result: dict[str, Product] = {}
    for chain in dict.fromkeys(p.chain for p in products):
        best = _best([p for p in products if p.chain == chain])
        if best:
            result[chain] = best
    return result


def verdict(products: list[Product]) -> str:
    """Короткий вывод для пользователя: где выгоднее взять найденный товар (для любого числа сетей)."""
    best = best_per_chain(products)
    if not best:
        return "Ничего не найдено."
    items = list(best.values())
    if len(items) == 1:
        return f"Найдено только в сети «{items[0].chain}»: {_describe(items[0])}"
    labels = {p.unit_label for p in items}
    use_unit = all(p.unit_price is not None for p in items) and len(labels) == 1

    def metric(p: Product) -> float:
        return p.unit_price if use_unit else p.price  # type: ignore[return-value]

    items.sort(key=metric)
    first, rest = items[0], items[1:]
    if all(metric(p) - metric(first) < 0.005 for p in rest):
        return "Цены одинаковы: " + "; ".join(_describe(p) for p in items)
    others = " ".join(f"В «{p.chain}»: {_describe(p)}." for p in rest)
    return f"Выгоднее в «{first.chain}»: {_describe(first)}. {others}"


def _describe(p: Product) -> str:
    text = f"{p.name} — {p.price:.2f} ₽"
    if p.unit_price is not None:
        text += f" ({p.unit_price:.2f} ₽/{p.unit_label})"
    return text

