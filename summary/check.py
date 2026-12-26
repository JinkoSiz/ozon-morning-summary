"""Does the model's text say only what the numbers say?

Every number in «what is wrong» must be one of the good's facts (rounding allowed), a figure from its days
or a rule's threshold. Numbers in «what to do» may be the model's own advice («снизить ставку на 10%»):
those are reported apart and do not fail the text."""
from __future__ import annotations

import re

from . import rules

# 12 345 / 12345 / 12,5 / 7 тыс.; the sign is ignored (the text says «минус 7 тыс.» or «-7 003»)
NUM = re.compile(r"(?<![\w.,])(\d{1,3}(?:[ \u00a0\u202f]\d{3})+|\d+)(?:[.,](\d+))?(\s*тыс)?")
DATE = re.compile(r"\b\d{1,2}\.\d{1,2}(?:\.\d{2,4})?\b|\b\d{4}-\d{2}-\d{2}\b|\b\d{1,2}\s+(?:января|февраля|марта|"
                  r"апреля|мая|июня|июля|августа|сентября|октября|ноября|декабря)")
# a rule's threshold may be named only for a good that has that signal («меньше чем на 7 дней»)
THRESHOLDS = {"low_stock": {rules.DAYS_LOW, rules.COVER_DAYS}, "out_of_stock": {rules.COVER_DAYS},
              "high_drr": {rules.DRR_MAX}, "ads_loss": {rules.DRR_MAX}, "overstock": {rules.DAYS_OVER},
              "sales_drop": {rules.DROP, 100 - rules.DROP}}
FACTS = ["days", "orders_last", "orders_avg", "orders_before_avg", "orders_change_pct", "revenue", "ads", "drr_pct",
         "margin", "profit_after_ads", "stock", "days_left", "order_qty", "price_change_pct", "ads_change_pct",
         "cost", "commission"]


def numbers(text: str, skus: list[str]) -> list[float]:
    for s in sorted(skus, key=len, reverse=True):
        text = text.replace(s, " ")
    text = DATE.sub(" ", text)
    out = []
    for m in NUM.finditer(text):
        v = float(re.sub(r"\D", "", m.group(1)) + ("." + m.group(2) if m.group(2) else ""))
        out.append(v * 1000 if m.group(3) else v)
    return out


def allowed(f: dict) -> set[float]:
    """The numbers one may say about this good."""
    vals = set().union(*(THRESHOLDS[s] for s in f.get("signals", [])))
    vals.update(abs(float(f[k])) for k in FACTS if isinstance(f.get(k), (int, float)))
    if f.get("drr_pct") is not None:
        vals.add(100 - f["drr_pct"])
    days = f.get("daily", [])
    for d in days:
        vals.update(abs(float(v)) for k, v in d.items() if k != "date" and v is not None)
        if d.get("orders") and d.get("revenue"):
            vals.add(d["revenue"] / d["orders"])                       # that day's price
    n = sum(o for o in f["orders"] if o)
    if n:
        vals.add(float(n))
        for k in ("ads", "margin", "profit_after_ads", "revenue"):     # per order
            if f.get(k) is not None:
                vals.add(abs(f[k]) / n)
    if days:
        for k in ("ads", "revenue"):                                   # per day
            if f.get(k) is not None:
                vals.add(f[k] / len(days))
    return vals


def matches(n: float, vals: set[float]) -> bool:
    return any(abs(n - v) <= max(0.6, 0.03 * v) for v in vals)


def errors(text: str, vals: set[float], skus: list[str]) -> list[float]:
    return [n for n in numbers(text, skus) if not matches(n, vals)]
