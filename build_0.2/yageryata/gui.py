"""Окно приложения (Tkinter): выбор города, поиск, сравнение цен, сортировка, избранное."""

from __future__ import annotations

import dataclasses
import queue
import threading
import tkinter as tk
import webbrowser
from tkinter import messagebox, ttk
from typing import Any

from . import APP_NAME, __version__
from .browser_login import SITES, BrowserLoginError, capture_session
from .compare import SORT_BEST, SORT_MODES, StoreCache, best_per_chain, run_search, sort_products, verdict
from .config import CITIES, DATA_DIR, DEFAULT_CITY, DEFAULT_SETTINGS, load_settings
from .models import Product, SearchResult
from .parsers.base import StoreChainParser
from .parsers.demo import DemoParser
from .parsers.magnit import MagnitParser
from .parsers.perekrestok import PerekrestokParser
from .parsers.pyaterochka import PyaterochkaParser
from .sessions import load_session, parse_cookie_header, save_session, session_saved_at
from .storage import Storage

CHAINS = ("Пятёрочка", "Перекрёсток", "Магнит")
LINK_TEXT = "открыть ↗"
LINK_COLOR = "#0b57d0"


def build_parsers(settings: dict[str, Any], demo: bool) -> dict[str, StoreChainParser]:
    """Создаёт парсеры сетей: настоящие (с сохранённой сессией браузера) или демонстрационные."""
    if demo:
        return {chain: DemoParser(chain) for chain in CHAINS}
    return {
        "Пятёрочка": PyaterochkaParser(settings, load_session("pyaterochka")),
        "Перекрёсток": PerekrestokParser(settings, load_session("perekrestok")),
        "Магнит": MagnitParser(settings),
    }


class App(tk.Tk):
    def __init__(
        self,
        *,
        demo: bool | None = None,
        city: str | None = None,
        query: str | None = None,
        db_path: str | None = None,
    ) -> None:
        super().__init__()
        self.title(f"{APP_NAME} — v{__version__}")
        self.geometry("1100x680")
        self.minsize(900, 540)

        self.storage = Storage(db_path or DATA_DIR / "yageryata.db")
        try:
            self.settings = load_settings()
        except ValueError as exc:
            messagebox.showerror(APP_NAME, f"{exc}\nБудут использованы настройки по умолчанию.")
            self.settings = dict(DEFAULT_SETTINGS)
        self._store_cache: StoreCache = {}
        self._fav_urls: dict[str, str] = {}
        self._parsers: dict[bool, dict[str, StoreChainParser]] = {}
        self._queue: queue.Queue[tuple[str, Any]] = queue.Queue()
        self._results: dict[str, Product] = {}
        self._fav_ids: dict[str, int] = {}
        self._last_result: SearchResult | None = None
        self._busy = False
        self._login_busy = False
        self._access_status: dict[str, tk.StringVar] = {}

        saved_city = self.storage.get_setting("city", DEFAULT_CITY)
        start_city = city if city in CITIES else (saved_city if saved_city in CITIES else DEFAULT_CITY)
        start_demo = demo if demo is not None else self.storage.get_setting("demo", "0") == "1"
        saved_sort = self.storage.get_setting("sort", SORT_BEST)
        self.city_var = tk.StringVar(value=start_city)
        self.query_var = tk.StringVar(value=query or "")
        self.demo_var = tk.BooleanVar(value=start_demo)
        self.sort_var = tk.StringVar(value=saved_sort if saved_sort in SORT_MODES else SORT_BEST)

        self._build_ui()
        self._refresh_favorites()
        self._update_demo_banner()
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.after(150, self._poll_queue)
        if query:
            self.after(300, self._start_search)

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        style = ttk.Style(self)
        style.configure("Treeview", rowheight=26)
        style.configure("Header.TLabel", font=("Segoe UI", 15, "bold"))
        style.configure("Verdict.TLabel", font=("Segoe UI", 11, "bold"))

        top = ttk.Frame(self, padding=(12, 10, 12, 4))
        top.pack(fill="x")
        ttk.Label(top, text=APP_NAME, style="Header.TLabel").grid(row=0, column=0, columnspan=4, sticky="w")
        ttk.Label(top, text="Город:").grid(row=1, column=0, sticky="w", pady=(8, 0))
        self.city_box = ttk.Combobox(
            top, textvariable=self.city_var, values=list(CITIES), state="readonly", width=16
        )
        self.city_box.grid(row=1, column=1, sticky="w", padx=(4, 14), pady=(8, 0))
        self.city_box.bind("<<ComboboxSelected>>", self._on_city_change)
        ttk.Label(top, text="Товар:").grid(row=1, column=2, sticky="w", pady=(8, 0))
        entry = ttk.Entry(top, textvariable=self.query_var, width=34)
        entry.grid(row=1, column=3, sticky="we", padx=(4, 8), pady=(8, 0))
        entry.bind("<Return>", lambda _e: self._start_search())
        entry.focus_set()
        self.search_btn = ttk.Button(top, text="Найти", command=self._start_search)
        self.search_btn.grid(row=1, column=4, padx=(0, 14), pady=(8, 0))
        ttk.Button(top, text="Доступ к сетям…", command=self._open_access_dialog).grid(
            row=1, column=5, padx=(0, 14), pady=(8, 0)
        )
        ttk.Checkbutton(
            top, text="Демо-режим", variable=self.demo_var, command=self._on_demo_toggle
        ).grid(row=1, column=6, pady=(8, 0))
        top.columnconfigure(3, weight=1)

        self.banner = ttk.Label(self, text="", foreground="#b00020", padding=(12, 0))
        self.banner.pack(fill="x")

        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill="both", expand=True, padx=12, pady=(6, 0))

        # --- вкладка «Сравнение цен»
        tab_search = ttk.Frame(self.notebook, padding=8)
        self.notebook.add(tab_search, text="Сравнение цен")
        self.verdict_var = tk.StringVar(value="Введите название товара и нажмите «Найти».")
        ttk.Label(
            tab_search, textvariable=self.verdict_var, style="Verdict.TLabel", wraplength=1020, justify="left"
        ).pack(fill="x", pady=(0, 6))

        cols = ("chain", "name", "price", "old", "unit", "stock", "link")
        self.tree = ttk.Treeview(tab_search, columns=cols, show="headings", selectmode="browse")
        for col, title, width, anchor in (
            ("chain", "Магазин", 100, "w"),
            ("name", "Товар", 420, "w"),
            ("price", "Цена, ₽", 85, "e"),
            ("old", "Без скидки, ₽", 100, "e"),
            ("unit", "За кг / л, ₽", 110, "e"),
            ("stock", "Наличие", 70, "center"),
            ("link", "Ссылка", 90, "center"),
        ):
            self.tree.heading(col, text=title)
            self.tree.column(col, width=width, anchor=anchor, stretch=(col == "name"))
        self.tree.tag_configure("best", background="#d8f3dc")
        self.tree.tag_configure("out", foreground="#888888")

        bar = ttk.Frame(tab_search, padding=(0, 8, 0, 0))
        bar.pack(side="bottom", fill="x")
        self.fav_btn = ttk.Button(bar, text="★ В избранное", command=self._add_favorite, state="disabled")
        self.fav_btn.pack(side="left")
        self.open_btn = ttk.Button(bar, text="Открыть на сайте", command=self._open_selected, state="disabled")
        self.open_btn.pack(side="left", padx=8)
        ttk.Label(bar, text="Сортировка:").pack(side="left", padx=(16, 4))
        self.sort_box = ttk.Combobox(bar, textvariable=self.sort_var, values=SORT_MODES, state="readonly", width=24)
        self.sort_box.pack(side="left")
        self.sort_box.bind("<<ComboboxSelected>>", self._on_sort_change)
        ttk.Label(
            bar, text="Зелёный — самый выгодный товар сети.",
            foreground="#555555",
        ).pack(side="left", padx=12)
        scroll = ttk.Scrollbar(tab_search, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.tree.pack(side="left", fill="both", expand=True)
        self.tree.bind("<<TreeviewSelect>>", lambda _e: self._update_buttons())
        self.tree.bind("<Button-1>", lambda e: self._on_link_click(self.tree, e, self._results_url))
        self.tree.bind("<Motion>", lambda e: self._on_motion(self.tree, e, "link"))
        self.tree.bind("<Double-1>", self._on_double_click)

        # --- вкладка «Избранное»
        tab_fav = ttk.Frame(self.notebook, padding=8)
        self.notebook.add(tab_fav, text="Избранное")
        fcols = ("city", "chain", "name", "price", "saved", "link")
        self.fav_tree = ttk.Treeview(tab_fav, columns=fcols, show="headings", selectmode="browse")
        for col, title, width, anchor in (
            ("city", "Город", 100, "w"),
            ("chain", "Магазин", 100, "w"),
            ("name", "Товар", 400, "w"),
            ("price", "Цена при сохранении, ₽", 180, "e"),
            ("saved", "Сохранено", 130, "center"),
            ("link", "Ссылка", 90, "center"),
        ):
            self.fav_tree.heading(col, text=title)
            self.fav_tree.column(col, width=width, anchor=anchor, stretch=(col == "name"))
        fbar = ttk.Frame(tab_fav, padding=(0, 8, 0, 0))
        fbar.pack(side="bottom", fill="x")
        self.fav_open_btn = ttk.Button(fbar, text="Открыть на сайте", command=self._open_favorite, state="disabled")
        self.fav_open_btn.pack(side="left")
        self.fav_del_btn = ttk.Button(fbar, text="Удалить", command=self._remove_favorite, state="disabled")
        self.fav_del_btn.pack(side="left", padx=8)
        fscroll = ttk.Scrollbar(tab_fav, orient="vertical", command=self.fav_tree.yview)
        self.fav_tree.configure(yscrollcommand=fscroll.set)
        fscroll.pack(side="right", fill="y")
        self.fav_tree.pack(side="left", fill="both", expand=True)
        self.fav_tree.bind("<<TreeviewSelect>>", lambda _e: self._update_buttons())
        self.fav_tree.bind("<Button-1>", lambda e: self._on_link_click(self.fav_tree, e, self._fav_urls.get))
        self.fav_tree.bind("<Motion>", lambda e: self._on_motion(self.fav_tree, e, "link"))

        self.status_var = tk.StringVar(value="Готово.")
        ttk.Label(self, textvariable=self.status_var, relief="sunken", anchor="w", padding=(8, 2)).pack(
            fill="x", side="bottom", pady=(6, 0)
        )

    # ------------------------------------------------------------ helpers
    def _parsers_for(self, demo: bool) -> dict[str, StoreChainParser]:
        if demo not in self._parsers:
            self._parsers[demo] = build_parsers(self.settings, demo)
        return self._parsers[demo]

    def _update_demo_banner(self) -> None:
        if self.demo_var.get():
            self.banner.config(text="ДЕМО-РЕЖИМ: цены вымышленные, интернет не используется.")
        else:
            self.banner.config(text="")

    def _on_demo_toggle(self) -> None:
        self.storage.set_setting("demo", "1" if self.demo_var.get() else "0")
        self._update_demo_banner()

    def _on_city_change(self, _event: object = None) -> None:
        self.storage.set_setting("city", self.city_var.get())
        self.status_var.set(f"Город: {self.city_var.get()}. Введите товар и нажмите «Найти».")

    def _on_sort_change(self, _event: object = None) -> None:
        self.storage.set_setting("sort", self.sort_var.get())
        if self._last_result is not None:
            self._show_result(self._last_result)

    def _update_buttons(self) -> None:
        state = "normal" if self.tree.selection() else "disabled"
        self.fav_btn.config(state=state)
        self.open_btn.config(state=state)
        fstate = "normal" if self.fav_tree.selection() else "disabled"
        self.fav_open_btn.config(state=fstate)
        self.fav_del_btn.config(state=fstate)

    # ----------------------------------------------------- кликабельные ссылки
    def _results_url(self, iid: str) -> str:
        product = self._results.get(iid)
        return product.url if product else ""

    @staticmethod
    def _is_link_cell(tree: ttk.Treeview, event: tk.Event, column_id: str) -> bool:
        if tree.identify_region(event.x, event.y) != "cell":
            return False
        index = int(tree.identify_column(event.x)[1:]) - 1  # «#7» — номер колонки с единицы
        return bool(tree.identify_row(event.y)) and tree["columns"][index] == column_id

    def _on_motion(self, tree: ttk.Treeview, event: tk.Event, column_id: str) -> None:
        tree.configure(cursor="hand2" if self._is_link_cell(tree, event, column_id) else "")

    def _on_double_click(self, event: tk.Event) -> None:
        if not self._is_link_cell(self.tree, event, "link"):  # по ссылке уже открыли одним щелчком
            self._open_selected()

    def _on_link_click(self, tree: ttk.Treeview, event: tk.Event, url_of: Any) -> None:
        """Щелчок по ячейке «открыть ↗» открывает страницу товара в браузере."""
        if self._is_link_cell(tree, event, "link"):
            url = url_of(tree.identify_row(event.y))
            if url:
                webbrowser.open(url)

    # ------------------------------------------------------------- search
    def _start_search(self) -> None:
        if self._busy:
            return
        query = self.query_var.get().strip()
        if not query:
            messagebox.showinfo(APP_NAME, "Введите название товара.")
            return
        self._busy = True
        self.search_btn.config(state="disabled")
        self.status_var.set(f"Ищу «{query}» в г. {self.city_var.get()}…")
        city, demo = self.city_var.get(), self.demo_var.get()
        parsers = self._parsers_for(demo)
        limit = int(self.settings["results_per_store"])

        def worker() -> None:
            try:
                result = run_search(query, city, parsers, limit, self._store_cache if not demo else {}, demo)
                self._queue.put(("result", result))
            except Exception as exc:  # noqa: BLE001
                self._queue.put(("fatal", str(exc)))

        threading.Thread(target=worker, daemon=True).start()

    def _poll_queue(self) -> None:
        try:
            while True:
                kind, payload = self._queue.get_nowait()
                if kind == "login":
                    self._on_login_done(*payload)
                    continue
                self._busy = False
                self.search_btn.config(state="normal")
                if kind == "result":
                    self._last_result = payload
                    self._show_result(payload)
                else:
                    self.status_var.set("Ошибка поиска.")
                    messagebox.showerror(APP_NAME, payload)
        except queue.Empty:
            pass
        self.after(150, self._poll_queue)

    def _show_result(self, result: SearchResult) -> None:
        self.tree.delete(*self.tree.get_children())
        self._results.clear()
        best_ids = {(p.chain, p.product_id) for p in best_per_chain(result.products).values()}
        for product in sort_products(result.products, self.sort_var.get()):
            tags = []
            if (product.chain, product.product_id) in best_ids:
                tags.append("best")
            if not product.in_stock:
                tags.append("out")
            iid = self.tree.insert(
                "", "end",
                values=(
                    product.chain,
                    product.name,
                    f"{product.price:.2f}",
                    f"{product.old_price:.2f}" if product.old_price else "",
                    f"{product.unit_price:.2f} / {product.unit_label}" if product.unit_price is not None else "—",
                    "есть" if product.in_stock else "нет",
                    LINK_TEXT if product.url else "",
                ),
                tags=tags,
            )
            self._results[iid] = product
        text = verdict(result.products) if result.products else "Ничего не найдено."
        if result.errors:
            text += "\n" + "\n".join(f"⚠ {msg}" for msg in result.errors.values())
        self.verdict_var.set(text)
        stores = "; ".join(f"{c}: {s.address or s.code}" for c, s in result.stores.items())
        self.status_var.set(f"Найдено товаров: {len(result.products)}. Магазины — {stores}" if stores else "Готово.")
        self.notebook.select(0)
        self._update_buttons()

    # ---------------------------------------------------------- favorites
    def _selected_product(self) -> Product | None:
        sel = self.tree.selection()
        return self._results.get(sel[0]) if sel else None

    def _add_favorite(self) -> None:
        product = self._selected_product()
        if not product:
            return
        if product.is_demo:
            product = dataclasses.replace(product, name=f"{product.name} (демо)")
        is_new = self.storage.add_favorite(product, self.city_var.get())
        self._refresh_favorites()
        self.status_var.set(
            "Добавлено в избранное." if is_new else "Товар уже в избранном — цена и дата обновлены."
        )

    def _refresh_favorites(self) -> None:
        self.fav_tree.delete(*self.fav_tree.get_children())
        self._fav_ids.clear()
        self._fav_urls.clear()
        for fav in self.storage.list_favorites():
            iid = self.fav_tree.insert(
                "", "end",
                values=(fav.city, fav.chain, fav.name, f"{fav.price:.2f}", fav.saved_at, LINK_TEXT if fav.url else ""),
            )
            self._fav_ids[iid] = fav.id
            self._fav_urls[iid] = fav.url
        self._update_buttons()

    def _remove_favorite(self) -> None:
        sel = self.fav_tree.selection()
        if not sel:
            return
        if messagebox.askyesno(APP_NAME, "Удалить товар из избранного?"):
            self.storage.remove_favorite(self._fav_ids[sel[0]])
            self._refresh_favorites()
            self.status_var.set("Удалено из избранного.")

    # ------------------------------------------------------------ links
    def _open_selected(self) -> None:
        product = self._selected_product()
        if product and product.url:
            webbrowser.open(product.url)

    def _open_favorite(self) -> None:
        sel = self.fav_tree.selection()
        if sel and self._fav_urls.get(sel[0]):
            webbrowser.open(self._fav_urls[sel[0]])

    # ------------------------------------------------- доступ к сетям (403)
    def _access_text(self, slug: str) -> str:
        saved = session_saved_at(slug)
        return f"сессия получена {saved}" if saved else "сессии нет"

    def _open_access_dialog(self) -> None:
        win = tk.Toplevel(self)
        win.title("Доступ к сетям X5 (исправление ошибки 403)")
        win.transient(self)
        win.geometry("700x480")
        frame = ttk.Frame(win, padding=14)
        frame.pack(fill="both", expand=True)
        ttk.Label(
            frame,
            wraplength=660,
            justify="left",
            text=(
                "Сайты Пятёрочки и Перекрёстка (X5 Клуб) закрыты защитой от ботов и отвечают «403». "
                "Нажмите «Получить через браузер»: откроется Microsoft Edge или Chrome. Если сайт покажет "
                "проверку — пройдите её в этом окне. Когда страница загрузится, окно закроется само, а Yageryata "
                "запомнит сессию.\n\nЕсли браузер пишет «Проблемы со связью» — сайт блокирует ваш адрес: "
                "отключите VPN/прокси или смените сеть (например, раздачу интернета с телефона)."
            ),
        ).pack(anchor="w")
        for slug, site in SITES.items():
            row = ttk.Frame(frame)
            row.pack(fill="x", pady=(12, 0))
            ttk.Label(row, text=site.chain, width=12, font=("Segoe UI", 10, "bold")).pack(side="left")
            var = tk.StringVar(value=self._access_text(slug))
            self._access_status[slug] = var
            ttk.Label(row, textvariable=var, width=30).pack(side="left")
            ttk.Button(
                row, text="Получить через браузер", command=lambda s=slug: self._start_login(s)
            ).pack(side="left")
        ttk.Separator(frame).pack(fill="x", pady=14)
        ttk.Label(
            frame, wraplength=660, justify="left",
            text=(
                "Вручную: откройте сайт в обычном браузере, нажмите F12 → вкладка «Network» → обновите страницу → "
                "щёлкните любой запрос к API → в «Request Headers» скопируйте значение Cookie и вставьте ниже."
            ),
        ).pack(anchor="w")
        manual = ttk.Frame(frame)
        manual.pack(fill="x", pady=(8, 0))
        chain_var = tk.StringVar(value=SITES["pyaterochka"].chain)
        ttk.Combobox(
            manual, textvariable=chain_var, values=[s.chain for s in SITES.values()], state="readonly", width=12
        ).pack(side="left")
        cookie_var = tk.StringVar()
        ttk.Entry(manual, textvariable=cookie_var, width=40).pack(side="left", padx=8)

        def save_manual() -> None:
            cookies = parse_cookie_header(cookie_var.get())
            if not cookies:
                messagebox.showinfo(APP_NAME, "Вставьте строку Cookie (например: a=1; b=2).", parent=win)
                return
            slug = next(s.slug for s in SITES.values() if s.chain == chain_var.get())
            save_session(slug, cookies)
            cookie_var.set("")
            self._reset_parsers()
            self._access_status[slug].set(self._access_text(slug))
            self.status_var.set(f"{chain_var.get()}: cookie сохранены.")

        ttk.Button(manual, text="Вставить cookie", command=save_manual).pack(side="left")
        ttk.Button(frame, text="Закрыть", command=win.destroy).pack(anchor="e", pady=(16, 0))

    def _reset_parsers(self) -> None:
        self._parsers.clear()
        self._store_cache.clear()

    def _start_login(self, slug: str) -> None:
        if self._login_busy:
            messagebox.showinfo(APP_NAME, "Браузер уже открыт — завершите проверку в его окне.")
            return
        self._login_busy = True
        self.status_var.set(f"{SITES[slug].chain}: открываю браузер, пройдите проверку, если она появится…")

        def worker() -> None:
            try:
                capture_session(slug, log=lambda m: self._queue.put(("login", (slug, None, m))))
                self._queue.put(("login", (slug, True, "")))
            except BrowserLoginError as exc:
                self._queue.put(("login", (slug, False, str(exc))))
            except Exception as exc:  # noqa: BLE001
                self._queue.put(("login", (slug, False, f"{exc.__class__.__name__}: {exc}")))

        threading.Thread(target=worker, daemon=True).start()

    def _on_login_done(self, slug: str, ok: bool | None, message: str) -> None:
        if ok is None:  # промежуточное сообщение
            self.status_var.set(message)
            return
        self._login_busy = False
        if slug in self._access_status:
            try:
                self._access_status[slug].set(self._access_text(slug))
            except tk.TclError:
                pass  # окно доступа уже закрыто
        if ok:
            self._reset_parsers()
            self.status_var.set(f"{SITES[slug].chain}: доступ получен. Повторите поиск.")
        else:
            self.status_var.set(f"{SITES[slug].chain}: доступ не получен.")
            messagebox.showwarning(APP_NAME, message)

    def _on_close(self) -> None:
        self.storage.close()
        self.destroy()


def run(**kwargs: Any) -> None:
    App(**kwargs).mainloop()
