"""Reading the tables.

Exports differ: column names, «;» or «,», Windows or UTF-8, «31 500,50 ₽», 21.12 or 2026-12-21. The loader
understands the usual spellings. What it cannot read safely it reports instead of guessing: a wrong
summary is worse than none."""
from __future__ import annotations

import csv
import io
import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path

# field -> header spellings after norm(); the first field that matches a header wins
SALES = {
    "date": ["date", "дата", "день"],
    "sku": ["sku", "артикул", "артикул продавца", "offer id", "offer_id", "код товара"],
    "revenue": ["revenue", "выручка", "сумма заказов", "заказано на сумму", "сумма"],
    "orders": ["orders", "заказы", "заказов", "заказано", "заказано товаров", "количество заказов",
               "кол-во заказов", "заказы шт"],
    "ads": ["ads", "ad spend", "реклама", "расход на рекламу", "расходы на рекламу", "рекламные расходы",
            "продвижение", "расходы на продвижение"],
    "stock": ["stock", "остаток", "остатки", "остаток на складе", "остаток на конец дня", "доступно к продаже"],
}
PRODUCTS = {
    "sku": SALES["sku"],
    "name": ["name", "название", "наименование", "товар"],
    "cost": ["cost", "себестоимость", "закупочная цена", "закупка"],
    "commission": ["commission", "комиссия", "комиссия маркетплейса"],
}
WORDS = {"date": "дата", "sku": "артикул", "revenue": "выручка", "orders": "заказы", "ads": "реклама",
         "stock": "остаток", "name": "название", "cost": "себестоимость", "commission": "комиссия"}
REQUIRED = {"date", "sku", "orders"}
INTEGER = {"orders", "stock"}


class TableError(Exception):
    """The table cannot be read safely."""

    def __init__(self, problems: list[str]):
        super().__init__("; ".join(problems))
        self.problems = problems


@dataclass
class Table:
    days: dict[str, list[dict]]           # sku -> rows sorted by date: date, orders, revenue, ads, stock (None = empty)
    products: dict[str, dict]             # sku -> name, cost, commission
    columns: set[str]                     # which sales fields the file has
    last: date
    warnings: list[str] = field(default_factory=list)


def norm(header: str) -> str:
    h = header.strip().lower().replace("ё", "е")
    h = re.sub(r"\(.*?\)", " ", h)
    h = re.sub(r"[,:;]|₽|\bруб\b\.?|\brub\b|\bшт\b\.?|%", " ", h)
    return re.sub(r"\s+", " ", h).strip()


def read_rows(path: Path) -> tuple[list[str], list[list[str]]]:
    raw = path.read_bytes()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp1251")
    first = text.split("\n", 1)[0]
    sep = max([";", "\t", ","], key=first.count) if first else ","
    rows = [r for r in csv.reader(io.StringIO(text), delimiter=sep) if any(c.strip() for c in r)]
    if not rows:
        raise TableError([f"{path.name}: файл пустой"])
    return rows[0], rows[1:]


def map_columns(header: list[str], spellings: dict[str, list[str]], file: str) -> tuple[dict[str, int], list[str]]:
    cols: dict[str, int] = {}
    unused = []
    for i, h in enumerate(header):
        n = norm(h)
        f = next((f for f, names in spellings.items() if n in names), None)
        if f is None:
            unused.append(h.strip())
        elif f in cols:
            raise TableError([f"{file}: две колонки похожи на «{WORDS[f]}»: «{header[cols[f]].strip()}» и «{h.strip()}»"])
        else:
            cols[f] = i
    return cols, unused


def number(s: str) -> float | None:
    s = re.sub(r"[\s\u00a0\u202f]", "", s)
    s = re.sub(r"(₽|руб\.?|rub|шт\.?|%)$", "", s, flags=re.I)
    if s in ("", "-", "—", "–"):
        return None
    if "," in s and "." in s:      # 1,234.50
        s = s.replace(",", "")
    return float(s.replace(",", "."))


def day(s: str, today: date) -> date:
    s = s.strip().split(" ")[0].split("T")[0]
    for fmt in ("%Y-%m-%d", "%d.%m.%Y", "%d.%m.%y", "%d/%m/%Y"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            pass
    m = re.fullmatch(r"(\d{1,2})\.(\d{1,2})", s)
    if m:  # 21.12 without a year: this year, unless that is in the future
        d = date(today.year, int(m[2]), int(m[1]))
        return d if d <= today + timedelta(days=1) else d.replace(year=d.year - 1)
    raise ValueError(s)


def load_sales(path: Path, today: date | None = None) -> Table:
    today = today or date.today()
    header, rows = read_rows(path)
    cols, unused = map_columns(header, SALES, path.name)
    missing = REQUIRED - set(cols)
    if missing:
        raise TableError([f"{path.name}: нет колонки «{WORDS[f]}» (есть: {', '.join(h.strip() for h in header)})"
                          for f in sorted(missing)])
    problems, warnings = [], []
    if unused:
        warnings.append(f"не использованы колонки: {', '.join(unused)}")
    for f in ("revenue", "ads", "stock"):
        if f not in cols:
            warnings.append(f"нет колонки «{WORDS[f]}»: {OFF[f]}")
    by: dict[tuple[str, date], dict] = {}
    dup = set()
    for line, r in enumerate(rows, start=2):
        get = lambda f: r[cols[f]].strip() if cols[f] < len(r) else ""
        sku = get("sku")
        if not sku:
            problems.append(f"строка {line}: нет артикула")
            continue
        try:
            d = day(get("date"), today)
        except ValueError:
            problems.append(f"строка {line}: не понял дату «{get('date')}»")
            continue
        rec = {"date": d}
        for f in ("orders", "revenue", "ads", "stock"):
            if f not in cols:
                rec[f] = None
                continue
            try:
                v = number(get(f))
            except ValueError:
                problems.append(f"строка {line}: «{WORDS[f]}» не число: «{get(f)}»")
                continue
            if v is None:
                warnings.append(f"{sku} {d:%d.%m}: пустая ячейка «{WORDS[f]}», этот день для неё не учитывал")
            elif v < 0:
                problems.append(f"строка {line}: «{WORDS[f]}» меньше нуля: {get(f)}")
            elif f in INTEGER and v != int(v):
                problems.append(f"строка {line}: «{WORDS[f]}» дробное ({get(f)}) — та ли это колонка?")
            rec[f] = v
        key = (sku, d)
        if key in by:  # e.g. one row per warehouse: add them up
            dup.add(sku)
            for f in ("orders", "revenue", "ads", "stock"):
                if rec.get(f) is not None:
                    by[key][f] = (by[key][f] or 0) + rec[f]
        else:
            by[key] = rec
        if len(problems) >= 8:
            break
    if problems:
        raise TableError(problems)
    if dup:
        warnings.append(f"по {', '.join(sorted(dup))} несколько строк на один день, сложил их")
    days: dict[str, list[dict]] = defaultdict(list)
    for (sku, _), rec in sorted(by.items(), key=lambda kv: kv[0][1]):
        days[sku].append(rec)
    last = max(k[1] for k in by)
    stale = sorted(s for s, rs in days.items() if rs[-1]["date"] != last)
    if stale:
        warnings.append(f"нет данных за {last:%d.%m}: {', '.join(stale)}")
    sanity(days)
    return Table(dict(days), {}, set(cols), last, warnings)


OFF = {"revenue": "доля рекламы и маржа не считались", "ads": "сигналы по рекламе не считались",
       "stock": "сигналы по остаткам не считались"}


def sanity(days: dict[str, list[dict]]) -> None:
    """Columns that are valid numbers but obviously mixed up."""
    rows = [r for rs in days.values() for r in rs]
    paired = [r for r in rows if r["revenue"] and r["ads"] is not None]
    if paired and sum(r["ads"] > r["revenue"] for r in paired) > len(paired) / 2:
        raise TableError([f"реклама больше выручки в {sum(r['ads'] > r['revenue'] for r in paired)} строках из "
                          f"{len(paired)} — похоже, перепутаны колонки выручки и рекламы"])
    priced = [r for r in rows if r["orders"] and r["revenue"]]
    if priced and sum(r["revenue"] < r["orders"] for r in priced) > len(priced) / 2:
        raise TableError(["выручка меньше числа заказов почти везде (цена меньше рубля) — похоже, перепутаны "
                          "колонки заказов и выручки"])


def load_products(path: Path, table: Table) -> None:
    """Add the product card (name, cost, commission) to the table; a missing file is not an error."""
    if not path.exists():
        table.warnings.append("нет справочника товаров (products.csv): маржа не считалась")
        return
    header, rows = read_rows(path)
    cols, _ = map_columns(header, PRODUCTS, path.name)
    if "sku" not in cols:
        raise TableError([f"{path.name}: нет колонки «артикул»"])
    for f in ("cost", "commission"):
        if f not in cols:
            table.warnings.append(f"в {path.name} нет колонки «{WORDS[f]}»: маржа не считалась")
    problems = []
    for line, r in enumerate(rows, start=2):
        get = lambda f: r[cols[f]].strip() if f in cols and cols[f] < len(r) else ""
        p = {"name": get("name")}
        for f in ("cost", "commission"):
            try:
                p[f] = number(get(f))
            except ValueError:
                problems.append(f"{path.name}, строка {line}: «{WORDS[f]}» не число: «{get(f)}»")
        if p.get("commission") is not None and 0 < p["commission"] < 1:   # 0.2 means 20%
            p["commission"] *= 100
        table.products[get("sku")] = p
    if problems:
        raise TableError(problems)
    no_card = sorted(s for s in table.days if s not in table.products)
    if no_card and {"cost", "commission"} <= set(cols):
        table.warnings.append(f"нет в справочнике: {', '.join(no_card)} — маржа по ним не считалась")


def load(sales: Path, products: Path | None = None, today: date | None = None) -> Table:
    t = load_sales(sales, today)
    load_products(products or sales.with_name("products.csv"), t)
    return t
