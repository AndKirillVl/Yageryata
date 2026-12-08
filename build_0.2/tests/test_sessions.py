from yageryata.sessions import clean_headers, load_session, parse_cookie_header, save_session, session_saved_at


def test_parse_cookie_header():
    assert parse_cookie_header("a=1; b=два; c=x=y") == {"a": "1", "b": "два", "c": "x=y"}
    assert parse_cookie_header("") == {} and parse_cookie_header("мусор без равно") == {}


def test_clean_headers_drops_hop_by_hop_and_keeps_app_headers():
    cleaned = clean_headers({
        "Host": "h", "Cookie": "a=1", "User-Agent": "UA", "X-App-Version": "8.1", "Auth": "Bearer t",
        "sec-fetch-mode": "cors", "Accept-Encoding": "gzip", ":authority": "x",
    })
    assert cleaned == {"user-agent": "UA", "x-app-version": "8.1", "auth": "Bearer t"}


def test_save_and_load_roundtrip(tmp_path):
    assert load_session("pyaterochka", tmp_path) is None
    save_session("pyaterochka", {"spjs": "1"}, {"X-Platform": "webapp", "Cookie": "no"}, tmp_path)
    data = load_session("pyaterochka", tmp_path)
    assert data["cookies"] == {"spjs": "1"} and data["headers"] == {"x-platform": "webapp"}
    assert session_saved_at("pyaterochka", tmp_path)


def test_broken_or_empty_file_is_ignored(tmp_path):
    (tmp_path / "a.json").write_text("{oops", encoding="utf-8")
    (tmp_path / "b.json").write_text('{"cookies": {}}', encoding="utf-8")
    assert load_session("a", tmp_path) is None and load_session("b", tmp_path) is None
