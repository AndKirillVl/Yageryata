import json
from pathlib import Path

from yageryata.models import Store
from yageryata.parsers.perekrestok import parse_products, parse_shops, product_url

FIX = Path(__file__).parent / "fixtures"
STORE = Store("Перекрёсток", "2001", "г Пенза, ул Московская, 10")


def load(name):
    return json.loads((FIX / name).read_text(encoding="utf-8"))


def test_parse_shops_coordinates_and_filters():
    shops = parse_shops(load("perekrestok_shops.json"))
    assert [s.code for s in shops] == ["1235", "2001"]  # без каталога и без id — отброшены
    penza = shops[1]
    assert (penza.lat, penza.lon) == (53.1960, 45.0190)  # в ответе порядок [долгота, широта]


def test_parse_products_kopecks_old_price_and_stock():
    products = parse_products(load("perekrestok_search.json"), STORE)
    assert [p.product_id for p in products][:3] == ["3431579", "3431580", "3431581"]
    milk = products[0]
    assert milk.price == 89.99 and milk.old_price is None
    assert milk.unit_label == "л" and milk.unit_price == round(89.99 / 0.97, 2)
    assert milk.in_stock is True
    promo = products[1]
    assert promo.price == 102.99 and promo.old_price == 109.99
    assert products[2].in_stock is False and products[2].old_price is None  # gross == price — не скидка


def test_product_url():
    products = parse_products(load("perekrestok_search.json"), STORE)
    assert products[0].url == (
        "https://www.perekrestok.ru/cat/370/p/moloko-pitevoe-ultrapasterizovannoe-3-2-pr-st-970ml-3431579"
    )
    assert products[1].url.startswith("https://www.perekrestok.ru/cat/370/p/")  # категория из primaryCategory
    assert "cat/search?search=" in product_url({"title": "x"}, "Товар без ссылки")


def test_parse_garbage():
    assert parse_products({}, STORE) == [] and parse_products(None, STORE) == []
    assert parse_shops({"content": {}}) == [] and parse_shops([]) == []
