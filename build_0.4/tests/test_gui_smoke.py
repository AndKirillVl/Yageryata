"""Дымовой тест окна: запускается только если есть tkinter и графический дисплей."""

import time

import pytest

tk = pytest.importorskip("tkinter")


@pytest.fixture
def app(tmp_path):
    from yageryata.gui import App

    try:
        window = App(demo=True, city="Пенза", db_path=str(tmp_path / "t.db"))
    except tk.TclError:
        pytest.skip("нет графического дисплея")
    window._set_adult(True)  # чтобы тесты не останавливались на вопросе «Вам есть 18 лет?»
    yield window
    window.destroy()


def pump(app, seconds=3.0, until=lambda: False):
    end = time.time() + seconds
    while time.time() < end and not until():
        app.update()
        time.sleep(0.02)


def test_demo_search_favorite_flow(app):
    app.query_var.set("молоко")
    app._start_search()
    pump(app, until=lambda: len(app.tree.get_children()) > 0)
    rows = app.tree.get_children()
    assert len(rows) >= 4
    assert "Выгоднее" in app.verdict_var.get() or "Цены одинаковы" in app.verdict_var.get()
    assert "ДЕМО" in app.banner.cget("text")

    app.tree.selection_set(rows[0])
    app.update()
    assert str(app.fav_btn.cget("state")) == "normal"
    app._add_favorite()
    assert len(app.fav_tree.get_children()) == 1
    assert "(демо)" in app.fav_tree.item(app.fav_tree.get_children()[0], "values")[2]


def test_city_persisted(app):
    app.city_var.set("Кузнецк")
    app._on_city_change()
    assert app.storage.get_setting("city") == "Кузнецк"


def test_empty_result_message(app):
    app.query_var.set("несуществующийтовар")
    app._start_search()
    pump(app, until=lambda: "Ничего не найдено" in app.verdict_var.get())
    assert "Ничего не найдено" in app.verdict_var.get()


def run_demo_search(app, query="молоко"):
    app.query_var.set(query)
    app._start_search()
    pump(app, until=lambda: len(app.tree.get_children()) > 0)


def names(app):
    return [app.tree.item(i, "values")[1] for i in app.tree.get_children()]


def prices(app):
    return [float(app.tree.item(i, "values")[2]) for i in app.tree.get_children()]


def test_demo_has_both_chains(app):
    run_demo_search(app)
    chains = {app.tree.item(i, "values")[0] for i in app.tree.get_children()}
    assert chains == {"METRO", "Магнит"}


def test_sort_modes_reorder_table_and_persist(app):
    from yageryata.compare import SORT_AZ, SORT_PRICE_ASC, SORT_PRICE_DESC, SORT_ZA

    run_demo_search(app)
    for mode, check in (
        (SORT_AZ, lambda: names(app) == sorted(names(app), key=lambda n: n.casefold().replace("ё", "е"))),
        (SORT_ZA, lambda: names(app) == sorted(names(app), key=lambda n: n.casefold().replace("ё", "е"), reverse=True)),
        (SORT_PRICE_ASC, lambda: prices(app) == sorted(prices(app))),
        (SORT_PRICE_DESC, lambda: prices(app) == sorted(prices(app), reverse=True)),
    ):
        app.sort_var.set(mode)
        app._on_sort_change()
        assert check(), mode
        assert app.storage.get_setting("sort") == mode


def event_at(app, tree, iid, column_id):
    """Событие мыши в центре ячейки (строка iid, колонка column_id)."""
    app.update()
    index = list(tree["columns"]).index(column_id) + 1
    x, y, w, h = tree.bbox(iid, f"#{index}")

    class Event:
        pass

    ev = Event()
    ev.x, ev.y = x + w // 2, y + h // 2
    return ev


def test_link_cell_click_opens_browser(app, monkeypatch):
    opened = []
    monkeypatch.setattr("yageryata.gui.webbrowser.open", lambda url: opened.append(url))
    run_demo_search(app)
    app.deiconify()
    app.update()
    iid = app.tree.get_children()[0]
    product = app._results[iid]
    app._on_link_click(app.tree, event_at(app, app.tree, iid, "link"), app._results_url)
    assert opened == [product.url] and product.url.startswith("https://")
    # щелчок по другой колонке ссылку не открывает
    app._on_link_click(app.tree, event_at(app, app.tree, iid, "name"), app._results_url)
    assert len(opened) == 1



def test_demo_empty_result_explains_what_to_type(app):
    app.query_var.set("смартфон")
    app._start_search()
    pump(app, until=lambda: "Ничего не найдено" in app.verdict_var.get())
    text = app.verdict_var.get()
    assert "демо-каталоге нет «смартфон»" in text and "молоко" in text


def test_demo_toggle_clears_old_results_and_searches_again(app, monkeypatch):
    run_demo_search(app)
    assert app.tree.get_children()
    started = []
    monkeypatch.setattr(app, "_start_search", lambda: started.append(True))
    app.demo_var.set(False)
    app._on_demo_toggle()
    assert not app.tree.get_children() and started == [True]
    assert "Настоящие цены" in app.banner.cget("text") and "выключен" in app.status_var.get()
    app.demo_var.set(True)
    app.query_var.set("")
    app._on_demo_toggle()
    assert "ДЕМО-РЕЖИМ" in app.banner.cget("text") and "Режим изменён" in app.verdict_var.get()



def test_age_question_asked_once_and_hides_alcohol(tmp_path, monkeypatch):
    from yageryata.gui import App

    try:
        window = App(demo=True, city="Пенза", db_path=str(tmp_path / "age.db"))
    except tk.TclError:
        pytest.skip("нет графического дисплея")
    asked = []
    monkeypatch.setattr("yageryata.gui.messagebox.askyesnocancel", lambda *a, **k: asked.append(a) or False)
    try:
        assert window.age_btn.cget("text") == "Вам есть 18 лет?"
        window.query_var.set("пиво")
        window._start_search()
        pump(window, until=lambda: len(window.tree.get_children()) > 0)
        names = [window.tree.item(i, "values")[1] for i in window.tree.get_children()]
        assert names and all("безалкогольное" in n for n in names)
        assert "Скрыто товаров с алкоголем" in window.verdict_var.get()
        assert window.age_btn.cget("text") == "18+: нет" and window.storage.get_setting("adult") == "no"
        window._start_search()  # второй поиск — без повторного вопроса
        pump(window, 0.5)
        assert len(asked) == 1
    finally:
        window.destroy()


def test_age_answer_yes_reaches_metro_parser(app):
    from yageryata.gui import build_parsers

    assert app.age_btn.cget("text") == "18+: да"
    parsers = build_parsers(app.settings, demo=False, adult=True)
    assert parsers["METRO"].http.session.cookies.get("is18Confirmed") == "true"


def test_cancel_age_question_does_not_search(tmp_path, monkeypatch):
    from yageryata.gui import App

    try:
        window = App(demo=True, city="Пенза", db_path=str(tmp_path / "cancel.db"))
    except tk.TclError:
        pytest.skip("нет графического дисплея")
    monkeypatch.setattr("yageryata.gui.messagebox.askyesnocancel", lambda *a, **k: None)
    try:
        window.query_var.set("молоко")
        window._start_search()
        assert not window._busy and window.storage.get_setting("adult", "") == ""
    finally:
        window.destroy()
