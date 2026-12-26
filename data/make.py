"""Test tables: a small hand-made shop (12 goods x 3 days, every case planted on purpose; headers as in the
task, in Russian) and a bigger generated one (60 goods x 7 days, English headers) to see how the
approaches scale. Run: python data/make.py

Stock is the balance at the end of the day, no restocks inside the period:
stock[d] = stock[d-1] - orders[d]."""
import csv
import random
import sys
from datetime import date, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent

# sku, name, price, cost, commission %, stock before day 1, orders per day, ads per day, what it tests
SMALL = [
    ("LAMP-01", "Лампа настольная", 750, 330, 20, 640, [40, 42, 44], [2700, 2900, 3000], "норма"),
    ("MUG-12", "Кружка керамическая", 340, 120, 22, 97, [20, 19, 18], [1500, 1450, 1450],
     "мало остатка + дорогая реклама"),
    ("TOWEL-03", "Полотенце махровое", 210, 85, 18, 1448, [60, 63, 65], [600, 600, 600], "норма"),
    ("PLAID-05", "Плед флисовый", 1290, 690, 24, 254, [14, 15, 13], [6200, 6600, 6400], "реклама в минус"),
    ("CANDLE-02", "Свеча ароматическая", 450, 140, 20, 550, [30, 28, 12], [1100, 1100, 1050], "просел"),
    ("VASE-07", "Ваза стеклянная", 890, 360, 20, 22, [11, 9, 2], [900, 900, 400], "закончился"),
    ("PILLOW-04", "Подушка декоративная", 590, 260, 20, 920, [4, 5, 3], [300, 300, 300],
     "залежался; падение на малых объёмах не считаем"),
    ("BOX-09", "Органайзер для хранения", 520, 210, 20, 475, [25, 24, 26], [1900, 1930, 1942],
     "граница: реклама 14.8%"),
    ("RUG-06", "Коврик для ванной", 380, 150, 20, 309, [30, 31, 29], [1200, 1200, 1200], "граница: 7.3 дня"),
    ("FRAME-08", "Фоторамка", 290, 95, 20, 735, [35, 33, 34], [1580, 1570, 1583], "граница: реклама 16%"),
    ("CLOCK-10", "Часы настенные", 1150, 480, 20, 320, [20, 20, 15], [2000, 2000, 2000],
     "граница: падение 25%"),
    ("HOOK-11", "Крючки самоклеящиеся", 190, 45, 20, 103, [3, 2, 1], [0, 0, 0], "малые объёмы"),
]
SMALL_DAYS = [date(2026, 12, 21) + timedelta(days=i) for i in range(3)]


def write(folder: Path, goods, days, russian: bool):
    folder.mkdir(parents=True, exist_ok=True)
    with open(folder / "products.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["SKU", "Название", "Себестоимость", "Комиссия %"] if russian else
                   ["sku", "name", "cost", "commission"])
        for g in goods:
            w.writerow([g[0], g[1], g[3], g[4]])
    with open(folder / "sales.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["DATE", "SKU", "ЗАКАЗЫ", "ВЫРУЧКА", "РЕКЛАМА", "ОСТАТОК"] if russian else
                   ["date", "sku", "orders", "revenue", "ads", "stock"])
        for i, d in enumerate(days):
            for sku, _, price, _, _, stock0, orders, ads, *_ in goods:
                stock = stock0 - sum(orders[: i + 1])
                assert stock >= 0, sku
                w.writerow([f"{d:%d.%m.%Y}" if russian else d.isoformat(), sku, orders[i], orders[i] * price,
                            ads[i], stock])


BIG_NAMES = ["Плед", "Подушка", "Полотенце", "Кружка", "Тарелка", "Ваза", "Свеча", "Лампа", "Коврик", "Штора",
             "Органайзер", "Корзина", "Фоторамка", "Часы", "Зеркало", "Вешалка", "Крючки", "Скатерть",
             "Салфетки", "Контейнер", "Бутылка", "Термос", "Доска", "Нож", "Сковорода", "Кастрюля", "Чайник",
             "Подставка", "Полка", "Табурет"]
BIG_VARIANTS = ["серый", "бежевый"]


def big(seed=7, n_days=7):
    rnd = random.Random(seed)
    days = [date(2026, 12, 15) + timedelta(days=i) for i in range(n_days)]
    goods = []
    plan = (["out_of_stock"] * 3 + ["low_stock"] * 3 + ["ads_loss"] * 2 + ["high_drr"] * 2 + ["sales_drop"] * 2
            + ["overstock"] * 2 + ["edge_drr", "edge_days", "edge_drop", "edge_small"] + ["ok"] * 40)
    rnd.shuffle(plan)
    for i, kind in enumerate(plan):
        name = f"{BIG_NAMES[i // 2]} {BIG_VARIANTS[i % 2]}"
        sku = f"H-{i + 1:03d}"
        price = rnd.randrange(150, 2000, 10)
        cost = round(price * rnd.uniform(0.3, 0.45))
        comm = rnd.choice([15, 18, 20, 22, 25])
        base = rnd.randint(8, 70)
        orders = [max(1, round(base * rnd.uniform(0.9, 1.1))) for _ in days]
        drr = rnd.uniform(0.03, 0.11)
        cover = rnd.uniform(12, 45)  # days of stock left at the end
        if kind == "out_of_stock":
            cover = 0
        elif kind == "low_stock":
            cover = rnd.uniform(2, 5.5)
        elif kind == "ads_loss":
            drr = rnd.uniform(0.40, 0.50)
        elif kind == "high_drr":
            drr = rnd.uniform(0.18, 0.25)
        elif kind == "sales_drop":
            orders[-1] = round(orders[-1] * rnd.uniform(0.35, 0.55))
        elif kind == "overstock":
            cover = rnd.uniform(90, 200)
        elif kind == "edge_drr":
            drr = 0.146
        elif kind == "edge_days":
            cover = 7.4
        elif kind == "edge_drop":
            orders[-1] = round(sum(orders[:-1]) / len(orders[:-1]) * 0.74)
        elif kind == "edge_small":
            orders = [rnd.randint(2, 4) for _ in days[:-1]] + [1]
        avg = sum(orders) / len(orders)
        if kind == "out_of_stock":
            orders[-1] = rnd.randint(1, max(1, orders[-1] // 3))  # ran out during the last day
            stock0 = sum(orders)
        else:
            stock0 = sum(orders) + round(avg * cover)
        ads = [round(o * price * drr / 10) * 10 for o in orders]
        goods.append((sku, name, price, cost, comm, stock0, orders, ads, kind))
    return goods, days


if __name__ == "__main__":
    write(HERE, SMALL, SMALL_DAYS, russian=True)
    write(HERE / "big", *big(), russian=False)
    print("written:", HERE / "sales.csv", HERE / "big" / "sales.csv")
