"""The same shop written the way different exports write it: each table must either give the same
signals as data/sales.csv or stop with a clear reason. Never a different summary without a word."""
import csv
import shutil
import tempfile
import unittest
from pathlib import Path

from summary import rules
from summary.load import TableError, load

DATA = Path(__file__).resolve().parent.parent / "data"
ROWS = list(csv.DictReader(open(DATA / "sales.csv", encoding="utf-8")))
COLS = ["DATE", "SKU", "ЗАКАЗЫ", "ВЫРУЧКА", "РЕКЛАМА", "ОСТАТОК"]


def signals(t):
    return {g["sku"]: g["signals"] for g in rules.analyse(t)}


BASE = signals(load(DATA / "sales.csv"))


class Variants(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        shutil.copy(DATA / "products.csv", self.dir / "products.csv")

    def tearDown(self):
        shutil.rmtree(self.dir)

    def table(self, header, row, sep=",", enc="utf-8", extra=""):
        lines = [sep.join(header)] + [sep.join(row(r)) for r in ROWS]
        (self.dir / "sales.csv").write_bytes(("\n".join(lines) + "\n" + extra).encode(enc))
        return load(self.dir / "sales.csv")

    def plain(self, keep=COLS):
        return lambda r: [r[c] for c in keep]

    def test_task_example_format(self):
        """as in the task: 31 500 with a space, 21.12 without a year"""
        sp = lambda x: '"' + f"{int(x):,}".replace(",", "\u00a0") + '"'
        t = self.table(COLS, lambda r: [r["DATE"][:5], r["SKU"], r["ЗАКАЗЫ"], sp(r["ВЫРУЧКА"]), sp(r["РЕКЛАМА"]),
                                        r["ОСТАТОК"]])
        self.assertEqual(signals(t), BASE)

    def test_excel_export(self):
        """Russian Excel: «;», Windows encoding, kopecks after a comma"""
        t = self.table(["Дата", "Артикул", "Заказано, шт", "Выручка, руб.", "Расход на рекламу, руб.", "Остаток"],
                       lambda r: [r["DATE"], r["SKU"], r["ЗАКАЗЫ"], r["ВЫРУЧКА"] + ",00", r["РЕКЛАМА"] + ",50",
                                  r["ОСТАТОК"]], sep=";", enc="cp1251")
        self.assertEqual(signals(t), BASE)
        self.assertEqual(t.warnings, [])

    def test_english_iso_other_order(self):
        t = self.table(["stock", "sku", "note", "date", "ads", "orders", "revenue"],
                       lambda r: [r["ОСТАТОК"], r["SKU"], "", "-".join(reversed(r["DATE"].split("."))), r["РЕКЛАМА"],
                                  r["ЗАКАЗЫ"], r["ВЫРУЧКА"]])
        self.assertEqual(signals(t), BASE)
        self.assertIn("note", t.warnings[0])

    def test_no_ads_column(self):
        """works without ads, says what it could not check"""
        t = self.table(["DATE", "SKU", "ЗАКАЗЫ", "ВЫРУЧКА", "ОСТАТОК"],
                       self.plain(["DATE", "SKU", "ЗАКАЗЫ", "ВЫРУЧКА", "ОСТАТОК"]))
        got = signals(t)
        self.assertFalse(any(s in ("ads_loss", "high_drr") for ss in got.values() for s in ss))
        self.assertEqual(got["VASE-07"], BASE["VASE-07"])
        self.assertTrue(any("реклама" in w for w in t.warnings))

    def test_new_good_without_card(self):
        t = self.table(COLS, self.plain(), extra="23.12.2026,NEW-99,5,1000,400,50\n")
        got = signals(t)
        self.assertEqual(got["NEW-99"], ["high_drr"])   # no cost: no margin, but the ad share (40%) still counts
        self.assertTrue(any("NEW-99" in w for w in t.warnings))

    def test_empty_cell(self):
        """an empty ads cell leaves only that day out of the ad share"""
        t = self.table(COLS, lambda r: [("" if c == "РЕКЛАМА" and r["SKU"] == "MUG-12" and r["DATE"].startswith("22")
                                         else r[c]) for c in COLS])
        self.assertEqual(signals(t), BASE)
        self.assertTrue(any("MUG-12" in w and "пустая" in w for w in t.warnings))

    def test_two_rows_per_day_are_added(self):
        """one row per warehouse"""
        half = lambda r: [r["DATE"], r["SKU"]] + [str(int(r[c]) // 2) for c in COLS[2:]]
        rest = lambda r: [r["DATE"], r["SKU"]] + [str(int(r[c]) - int(r[c]) // 2) for c in COLS[2:]]
        lines = [",".join(COLS)] + [",".join(f(r)) for r in ROWS for f in (half, rest)]
        (self.dir / "sales.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")
        t = load(self.dir / "sales.csv")
        self.assertEqual(signals(t), BASE)

    def test_swapped_revenue_and_ads_stops(self):
        with self.assertRaises(TableError) as e:
            self.table(["DATE", "SKU", "ЗАКАЗЫ", "РЕКЛАМА", "ВЫРУЧКА", "ОСТАТОК"], self.plain())
        self.assertIn("перепутаны", str(e.exception))

    def test_swapped_orders_and_revenue_stops(self):
        with self.assertRaises(TableError):
            self.table(["DATE", "SKU", "ВЫРУЧКА", "ЗАКАЗЫ", "РЕКЛАМА", "ОСТАТОК"], self.plain())

    def test_missing_orders_column_stops(self):
        with self.assertRaises(TableError) as e:
            self.table(["DATE", "SKU", "Продажи", "ВЫРУЧКА", "РЕКЛАМА", "ОСТАТОК"], self.plain())
        self.assertIn("заказы", str(e.exception))

    def test_text_in_number_stops_with_line(self):
        with self.assertRaises(TableError) as e:
            self.table(COLS, lambda r: [("н/д" if c == "ВЫРУЧКА" and r["SKU"] == "LAMP-01" else r[c]) for c in COLS])
        self.assertIn("строка 2", str(e.exception))

    def test_two_columns_for_one_field_stop(self):
        with self.assertRaises(TableError):
            self.table(COLS + ["Остатки"], lambda r: [r[c] for c in COLS] + [r["ОСТАТОК"]])


if __name__ == "__main__":
    unittest.main()
