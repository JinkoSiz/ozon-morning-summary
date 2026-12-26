"""Every case planted in data/sales.csv (see data/make.py), including the ones right at a threshold."""
import unittest
from pathlib import Path

from summary import rules
from summary.load import load

DATA = Path(__file__).resolve().parent.parent / "data"


class Signals(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.goods = {g["sku"]: g for g in rules.analyse(load(DATA / "sales.csv"))}

    def test_planted_cases(self):
        expect = {
            "LAMP-01": [], "TOWEL-03": [],
            "MUG-12": ["low_stock", "high_drr"],
            "PLAID-05": ["ads_loss"],
            "CANDLE-02": ["sales_drop"],
            "VASE-07": ["out_of_stock", "sales_drop"],
            "PILLOW-04": ["overstock"],          # its drop 4.5 → 3 is below 5 orders a day: not a signal
            "BOX-09": [],                        # ads 14.8% of revenue: just under the threshold
            "RUG-06": [],                        # 7.3 days of stock: just over
            "FRAME-08": ["high_drr"],            # 16.0%: just over
            "CLOCK-10": [],                      # orders −25%: not a drop yet
            "HOOK-11": [],                       # 3 → 2 → 1 order: noise
        }
        self.assertEqual({k: g["signals"] for k, g in self.goods.items()}, expect)

    def test_numbers(self):
        mug, plaid = self.goods["MUG-12"], self.goods["PLAID-05"]
        self.assertEqual((mug["days_left"], mug["drr_pct"], mug["order_qty"]), (2.1, 22.7, 226))
        self.assertEqual((plaid["margin"], plaid["profit_after_ads"]), (12197, -7003))

    def test_most_urgent_first(self):
        order = [g["sku"] for g in rules.analyse(load(DATA / "sales.csv")) if g["signals"]]
        self.assertEqual(order[:3], ["VASE-07", "PLAID-05", "MUG-12"])


if __name__ == "__main__":
    unittest.main()
