"""Signals from the sales table. Plain arithmetic, no model: these numbers have to be right.

A day with an empty cell is left out only of what needs that cell (an empty «ads» on Tuesday does not
change Tuesday's orders)."""
from __future__ import annotations

import math

from .load import Table

# the rules' numbers, in one place (README, «Правила»)
DRR_MAX = 15.0          # ads above 15% of revenue
DAYS_LOW = 7            # stock for fewer than 7 days of sales
DAYS_OVER = 60          # stock for more than 60 days: money frozen in goods
DROP = 30.0             # last day's orders 30%+ below the days before
DROP_MIN_ORDERS = 5     # ...only if the days before had 5+ orders a day, below that it is noise
COVER_DAYS = 14         # «закажите N шт.» = enough for 14 days

# in the order of urgency: the summary lists goods by their most urgent signal
SIGNALS = {
    "out_of_stock": "закончился",
    "ads_loss": "реклама съедает всю маржу",
    "low_stock": "заканчивается",
    "sales_drop": "просели заказы",
    "high_drr": "дорогая реклама",
    "overstock": "залежался",
}


def avg(xs: list[float]) -> float | None:
    return sum(xs) / len(xs) if xs else None


def r1(x):
    return None if x is None else round(x, 1)


def facts(sku: str, rows: list[dict], card: dict | None) -> dict:
    orders = [r["orders"] for r in rows]
    known = [o for o in orders if o is not None]
    last, before = rows[-1], [r for r in rows[:-1] if r["orders"] is not None]
    before_avg = avg([r["orders"] for r in before])
    orders_avg = avg(known)

    with_rev = [r for r in rows if r["revenue"] is not None and r["ads"] is not None]
    revenue, ads = sum(r["revenue"] for r in with_rev), sum(r["ads"] for r in with_rev)
    margin = profit = None
    if card and card.get("cost") is not None and card.get("commission") is not None:
        full = [r for r in with_rev if r["orders"] is not None]
        m = sum(r["revenue"] * (1 - card["commission"] / 100) - r["orders"] * card["cost"] for r in full)
        margin, profit = m, m - sum(r["ads"] for r in full)

    stock = last["stock"]
    days_left = stock / orders_avg if stock is not None and orders_avg else None
    price = lambda rs: (sum(r["revenue"] for r in rs) / sum(r["orders"] for r in rs)
                        if rs and all(r["revenue"] is not None for r in rs) and sum(r["orders"] for r in rs) else None)
    p_last, p_before = price([last] if last["orders"] else []), price(before)
    ads_before = avg([r["ads"] for r in rows[:-1] if r["ads"] is not None])

    f = {
        "sku": sku, "name": (card or {}).get("name") or "", "days": len(rows),
        "orders": [None if o is None else int(o) for o in orders],
        "orders_last": None if last["orders"] is None else int(last["orders"]),
        "orders_avg": r1(orders_avg), "orders_before_avg": r1(before_avg),
        "orders_change_pct": (round((last["orders"] / before_avg - 1) * 100)
                              if before_avg and last["orders"] is not None else None),
        "revenue": round(revenue) if with_rev else None, "ads": round(ads) if with_rev else None,
        "drr_pct": r1(ads / revenue * 100) if revenue else None,
        "margin": None if margin is None else round(margin),
        "profit_after_ads": None if profit is None else round(profit),
        "stock": None if stock is None else int(stock), "days_left": r1(days_left),
        "order_qty": max(0, math.ceil(orders_avg * COVER_DAYS - stock)) if stock is not None and orders_avg else None,
        "price_change_pct": round((p_last / p_before - 1) * 100) if p_last and p_before else None,
        "ads_change_pct": (round((last["ads"] / ads_before - 1) * 100)
                           if ads_before and last["ads"] is not None else None),
        "cost": (card or {}).get("cost"), "commission": (card or {}).get("commission"),
        "daily": [{k: (r[k] if k == "date" else r[k]) for k in ("date", "orders", "revenue", "ads", "stock")}
                  for r in rows],
    }
    f["signals"] = signals(f, before_avg)
    return f


def signals(f: dict, before_avg: float | None) -> list[str]:
    s = []
    if f["stock"] == 0 and f["orders_avg"]:
        s.append("out_of_stock")
    elif f["days_left"] is not None and f["days_left"] < DAYS_LOW:
        s.append("low_stock")
    if f["profit_after_ads"] is not None and f["profit_after_ads"] < 0:
        s.append("ads_loss")
    elif f["drr_pct"] is not None and f["drr_pct"] > DRR_MAX:
        s.append("high_drr")
    if (before_avg is not None and before_avg >= DROP_MIN_ORDERS and f["orders_last"] is not None
            and f["orders_last"] < before_avg * (1 - DROP / 100)):
        s.append("sales_drop")
    if f["stock"] and (f["days_left"] is None or f["days_left"] > DAYS_OVER):
        s.append("overstock")
    order = list(SIGNALS)
    return sorted(s, key=order.index)


def analyse(t: Table) -> list[dict]:
    """Facts for every good, the goods with signals first, the most urgent on top."""
    goods = [facts(sku, rows, t.products.get(sku)) for sku, rows in t.days.items()]
    order = list(SIGNALS)
    return sorted(goods, key=lambda g: (order.index(g["signals"][0]) if g["signals"] else len(order),
                                        -(g["revenue"] or 0)))


if __name__ == "__main__":
    import sys
    from pathlib import Path

    from .load import load
    t = load(Path(sys.argv[1]))
    print("date", t.last, "warnings", t.warnings)
    for g in analyse(t):
        print(f'{g["sku"]:10} {",".join(g["signals"]) or "-":28} drr={g["drr_pct"]} days={g["days_left"]} '
              f'chg={g["orders_change_pct"]} profit={g["profit_after_ads"]} ads_chg={g["ads_change_pct"]}')
