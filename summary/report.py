"""From the facts to the Telegram text.

The model only words what the code found. Its text is checked: a good the model skipped, one it added or
a number that is not in the facts → that good gets the plain text written by code instead. The list of goods
and every number always come from the code."""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from . import check, llm, rules
from .load import Table

PROMPT = Path(__file__).resolve().parent.parent / "prompts" / "summary.md"
ICON = {"out_of_stock": "⛔", "ads_loss": "🔴", "low_stock": "🟠", "sales_drop": "🟡", "high_drr": "🟡",
        "overstock": "⚪"}
FOR_MODEL = ["sku", "name", "signals", "orders", "orders_before_avg", "orders_change_pct", "revenue", "ads",
             "drr_pct", "margin", "profit_after_ads", "stock", "days_left", "order_qty", "price_change_pct",
             "ads_change_pct"]
SCHEMA = {"type": "object", "additionalProperties": False, "required": ["headline", "items"], "properties": {
    "headline": {"type": "string"},
    "items": {"type": "array", "items": {
        "type": "object", "additionalProperties": False, "required": ["sku", "problem", "action"],
        "properties": {"sku": {"type": "string"}, "problem": {"type": "string"}, "action": {"type": "string"}}}}}}


def model_input(day: date, goods: list[dict]) -> str:
    flagged = []
    for g in goods:
        if not g["signals"]:
            continue
        f = {k: g[k] for k in FOR_MODEL if g.get(k) is not None}
        if not {"out_of_stock", "low_stock"} & set(g["signals"]):
            f.pop("order_qty", None)
        f["daily"] = [{"date": f'{d["date"]:%d.%m}', **{k: d[k] for k in ("orders", "revenue", "ads", "stock")
                                                       if d[k] is not None}} for d in g["daily"]]
        flagged.append(f)
    return json.dumps({"date": f"{day:%d.%m.%Y}", "goods_total": len(goods), "goods": flagged},
                      ensure_ascii=False)


def n(x) -> str:
    """12 197 / 2,1 / 40: numbers the Russian way."""
    return f"{x:,.0f}".replace(",", " ") if abs(x) >= 1000 else f"{x:g}".replace(".", ",")


def goods_word(k: int) -> str:
    if k % 10 == 1 and k % 100 != 11:
        return "товар"
    return "товара" if 2 <= k % 10 <= 4 and not 12 <= k % 100 <= 14 else "товаров"


def plain(g: dict) -> dict:
    """The text without a model: one clause per signal."""
    s, prob, act = g["signals"], [], []
    if "out_of_stock" in s:
        prob.append(f'закончился: за последний день заказов {g["orders_last"]} вместо ~{n(g["orders_before_avg"])}')
        act.append(f'заказать {g["order_qty"]} шт. (на 14 дней)' + (", остановить рекламу до поставки" if g["ads"] else ""))
    if "low_stock" in s:
        prob.append(f'остатка {g["stock"]} шт. хватит на {n(g["days_left"])} дн.')
        act.append(f'заказать {g["order_qty"]} шт. (на 14 дней)')
    if "ads_loss" in s:
        prob.append(f'реклама {n(g["ads"])} ₽ больше маржи {n(g["margin"])} ₽, товар в минусе на '
                    f'{n(-g["profit_after_ads"])} ₽ за {g["days"]} дн.')
        act.append("снизить ставки или отключить кампанию")
    if "high_drr" in s:
        prob.append(f'реклама {n(g["drr_pct"])}% выручки (порог 15%)')
        act.append("снизить ставки, убрать запросы без заказов")
    if "sales_drop" in s and "out_of_stock" not in s:
        prob.append(f'заказы упали до {g["orders_last"]} с ~{n(g["orders_before_avg"])} в день')
        act.append("проверить цену, карточку, отзывы и конкурентов")
    if "overstock" in s:
        prob.append(f'остатка {g["stock"]} шт. хватит на {n(g["days_left"])} дн.' if g["days_left"]
                    else f'остаток {g["stock"]} шт., продаж нет')
        act.append("не заказывать, поставить скидку или акцию")
    cap = lambda xs: "; ".join(xs)[:1].upper() + "; ".join(xs)[1:]
    dot = lambda x: x if x.endswith(".") else x + "."
    return {"sku": g["sku"], "problem": dot(cap(prob)), "action": dot(cap(act))}


def plain_headline(flagged: list[dict]) -> str:
    top = flagged[0]
    return f'Срочнее всего: {top["sku"]} — {rules.SIGNALS[top["signals"][0]]}.'


def verify(answer: dict, goods: list[dict]) -> tuple[list[dict], str, list[str]]:
    """Take what passes the check from the model, write the rest by code. Returns (items, headline, notes)."""
    flagged = [g for g in goods if g["signals"]]
    skus = [g["sku"] for g in goods]
    got = {i["sku"]: i for i in answer.get("items", []) if isinstance(i, dict) and "sku" in i}
    items, notes = [], []
    for g in flagged:
        i = got.get(g["sku"])
        if i is None:
            notes.append(f'{g["sku"]}: модель пропустила товар')
            items.append(plain(g))
            continue
        bad = check.errors(i.get("problem", ""), check.allowed(g), skus)
        if bad:
            notes.append(f'{g["sku"]}: в тексте модели цифры не из данных {bad}')
            items.append(plain(g))
        else:
            items.append({"sku": g["sku"], "problem": i["problem"].strip(), "action": i.get("action", "").strip()})
    extra = sorted(set(got) - {g["sku"] for g in flagged})
    if extra:
        notes.append(f"модель добавила товары без сигналов, убрал: {', '.join(extra)}")
    headline = (answer.get("headline") or "").strip()
    vals = set().union(*(check.allowed(g) for g in flagged))
    if not headline or check.errors(headline, vals, skus):
        if headline:
            notes.append(f"в заголовке модели цифры не из данных: {headline!r}")
        headline = plain_headline(flagged)
    return items, headline, notes


def render(t: Table, goods: list[dict], items: list[dict], headline: str, footer: list[str]) -> str:
    by = {g["sku"]: g for g in goods}
    ok = len(goods) - len(items)
    lines = [f"Сводка на {t.last:%d.%m}: требуют внимания {len(items)} из {len(goods)} {goods_word(len(goods))}",
             headline, ""]
    for i in items:
        g = by[i["sku"]]
        lines += [f'{ICON[g["signals"][0]]} {g["sku"]} {g["name"]}'.rstrip(), i["problem"], f'→ {i["action"]}', ""]
    if ok:
        lines.append(f"Остальные {ok} {goods_word(ok)} в норме.")
    lines += [f"⚠ {w}" for w in footer]
    return "\n".join(lines).strip()


def build(t: Table, use_llm: bool = True) -> tuple[str, dict]:
    """The text to send and a record of the run (what the model got, answered and what the check did)."""
    goods = rules.analyse(t)
    flagged = [g for g in goods if g["signals"]]
    run = {"date": t.last.isoformat(), "goods": len(goods), "flagged": [g["sku"] for g in flagged],
           "warnings": t.warnings}
    footer = list(t.warnings)
    if not flagged:
        return render(t, goods, [], "Всё спокойно: сигналов нет.", footer), run
    items, headline = [plain(g) for g in flagged], plain_headline(flagged)
    if use_llm:
        user = model_input(t.last, goods)
        run["model_input"] = json.loads(user)
        try:
            answer, usage = llm.ask(PROMPT.read_text(encoding="utf-8"), user, SCHEMA)
            items, headline, notes = verify(answer, goods)
            run |= {"model_answer": answer, "usage": usage, "check": notes}
            if notes:
                footer.append(f"текст по {len(notes)} товарам написан без модели: не прошёл проверку")
        except llm.LLMError as e:
            run["model_error"] = str(e)
            footer.append(f"текст написан без модели: {e}")
    return render(t, goods, items, headline, footer), run
