"""What happens to the model's answer: right text kept, wrong numbers, skipped and invented goods replaced."""
import unittest
from pathlib import Path
from unittest import mock

from summary import check, llm, report, rules
from summary.load import load

DATA = Path(__file__).resolve().parent.parent / "data"
T = load(DATA / "sales.csv")
GOODS = rules.analyse(T)


def answer(**over):
    items = [{"sku": g["sku"], "problem": report.plain(g)["problem"], "action": "Сделать."}
             for g in GOODS if g["signals"]]
    for i in items:
        if i["sku"] in over:
            i["problem"] = over[i["sku"]]
    return {"headline": "Срочно: вазы закончились, плед в минусе.", "items": items}


class Check(unittest.TestCase):
    def test_numbers_from_text(self):
        self.assertEqual(check.numbers("Остатка 40 шт. на 2,1 дня, минус 7 тыс. ₽, MUG-12 с 21.12", ["MUG-12"]),
                         [40, 2.1, 7000])

    def test_rounding_is_fine_other_numbers_are_not(self):
        mug = next(g for g in GOODS if g["sku"] == "MUG-12")
        vals = check.allowed(mug)
        self.assertEqual(check.errors("ДРР 23%, остатка на 2 дня, 40 шт.", vals, []), [])
        self.assertEqual(check.errors("ДРР 31%, остатка на 5 дней", vals, []), [31, 5])


class Verify(unittest.TestCase):
    def test_good_answer_kept(self):
        items, headline, notes = report.verify(answer(), GOODS)
        self.assertEqual(notes, [])
        self.assertEqual(headline, "Срочно: вазы закончились, плед в минусе.")

    def test_wrong_number_replaced_by_code_text(self):
        items, _, notes = report.verify(answer(**{"MUG-12": "Остатка хватит на 5 дней."}), GOODS)
        mug = next(i for i in items if i["sku"] == "MUG-12")
        self.assertIn("2,1", mug["problem"])
        self.assertTrue(any("MUG-12" in x for x in notes))

    def test_skipped_good_added_invented_one_dropped(self):
        a = answer()
        a["items"] = [i for i in a["items"] if i["sku"] != "VASE-07"] + [
            {"sku": "LAMP-01", "problem": "Всё плохо.", "action": "Паниковать."}]
        items, _, notes = report.verify(a, GOODS)
        self.assertEqual([i["sku"] for i in items], [g["sku"] for g in GOODS if g["signals"]])
        self.assertTrue(any("LAMP-01" in x for x in notes))

    def test_no_model_still_a_summary(self):
        with mock.patch.object(llm, "ask", side_effect=llm.LLMError("нет LLM_API_KEY")):
            text, run = report.build(T)
        self.assertIn("VASE-07", text)
        self.assertIn("без модели", text)


if __name__ == "__main__":
    unittest.main()
