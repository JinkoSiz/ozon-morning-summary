"""python -m summary [sales.csv] [--products products.csv] [--dry] [--no-llm]"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

from . import report, telegram
from .env import load_env
from .load import TableError, load

OUT = Path("out")


def main() -> int:
    p = argparse.ArgumentParser(prog="python -m summary", description="Утренняя сводка по таблице продаж → Telegram")
    p.add_argument("sales", nargs="?", default="data/sales.csv", help="таблица продаж (по умолчанию data/sales.csv)")
    p.add_argument("--products", help="справочник товаров (по умолчанию products.csv рядом с таблицей)")
    p.add_argument("--dry", action="store_true", help="напечатать сводку, в Telegram не отправлять")
    p.add_argument("--no-llm", action="store_true", help="без модели: текст пишет код")
    a = p.parse_args()
    load_env()

    try:
        table = load(Path(a.sales), Path(a.products) if a.products else None)
    except (TableError, OSError) as e:
        problems = e.problems if isinstance(e, TableError) else [str(e)]
        text = "Сводка не собрана: не смог прочитать таблицу.\n" + "\n".join(f"• {x}" for x in problems)
        return deliver(text, a.dry) or 1
    text, run = report.build(table, use_llm=not a.no_llm)
    OUT.mkdir(exist_ok=True)
    name = OUT / f"{table.last}_{datetime.now():%H%M%S}.json"
    name.write_text(json.dumps(run | {"text": text}, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    print(f"запуск сохранён в {name}", file=sys.stderr)
    return deliver(text, a.dry)


def deliver(text: str, dry: bool) -> int:
    if dry:
        print(text)
        return 0
    try:
        telegram.send(text)
    except (RuntimeError, OSError) as e:
        print(text, f"\nНе отправил в Telegram: {e}", sep="\n", file=sys.stderr)
        return 2
    print("отправлено в Telegram", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
