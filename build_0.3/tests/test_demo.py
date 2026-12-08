from yageryata.config import CITIES
from yageryata.parsers.demo import DEMO_EXAMPLES, DemoParser, matches


def search(query, chain="Магнит"):
    parser = DemoParser(chain)
    return parser.search(parser.find_store(CITIES["Пенза"]), query, 50)


def test_word_forms_and_yo_are_found():
    assert matches("яйцо", "Яйца куриные С1 10шт")
    assert matches("энергетики", "Энергетик Flash Up 0.45л")
    assert matches("черный чай", "Чай чёрный 100 пакетиков")
    assert matches("МОЛОКО", "Молоко 3.2% 2л")
    assert not matches("кола", "Молоко 3.2% 2л")


def test_every_example_finds_something_in_every_chain():
    for chain in ("METRO", "Магнит"):
        for word in DEMO_EXAMPLES:
            assert search(word, chain), (chain, word)


def test_demo_products_are_marked_and_link_to_store_site():
    products = search("молоко", "METRO")
    assert len(products) == 3
    assert all(p.is_demo and p.url == "https://online.metro-cc.ru/" for p in products)


def test_unknown_product_gives_empty_list():
    assert search("смартфон") == []


def test_match_only_from_word_start():
    assert [p.name for p in search("кола")] == ["Кола газированный напиток 1л"]  # не «шоколад»
    assert [p.name for p in search("яйцо")] == ["Яйца куриные С1 10шт"]
