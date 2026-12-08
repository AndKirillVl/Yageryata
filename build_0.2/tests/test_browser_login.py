"""Проверка входа через браузер на локальной заглушке сайта (нужны playwright и Chromium, иначе пропускается)."""

import dataclasses
import http.server
import os
import threading
from pathlib import Path

import pytest

pytest.importorskip("playwright.sync_api")

from yageryata import browser_login  # noqa: E402
from yageryata.browser_login import SITES, BrowserLoginError, capture_session  # noqa: E402
from yageryata.sessions import load_session  # noqa: E402

CHROMIUM = Path(os.environ.get("YAGERYATA_BROWSER") or "/opt/pw-browsers/chromium-1243/chrome-linux64/chrome")
needs_browser = pytest.mark.skipif(
    not CHROMIUM.exists() or not os.environ.get("DISPLAY"), reason="нет Chromium или графического дисплея"
)

PAGE = b"<html><body><script>fetch('/api/customer/1.4.1.0/shop', {headers: {'X-Test': 'yes'}})</script>ok</body></html>"


class Handler(http.server.BaseHTTPRequestHandler):
    api_status = 200

    def do_GET(self):  # noqa: N802
        if "/api/customer/" in self.path:
            self.send_response(self.api_status)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b"{}")
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Set-Cookie", "spid=abc123; Path=/")
        self.end_headers()
        self.wfile.write(PAGE)

    def log_message(self, *args):
        pass


@pytest.fixture
def server():
    handler = type("H", (Handler,), {})
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield handler, f"http://127.0.0.1:{srv.server_address[1]}/"
    srv.shutdown()


@pytest.fixture
def local_site(monkeypatch, tmp_path):
    monkeypatch.setenv("YAGERYATA_BROWSER", str(CHROMIUM))
    monkeypatch.setattr("yageryata.sessions.SESSION_DIR", tmp_path)
    monkeypatch.setitem(SITES, "perekrestok", dataclasses.replace(SITES["perekrestok"], cookie_domains=("127.0.0.1",)))
    return tmp_path


@needs_browser
def test_capture_session_saves_cookies_and_headers(server, local_site):
    _, url = server
    logs = []
    count = capture_session("perekrestok", timeout_sec=30, log=logs.append, start_url=url)
    assert count == 1
    data = load_session("perekrestok", local_site)
    assert data["cookies"] == {"spid": "abc123"}
    assert data["headers"].get("x-test") == "yes"
    assert "cookie" not in data["headers"]
    assert any("сессия сохранена" in m for m in logs)


@needs_browser
def test_capture_session_times_out_when_site_is_blocked(server, local_site):
    handler, url = server
    handler.api_status = 403  # сайт «блокирует» — как страница «Проблемы со связью»
    with pytest.raises(BrowserLoginError, match="так и не заработал"):
        capture_session("perekrestok", timeout_sec=3, log=lambda m: None, start_url=url)
    assert load_session("perekrestok", local_site) is None


def test_missing_browser_gives_clear_message(monkeypatch):
    monkeypatch.setenv("YAGERYATA_BROWSER", "/нет/такого/браузера")
    with pytest.raises(BrowserLoginError, match="Не найден Microsoft Edge или Google Chrome"):
        browser_login.capture_session("pyaterochka", timeout_sec=1, log=lambda m: None)
