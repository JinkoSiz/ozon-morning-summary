"""A vs B on the same tables (README, «Почему считает код, а не модель»).

A: code finds the problems, the model only words them (the real pipeline: summary/report.py).
B: the model gets the whole table and the same rules in words (prompts/raw_csv.md) and does everything itself.

Both are compared with the rules: problems found and missed (B), numbers in the text that are not in the data,
goods skipped or invented, price and time of a call.

Run: LLM_API_KEY=... python -m experiments.compare_ab [A|B]   (both by default; results/ keeps the last runs)"""
from __future__ import annotations

import json
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from summary import check, llm, report, rules
from summary.load import load

ROOT = Path(__file__).resolve().parent.parent
OUT = Path(__file__).resolve().parent / "results"
HAIKU, SONNET = "anthropic/claude-haiku-5.5", "anthropic/claude-sonnet-5.5"
SETS = {"small": ROOT / "data" / "sales.csv", "big": ROOT / "data" / "big" / "sales.csv"}
PLAN = [("small", "A", HAIKU, 5), ("small", "B", HAIKU, 5), ("small", "B", SONNET, 3),
        ("big", "A", HAIKU, 3), ("big", "B", HAIKU, 3), ("big", "B", SONNET, 2)]

ITEM_B = {"type": "object", "additionalProperties": False, "required": ["sku", "signals", "problem", "action"],
          "properties": {"sku": {"type": "string"},
                         "signals": {"type": "array", "items": {"type": "string", "enum": list(rules.SIGNALS)}},
                         "problem": {"type": "string"}, "action": {"type": "string"}}}
SCHEMA_B = {"type": "object", "additionalProperties": False, "required": ["items"],
            "properties": {"items": {"type": "array", "items": ITEM_B}}}


def num(v: float) -> str:
    return str(int(v)) if v == int(v) else str(v)


def plain_csv(t) -> str:
    """The table as B is told it looks (prompts/raw_csv.md), whatever the file's own headers."""
    lines = ["sales.csv:", "date,sku,orders,revenue,ads,stock"]
    for d in sorted({r["date"] for rs in t.days.values() for r in rs}):
        for sku, rs in t.days.items():
            for r in rs:
                if r["date"] == d:
                    lines.append(",".join([d.isoformat(), sku] + [num(r[k]) for k in ("orders", "revenue", "ads",
                                                                                      "stock")]))
    lines += ["", "products.csv:", "sku,name,cost,commission"]
    lines += [f'{s},{p["name"]},{num(p["cost"])},{num(p["commission"])}' for s, p in t.products.items()]
    return "\n".join(lines) + "\n"


def score(items: list[dict], goods: list[dict], variant: str) -> dict:
    by = {g["sku"]: g for g in goods}
    skus = list(by)
    truth = {(g["sku"], s) for g in goods for s in g["signals"]}
    flagged = {g["sku"] for g in goods if g["signals"]}
    got = [i["sku"] for i in items]
    r = {"missed_sku": sorted(flagged - set(got)), "extra_sku": sorted(set(got) - flagged),
         "bad_numbers": {}, "numbers_checked": 0}
    if variant == "B":
        found = {(i["sku"], s) for i in items for s in i["signals"]}
        r |= {"missed": sorted(truth - found), "false": sorted(found - truth), "tp": len(truth & found),
              "truth": len(truth)}
    for i in items:
        if i["sku"] not in by:
            continue
        r["numbers_checked"] += len(check.numbers(i["problem"], skus))
        bad = check.errors(i["problem"], check.allowed(by[i["sku"]]), skus)
        if bad:
            r["bad_numbers"][i["sku"]] = bad
    return r


def run_one(job):
    data, variant, model, n = job
    t = load(SETS[data])
    goods = rules.analyse(t)
    rec = {"data": data, "variant": variant, "model": model, "n": n}
    try:
        if variant == "A":
            ans, usage = llm.ask(report.PROMPT.read_text(encoding="utf-8"), report.model_input(t.last, goods),
                                 report.SCHEMA, model=model)
        else:
            ans, usage = llm.ask((ROOT / "prompts/raw_csv.md").read_text(encoding="utf-8"), plain_csv(t), SCHEMA_B,
                                 model=model, timeout=240, max_tokens=24000, extra={"reasoning": {"effort": "medium"}})
        rec |= {"usage": usage, "answer": ans}
    except llm.LLMError as e:
        rec["error"] = str(e)
    print(data, variant, model, n, rec.get("error") or f'{rec["usage"]["seconds"]} s', flush=True)
    return rec


def table(recs: list[dict]) -> str:
    goods = {k: rules.analyse(load(p)) for k, p in SETS.items()}
    out = ["| данные | вариант | модель | запусков | нашёл проблем | ложных | цифры не из данных | пропустил / "
           "добавил товаров | цена запуска | время |", "|---|---|---|---|---|---|---|---|---|---|"]
    notes = []
    groups: dict[tuple, list] = {}
    for r in recs:
        groups.setdefault((r["data"], r["variant"], r["model"]), []).append(r)
    for (data, variant, model), rs in sorted(groups.items(), key=lambda kv: (kv[0][0] != "small", kv[0][1:])):
        ok = [r for r in rs if "error" not in r]
        sc = [score(r["answer"]["items"], goods[data], variant) for r in ok]
        if not ok:
            continue
        mean = lambda xs: sum(xs) / len(xs)
        found = f'{mean([s["tp"] for s in sc]):.1f} из {sc[0]["truth"]}' if variant == "B" else "все (код)"
        false = f'{mean([len(s["false"]) for s in sc]):.1f}' if variant == "B" else "0 (код)"
        bad = sum(len(v) for s in sc for v in s["bad_numbers"].values())
        out.append(f'| {data} | {variant} | {model.split("/")[1]} | {len(ok)}/{len(rs)} | {found} | {false} '
                   f'| {bad} из {sum(s["numbers_checked"] for s in sc)} '
                   f'| {mean([len(s["missed_sku"]) for s in sc]):.1f} / {mean([len(s["extra_sku"]) for s in sc]):.1f} '
                   f'| {mean([r["usage"]["cost_usd"] or 0 for r in ok]) * 100:.2f}¢ '
                   f'| {mean([r["usage"]["seconds"] for r in ok]):.0f} с |')
        if variant == "B":
            m = Counter(f"{a} {b}" for s in sc for a, b in s["missed"])
            if m:
                notes.append(f'- {data}, B, {model.split("/")[1]}: пропустил {dict(m)} (сколько запусков из {len(ok)})')
        for s, r in zip(sc, ok):
            for sku, nums in s["bad_numbers"].items():
                text = next(i["problem"] for i in r["answer"]["items"] if i["sku"] == sku)
                notes.append(f'- {data}, {variant}, {model.split("/")[1]} #{r["n"]}, {sku}: {nums} — «{text}»')
    return "\n".join(out + ["", "Отмеченные проверкой цифры. Каждую смотрел руками: в запусках 26.12 все оказались верными "
                       "(округления «больше 200 дней», диапазоны «43–46 тыс.», «падение больше 50%»).", ""] + notes)


def main():
    only = sys.argv[1] if len(sys.argv) > 1 else None
    OUT.mkdir(exist_ok=True)
    keep = []
    if only:   # rerun one variant, keep the other's last runs
        for f in OUT.glob("runs-*.json"):
            if f.stem != f"runs-{only.lower()}":
                keep += json.loads(f.read_text(encoding="utf-8"))
    jobs = [(d, v, m, i) for d, v, m, k in PLAN if not only or v == only for i in range(1, k + 1)]
    with ThreadPoolExecutor(4) as pool:
        recs = list(pool.map(run_one, jobs))
    for v in {r["variant"] for r in recs}:
        (OUT / f"runs-{v.lower()}.json").write_text(
            json.dumps([r for r in recs if r["variant"] == v], ensure_ascii=False, indent=1), encoding="utf-8")
    text = table(keep + recs)
    (OUT / "report.md").write_text(text + "\n", encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
