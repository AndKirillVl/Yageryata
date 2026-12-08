"""Точка входа: python main.py [--demo] [--city Пенза] [--query молоко] [--check] [--login pyaterochka]"""

from __future__ import annotations

import argparse
import logging
import sys

from yageryata import APP_NAME, __version__
from yageryata.config import CITIES, DATA_DIR, load_settings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=f"{APP_NAME} v{__version__}")
    parser.add_argument("--demo", action="store_true", help="демо-режим (вымышленные цены, без интернета)")
    parser.add_argument("--city", help="город Пензенской области, например «Пенза»")
    parser.add_argument("--query", help="сразу выполнить поиск этого товара")
    parser.add_argument("--check", action="store_true", help="проверить доступ к сайтам и вывести причину ошибок 403")
    parser.add_argument(
        "--login", choices=("pyaterochka", "perekrestok"), help="получить сессию сайта через браузер"
    )
    args = parser.parse_args(argv)

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        filename=DATA_DIR / "yageryata.log",
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        encoding="utf-8",
    )

    if args.login:
        from yageryata.browser_login import BrowserLoginError, capture_session

        try:
            capture_session(args.login)
        except BrowserLoginError as exc:
            print(f"Ошибка: {exc}", file=sys.stderr)
            return 1
        return 0
    if args.check:
        from yageryata.diagnose import run_check

        city = args.city if args.city in CITIES else "Пенза"
        return 0 if run_check(load_settings(), city) else 1

    try:
        from yageryata.gui import run
    except ImportError as exc:  # на Linux tkinter ставится отдельно
        print(f"Не удалось запустить окно (нужен tkinter): {exc}", file=sys.stderr)
        return 1
    run(demo=True if args.demo else None, city=args.city, query=args.query)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
