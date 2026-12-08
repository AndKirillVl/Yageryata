import pytest

from yageryata.compare import (
    SORT_AZ,
    SORT_BEST,
    SORT_MODES,
    SORT_PRICE_ASC,
    SORT_PRICE_DESC,
    SORT_ZA,
    best_per_chain,
    run_search,
    sort_products,
    verdict,
)
from yageryata.http import ParserError
from yageryata.models import City, Product, Store
from yageryata.parsers.base import StoreChainParser
from yageryata.parsers.demo import DemoParser


class BrokenParser(StoreChainParser):
    chain = "Магнит"

    def find_store(self, city: City) -> Store:
        raise ParserError("Магнит: доступ запрещён")

    def search(self, store, query, limit):  # pragma: no cover
        raise AssertionError


class CrashParser(BrokenParser):
    def find_store(self, city: City) -> Store:
        raise KeyError("boom")


def demo_parsers():
    return {"Пятёрочка": DemoParser("Пятёрочка"), "Магнит": DemoParser("Магнит")}


def test_search_finds_products_in_both_chains():
    result = run_search("молоко", "Пенза", demo_parsers(), 20, demo=True)
    chains = {p.chain for p in result.products}
    assert chains == {"Пятёрочка", "Магнит"}
    assert not result.errors
    assert all(p.is_demo for p in result.products)


def test_one_chain_failure_does_not_break_other():
    parsers = {"Пятёрочка": DemoParser("Пятёрочка"), "Магнит": BrokenParser()}
    result = run_search("хлеб", "Пенза", parsers, 20)
    assert {p.chain for p in result.products} == {"Пятёрочка"}
    assert "доступ запрещён" in result.errors["Магнит"]


def test_unexpected_exception_is_reported_not_raised():
    parsers = {"Магнит": CrashParser()}
    result = run_search("хлеб", "Пенза", parsers, 20)
    assert result.products == [] and "Магнит" in result.errors


def test_empty_query_and_unknown_city_rejected():
    with pytest.raises(ValueError):
        run_search("   ", "Пенза", demo_parsers(), 20)
    with pytest.raises(ValueError):
        run_search("молоко", "Москва", demo_parsers(), 20)


def test_store_is_cached_between_searches():
    calls = []

    class Counting(DemoParser):
        def find_store(self, city):
            calls.append(city.name)
            return super().find_store(city)

    cache = {}
    parsers = {"Пятёрочка": Counting("Пятёрочка")}
    run_search("молоко", "Пенза", parsers, 5, cache)
    run_search("хлеб", "Пенза", parsers, 5, cache)
    assert calls == ["Пенза"]


def test_sort_and_best_per_chain_use_unit_price():
    a = Product("Пятёрочка", "1", "Молоко 1л", 100.0, unit_price=100.0, unit_label="л")
    b = Product("Пятёрочка", "2", "Молоко 2л", 170.0, unit_price=85.0, unit_label="л")
    c = Product("Магнит", "3", "Молоко 1л", 90.0, unit_price=90.0, unit_label="л")
    assert [p.product_id for p in sort_products([a, b, c])] == ["2", "3", "1"]
    best = best_per_chain([a, b, c])
    assert best["Пятёрочка"].product_id == "2" and best["Магнит"].product_id == "3"
    assert verdict([a, b, c]).startswith("Выгоднее в «Пятёрочка»")


def test_verdict_single_chain_empty_and_equal():
    assert verdict([]) == "Ничего не найдено."
    only = Product("Магнит", "1", "Хлеб", 40.0)
    assert "только в сети «Магнит»" in verdict([only])
    same = [Product("Магнит", "1", "Хлеб", 40.0), Product("Пятёрочка", "2", "Хлеб", 40.0)]
    assert verdict(same).startswith("Цены одинаковы")


def test_out_of_stock_ignored_for_best_when_alternatives_exist():
    gone = Product("Магнит", "1", "Хлеб", 10.0, in_stock=False)
    here = Product("Магнит", "2", "Хлеб", 40.0)
    assert best_per_chain([gone, here])["Магнит"].product_id == "2"


def sample():
    return [
        Product("Магнит", "1", "Яблоки Гала 1кг", 130.0),
        Product("Пятёрочка", "2", "Ёжики мармелад 300г", 90.0),
        Product("Перекрёсток", "3", "Молоко 1л", 70.0),
        Product("Магнит", "4", "Арбуз 1кг", 70.0),
    ]


def test_sort_az_za_with_yo():
    names = [p.name for p in sort_products(sample(), SORT_AZ)]
    assert names == ["Арбуз 1кг", "Ёжики мармелад 300г", "Молоко 1л", "Яблоки Гала 1кг"]  # «Ё» как «Е»
    assert [p.name for p in sort_products(sample(), SORT_ZA)] == names[::-1]


def test_sort_by_price_both_directions():
    asc = [p.price for p in sort_products(sample(), SORT_PRICE_ASC)]
    assert asc == [70.0, 70.0, 90.0, 130.0]
    assert [p.price for p in sort_products(sample(), SORT_PRICE_DESC)] == [130.0, 90.0, 70.0, 70.0]
    # при равной цене — по алфавиту
    assert [p.name for p in sort_products(sample(), SORT_PRICE_ASC)][:2] == ["Арбуз 1кг", "Молоко 1л"]


def test_sort_default_and_unknown_mode_use_best_first():
    a = Product("Магнит", "1", "Молоко 1л", 100.0, unit_price=100.0, unit_label="л")
    b = Product("Магнит", "2", "Молоко 2л", 170.0, unit_price=85.0, unit_label="л")
    assert [p.product_id for p in sort_products([a, b], SORT_BEST)] == ["2", "1"]
    assert [p.product_id for p in sort_products([a, b], "что-то странное")] == ["2", "1"]
    assert sort_products([], SORT_AZ) == [] and len(SORT_MODES) == 5


def test_sort_does_not_change_input_list():
    items = sample()
    before = list(items)
    sort_products(items, SORT_AZ)
    assert items == before


def test_verdict_three_chains():
    items = [
        Product("Пятёрочка", "1", "Молоко 1л", 100.0, unit_price=100.0, unit_label="л"),
        Product("Перекрёсток", "2", "Молоко 1л", 90.0, unit_price=90.0, unit_label="л"),
        Product("Магнит", "3", "Молоко 1л", 95.0, unit_price=95.0, unit_label="л"),
    ]
    text = verdict(items)
    assert text.startswith("Выгоднее в «Перекрёсток»")
    assert "В «Магнит»" in text and "В «Пятёрочка»" in text
