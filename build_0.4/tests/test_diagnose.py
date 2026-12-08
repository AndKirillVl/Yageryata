import yageryata.diagnose as diagnose
from yageryata.config import DEFAULT_SETTINGS
from yageryata.http import ParserError
from yageryata.models import Product, Store


def run(monkeypatch, find, search):
    for _, cls in diagnose.PARSERS:
        monkeypatch.setattr(cls, "find_store", find)
        monkeypatch.setattr(cls, "search", search)
    lines = []
    ok = diagnose.run_check(dict(DEFAULT_SETTINGS), "Пенза", lines.append)
    return ok, "\n".join(lines)


def test_check_all_ok(monkeypatch):
    ok, text = run(monkeypatch, lambda self, city: Store("X", "1", "г Пенза"),
                   lambda self, store, q, n: [Product("X", "1", "Молоко 1л", 99.0)])
    assert ok and "найдено 1" in text and "Молоко 1л — 99.00 ₽" in text and text.count("== ") == 2


def test_check_reports_error(monkeypatch):
    def blocked(self, city):
        raise ParserError("сайт не пускает программу (HTTP 403)")

    ok, text = run(monkeypatch, blocked, lambda *a: [])
    assert not ok and "ОШИБКА — сайт не пускает программу" in text
