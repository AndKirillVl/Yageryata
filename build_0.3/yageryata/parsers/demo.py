"""Демо-режим: вымышленные товары и цены для проверки интерфейса без интернета.

ВАЖНО: цены здесь придуманы и не отражают реальные цены магазинов.
"""

from __future__ import annotations

from ..models import City, Product, Store
from ..units import unit_price
from .base import StoreChainParser

# (название с размером, цена в METRO, цена в «Магните») — все цены выдуманы.
# Товары вымышленные, поэтому ссылка ведёт на главную страницу сайта магазина, а не на товар.
_CATALOG: list[tuple[str, float, float]] = [
    ("Молоко 3.2% 950г", 92.99, 89.99),
    ("Молоко 2.5% 930мл", 84.99, 86.49),
    ("Молоко 3.2% 2л", 169.99, 164.99),
    ("Кефир 2.5% 900г", 79.99, 82.99),
    ("Творог 5% 200г", 74.99, 69.99),
    ("Хлеб белый нарезной 400г", 44.99, 42.99),
    ("Хлеб ржаной 350г", 49.99, 52.99),
    ("Булочка с маком 80г", 29.99, 27.99),
    ("Яйца куриные С1 10шт", 119.99, 124.99),
    ("Гречка ядрица 800г", 109.99, 99.99),
    ("Рис круглозёрный 900г", 119.99, 124.99),
    ("Макароны спагетти 450г", 64.99, 59.99),
    ("Сахар-песок 1кг", 74.99, 79.99),
    ("Масло подсолнечное рафинированное 900мл", 134.99, 129.99),
    ("Масло сливочное 82.5% 180г", 189.99, 199.99),
    ("Сыр российский 50% 200г", 219.99, 209.99),
    ("Сосиски молочные 450г", 189.99, 179.99),
    ("Курица тушка охлаждённая 1кг", 229.99, 239.99),
    ("Картофель мытый 1кг", 49.99, 44.99),
    ("Яблоки Гала 1кг", 119.99, 129.99),
    ("Бананы 1кг", 99.99, 94.99),
    ("Чай чёрный 100 пакетиков", 199.99, 189.99),
    ("Кофе растворимый 190г", 389.99, 399.99),
    ("Энергетик Adrenaline 0.449л", 89.99, 84.99),
    ("Энергетик Flash Up 0.45л", 69.99, 74.99),
    ("Вода питьевая негазированная 1.5л", 39.99, 36.99),
    ("Кола газированный напиток 1л", 99.99, 94.99),
    ("Сок яблочный 1л", 109.99, 114.99),
    ("Йогурт питьевой клубника 270г", 54.99, 52.99),
    ("Сметана 15% 300г", 89.99, 92.99),
    ("Пельмени классические 800г", 279.99, 269.99),
    ("Колбаса варёная докторская 400г", 249.99, 259.99),
    ("Шоколад молочный 90г", 89.99, 84.99),
    ("Печенье овсяное 300г", 79.99, 74.99),
    ("Чипсы картофельные 140г", 129.99, 124.99),
    ("Лапша быстрого приготовления 90г", 34.99, 32.99),
    ("Мука пшеничная 2кг", 99.99, 104.99),
    ("Соль поваренная 1кг", 24.99, 22.99),
    ("Огурцы 1кг", 159.99, 149.99),
    ("Помидоры 1кг", 199.99, 189.99),
    ("Пиво светлое 4.5% 0.5л", 79.99, 84.99),
    ("Пиво безалкогольное 0.5л", 69.99, 72.99),
]

# Примеры, которые показываются пользователю, если в демо-каталоге ничего не нашлось
DEMO_EXAMPLES = ("молоко", "хлеб", "яйца", "гречка", "энергетик", "булочка", "пельмени")


def _norm(text: str) -> str:
    return text.casefold().replace("ё", "е")


def _stem(word: str) -> str:
    """Отбрасывает окончание, чтобы «яйцо» находило «Яйца», а «энергетики» — «Энергетик»."""
    return word[: max(3, len(word) - 2)] if len(word) > 3 else word


def matches(query: str, name: str, loose: bool = True) -> bool:
    """Точное совпадение слов запроса, а при loose=True — совпадение по началу слова."""
    words = _norm(name).split()
    return all(any(w.startswith(_stem(t) if loose else t) for w in words) for t in _norm(query).split())


class DemoParser(StoreChainParser):
    def __init__(self, chain: str) -> None:
        self.chain = chain

    def _price(self, index: int, row: tuple[str, float, float]) -> float:
        return row[2] if self.chain == "Магнит" else row[1]

    def find_store(self, city: City) -> Store:
        return Store(self.chain, "DEMO", f"Демо-магазин ({city.name})", city.lat, city.lon)

    def search(self, store: Store, query: str, limit: int) -> list[Product]:
        result: list[Product] = []
        # сначала точное совпадение («молоко» не должно находить «молочные сосиски»),
        # и только если ничего нет — по началу слова («яйцо» → «Яйца»)
        loose = not any(matches(query, row[0], loose=False) for row in _CATALOG)
        for index, row in enumerate(_CATALOG):
            name = row[0]
            price = self._price(index, row)
            if not matches(query, name, loose):
                continue
            up = unit_price(price, name)
            home = "https://magnit.ru/" if self.chain == "Магнит" else "https://online.metro-cc.ru/"
            result.append(
                Product(
                    chain=self.chain,
                    product_id=f"demo-{index}",
                    name=name,
                    price=price,
                    unit_price=up[0] if up else None,
                    unit_label=up[1] if up else None,
                    url=home,
                    store_address=store.address,
                    is_demo=True,
                )
            )
        return result[:limit]
