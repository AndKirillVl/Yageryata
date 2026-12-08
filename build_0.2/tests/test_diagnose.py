import yageryata.diagnose as diagnose
from yageryata.config import DEFAULT_SETTINGS
from yageryata.http import ParserError
from yageryata.models import Store


class FakeResp:
    def __init__(self, status, text=""):
        self.status_code, self.text = status, text


def run(monkeypatch, tmp_path, resp, find):
    monkeypatch.setattr("yageryata.sessions.SESSION_DIR", tmp_path)
    monkeypatch.setattr(diagnose.requests, "get", lambda *a, **k: resp)
    for cls in (diagnose.PyaterochkaParser, diagnose.PerekrestokParser, diagnose.MagnitParser):
        monkeypatch.setattr(cls, "find_store", find)
    lines = []
    ok = diagnose.run_check(dict(DEFAULT_SETTINGS), "Пенза", lines.append)
    return ok, "\n".join(lines)


def test_check_reports_ip_block(monkeypatch, tmp_path):
    def blocked(self, city):
        raise ParserError("доступ запрещён")

    ok, text = run(monkeypatch, tmp_path, FakeResp(403, "<h1>Проблемы со связью</h1>"), blocked)
    assert not ok
    assert "заблокирован ваш адрес" in text and "ОШИБКА — доступ запрещён" in text
    assert text.count("== ") == 3 and "нет (кнопка «Доступ к сетям»)" in text


def test_check_all_ok(monkeypatch, tmp_path):
    ok, text = run(monkeypatch, tmp_path, FakeResp(200), lambda self, city: Store("X", "1", "г Пенза"))
    assert ok and "успешно — г Пенза" in text and "ОШИБКА" not in text
