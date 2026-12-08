"""Сквозная проверка парсеров с подменённым HTTP-слоем (без интернета)."""

import json
from pathlib import Path

import pytest

from yageryata.config import CITIES, DEFAULT_SETTINGS
from yageryata.http import ParserError
from yageryata.parsers.magnit import MagnitParser
from yageryata.parsers.metro import MetroParser

FIX = Path(__file__).parent / "fixtures"


def load(name):
    return json.loads((FIX / name).read_text(encoding="utf-8"))





def test_magnit_flow(monkeypatch):
    parser = MagnitParser(dict(DEFAULT_SETTINGS))
    seen = []

    def fake(method, url, **kw):
        seen.append((url, kw.get("json_body")))
        if url.endswith("/stores-facade/search"):
            return load("magnit_stores.json")
        if url.endswith("/stores-facade/store"):
            return {"address": "г Пенза, ул Попова, д 5"}
        return load("magnit_search.json")

    monkeypatch.setattr(parser.http, "request_json", fake)
    store = parser.find_store(CITIES["Пенза"])
    assert store.code == "222" and store.address.startswith("г Пенза")
    products = parser.search(store, "молоко", 20)
    assert len(products) == 3
    assert seen[-1][1]["term"] == "молоко" and seen[-1][1]["storeCode"] == "222"


def test_magnit_radius_expands(monkeypatch):
    parser = MagnitParser(dict(DEFAULT_SETTINGS))
    radii = []

    def fake(method, url, **kw):
        if url.endswith("/stores-facade/search"):
            radii.append(kw["json_body"]["filters"]["geo"]["distance_meters"])
            return {"items": {"items": []}} if len(radii) < 3 else load("magnit_stores.json")
        return {"address": ""}

    monkeypatch.setattr(parser.http, "request_json", fake)
    parser.find_store(CITIES["Пенза"])
    assert radii == [3000, 10000, 30000]





def test_metro_flow_sets_store_and_age_cookies(monkeypatch):
    parser = MetroParser(dict(DEFAULT_SETTINGS, proxy="http://p:1"), adult=True)
    seen = []

    def fake(method, url, **kw):
        seen.append((url, kw.get("params"), parser.http.session.cookies.get("metroStoreId")))
        return (FIX / "metro_search.html").read_text(encoding="utf-8")

    monkeypatch.setattr(parser.http, "request_text", fake)
    store = parser.find_store(CITIES["Пенза"])
    assert store.code == "52"
    products = parser.search(store, "молоко", 3)
    assert len(products) == 3
    assert seen[0] == ("https://online.metro-cc.ru/search", {"q": "молоко"}, "52")
    assert parser.http.session.cookies.get("is18Confirmed") == "true"
    assert parser.http.session.proxies["https"] == "http://p:1"


def test_metro_age_cookie_false_by_default():
    assert MetroParser(dict(DEFAULT_SETTINGS)).http.session.cookies.get("is18Confirmed") == "false"


def test_metro_no_store_far_from_penza():
    with pytest.raises(ParserError, match="не найдено магазинов"):
        MetroParser(dict(DEFAULT_SETTINGS)).find_store(CITIES["Кузнецк"])  # единственный METRO — под Пензой


def test_metro_unexpected_page(monkeypatch):
    parser = MetroParser(dict(DEFAULT_SETTINGS))
    monkeypatch.setattr(parser.http, "request_text", lambda *a, **k: "<html>что-то другое</html>")
    with pytest.raises(ParserError, match="без списка товаров"):
        parser.search(parser.find_store(CITIES["Пенза"]), "молоко", 5)


def test_metro_empty_result(monkeypatch):
    parser = MetroParser(dict(DEFAULT_SETTINGS))
    monkeypatch.setattr(parser.http, "request_text",
                        lambda *a, **k: (FIX / "metro_empty.html").read_text(encoding="utf-8"))
    assert parser.search(parser.find_store(CITIES["Пенза"]), "ываываыва", 5) == []
