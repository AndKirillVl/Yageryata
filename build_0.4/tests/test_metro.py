from pathlib import Path

from yageryata.parsers.metro import STORES, page_store_address, parse_search_page

FIX = Path(__file__).parent / "fixtures"


def page():
    return (FIX / "metro_search.html").read_text(encoding="utf-8")


def test_parse_real_cards():
    products = parse_search_page(page(), STORES[0])
    assert [p.product_id for p in products] == ["99904", "248728", "263640", "612344", "92845"]
    rioba = products[0]
    assert rioba.name == "RIOBA Молоко ультрапастеризованное безлактозное 1.8%, 1л"
    assert rioba.price == 129.0 and rioba.old_price == 142.0
    assert rioba.unit_price == 129.0 and rioba.unit_label == "л"
    assert rioba.url == "https://online.metro-cc.ru/products/1l-moloko-upast-blakt-18-rioba-bzmzh"
    assert rioba.in_stock and rioba.chain == "METRO"
    assert products[3].old_price is None  # у товара нет старой цены


def test_price_with_thousands_and_multipack():
    pack = parse_search_page(page(), STORES[0])[-1]
    assert pack.name.startswith("Энергетический напиток Adrenaline Rush, 250мл x 12 шт")
    assert pack.price == 1284.0  # «1&nbsp;284» на странице
    assert pack.unit_price == round(1284 / 3, 2) and pack.unit_label == "л"  # 12 × 0,25 л = 3 л


def test_kopecks_and_out_of_stock():
    card = (
        '<div id="1" data-sku="1" class="product-card">'
        '<span class="product-unit-prices__actual"><span class="product-price__sum">'
        '<span class="product-price__sum-rubles">94</span><span class="product-price__sum-penny">.90</span>'
        '</span></span>'
        '<a href="/products/x" data-qa="product-card-name" title="Хлеб &quot;Дарницкий&quot; 700г" '
        'data-gtm-in-stock="0">'
    )
    (p,) = parse_search_page(card, STORES[0])
    assert p.price == 94.9 and p.name == 'Хлеб "Дарницкий" 700г' and p.in_stock is False


def test_store_address_from_header():
    assert "Засечное" in page_store_address(page())


def test_garbage():
    assert parse_search_page("", STORES[0]) == [] and parse_search_page("<html></html>", STORES[0]) == []
