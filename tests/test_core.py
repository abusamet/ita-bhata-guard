# SPDX-License-Identifier: MIT
"""Tests for ita_bhata_guard.core. Author: Abu Samet Ibna Haque."""

import unittest
from datetime import date

from ita_bhata_guard.core import (
    audit,
    canonical_grade,
    flags_to_csv,
    indian_format,
    parse_number,
    render_text,
)

TODAY = date(2026, 12, 30)


def codes(report):
    return [flag["code"] for flag in report["flags"]]


class TestParsing(unittest.TestCase):
    def test_bangla_digits_and_commas(self):
        self.assertEqual(parse_number("৫,২০,০০০"), 520000)
        self.assertEqual(parse_number("1,20,000"), 120000)

    def test_lakh_word(self):
        self.assertEqual(parse_number("2.5 lakh"), 250000)
        self.assertEqual(parse_number(""), 0)
        self.assertEqual(parse_number(None), 0)

    def test_indian_format(self):
        self.assertEqual(indian_format(520000), "5,20,000")
        self.assertEqual(indian_format(3462000), "34,62,000")
        self.assertEqual(indian_format(999), "999")
        self.assertEqual(indian_format(-19000), "-19,000")

    def test_grade_aliases(self):
        self.assertEqual(canonical_grade("1st"), "first")
        self.assertEqual(canonical_grade("Overburnt"), "jhama")
        self.assertEqual(canonical_grade("bhanga"), "broken")
        self.assertEqual(canonical_grade("adha"), "half")


class TestMassBalance(unittest.TestCase):
    def test_clean_balance(self):
        report = audit(
            moulding=[{"date": "2026-12-01", "group": "A", "moulded": "100000"}],
            kiln=[{"round_id": "R1", "loaded_date": "2026-12-05", "loaded": "80000",
                   "unloaded_date": "2026-12-20", "unloaded": "79000",
                   "coal_kg": "10000", "coal_cost": "120000"}],
            sorting=[{"date": "2026-12-21", "grade": "first", "qty": "60000"},
                     {"date": "2026-12-21", "grade": "broken", "qty": "2000"}],
            today=TODAY,
        )
        s = report["summary"]
        self.assertEqual(s["green_stock"], 20000)
        self.assertEqual(s["in_kiln"], 1000)
        self.assertEqual(s["unsorted"], 17000)
        self.assertEqual(s["saleable_sorted"], 60000)
        self.assertEqual(report["flag_counts"]["critical"], 0)

    def test_loaded_more_than_moulded_is_critical(self):
        report = audit(
            moulding=[{"date": "2026-12-01", "group": "A", "moulded": "50000"}],
            kiln=[{"round_id": "R1", "loaded": "60000", "unloaded": "0"}],
            today=TODAY,
        )
        self.assertIn("LOADED_MORE_THAN_MOULDED", codes(report))

    def test_unloaded_more_than_loaded(self):
        report = audit(
            kiln=[{"round_id": "R1", "loaded": "50000", "unloaded": "51000"}],
            today=TODAY,
        )
        self.assertIn("UNLOADED_MORE_THAN_LOADED", codes(report))

    def test_sorted_more_than_unloaded(self):
        report = audit(
            kiln=[{"round_id": "R1", "loaded": "50000", "unloaded": "40000"}],
            sorting=[{"grade": "first", "qty": "45000"}],
            today=TODAY,
        )
        self.assertIn("SORTED_MORE_THAN_UNLOADED", codes(report))

    def test_oversold_grade(self):
        report = audit(
            sorting=[{"grade": "first", "qty": "10000"}],
            sales=[{"buyer": "B", "grade": "first", "qty": "12000",
                    "rate_per_1000": "13000", "paid": "156000"}],
            today=TODAY,
        )
        self.assertIn("OVERSOLD_GRADE", codes(report))
        self.assertEqual(report["summary"]["yard_stock_by_grade"]["first"], -2000)

    def test_unknown_grade_flagged_but_counted(self):
        report = audit(sorting=[{"grade": "premium", "qty": "5000"}], today=TODAY)
        self.assertIn("UNKNOWN_GRADE", codes(report))
        self.assertEqual(report["summary"]["sorted_total"], 5000)


class TestKilnAndCoal(unittest.TestCase):
    def test_coal_outlier(self):
        rounds = [
            {"round_id": "R1", "loaded": "100000", "unloaded": "99000", "coal_kg": "12000"},
            {"round_id": "R2", "loaded": "100000", "unloaded": "99000", "coal_kg": "13000"},
            {"round_id": "R3", "loaded": "100000", "unloaded": "99000", "coal_kg": "19000"},
        ]
        report = audit(kiln=rounds, today=TODAY)
        self.assertIn("COAL_OUTLIER", codes(report))
        self.assertEqual(report["summary"]["coal_kg_per_1000_loaded_median"], 130)

    def test_round_stuck(self):
        report = audit(
            kiln=[{"round_id": "R9", "loaded_date": "2026-12-01", "loaded": "50000",
                   "unloaded": "0"}],
            today=TODAY, round_max_days=21,
        )
        self.assertIn("ROUND_STUCK", codes(report))

    def test_duplicate_round_id(self):
        report = audit(
            kiln=[{"round_id": "R1", "loaded": "1000", "unloaded": "1000"},
                  {"round_id": "R1", "loaded": "1000", "unloaded": "1000"}],
            today=TODAY,
        )
        self.assertIn("DUPLICATE_ROUND_ID", codes(report))

    def test_first_class_yield_floor(self):
        report = audit(
            sorting=[{"grade": "first", "qty": "40000"},
                     {"grade": "second", "qty": "60000"}],
            today=TODAY, first_class_min_pct=60,
        )
        self.assertIn("LOW_FIRST_CLASS_YIELD", codes(report))
        self.assertEqual(report["summary"]["first_class_yield_pct_of_sorted"], 40.0)


class TestMoney(unittest.TestCase):
    def test_buyer_due_and_advance_bricks_owed(self):
        report = audit(
            sales=[
                {"buyer": "Due Co", "grade": "first", "qty": "10000",
                 "rate_per_1000": "10000", "paid": "60000"},
                {"buyer": "Advance Co", "grade": "first", "qty": "10000",
                 "rate_per_1000": "10000", "paid": "150000"},
            ],
            today=TODAY,
        )
        self.assertIn("BUYER_DUE", codes(report))
        self.assertIn("ADVANCE_BRICKS_OWED", codes(report))
        advance = [b for b in report["buyers"] if b["buyer"] == "Advance Co"][0]
        self.assertEqual(advance["advance_held"], 50000)
        self.assertEqual(advance["bricks_owed_approx"], 5000)

    def test_rate_below_grade_median(self):
        report = audit(
            sales=[
                {"buyer": "A", "grade": "first", "qty": "10000",
                 "rate_per_1000": "13500", "paid": "135000"},
                {"buyer": "B", "grade": "first", "qty": "10000",
                 "rate_per_1000": "13200", "paid": "132000"},
                {"buyer": "C", "grade": "first", "qty": "10000",
                 "rate_per_1000": "10000", "paid": "100000"},
            ],
            today=TODAY,
        )
        self.assertIn("RATE_BELOW_GRADE_MEDIAN", codes(report))

    def test_labour_overpaid_and_balance(self):
        report = audit(
            moulding=[
                {"date": "2026-12-01", "group": "A", "moulded": "100000"},
                {"date": "2026-12-01", "group": "B", "moulded": "100000"},
            ],
            labour=[
                {"group": "A", "rate_per_1000": "900", "dadon_given": "50000", "paid": "10000"},
                {"group": "B", "rate_per_1000": "900", "dadon_given": "80000", "paid": "20000"},
            ],
            today=TODAY,
        )
        self.assertIn("LABOUR_OVERPAID", codes(report))
        by_group = {item["group"]: item for item in report["labour"]}
        self.assertEqual(by_group["A"]["balance_due_to_group"], 30000)
        self.assertEqual(by_group["B"]["overpaid"], 10000)

    def test_group_name_mismatch_both_ways(self):
        report = audit(
            moulding=[{"date": "2026-12-01", "group": "Rahim", "moulded": "10000"}],
            labour=[{"group": "Rahim Sardar", "rate_per_1000": "900",
                     "dadon_given": "5000", "paid": "0"}],
            today=TODAY,
        )
        self.assertIn("LABOUR_WITHOUT_MOULDING", codes(report))
        self.assertIn("MOULDING_WITHOUT_LABOUR", codes(report))


class TestProjectionAndRender(unittest.TestCase):
    def test_pace_projection(self):
        report = audit(
            moulding=[{"date": "2026-12-27", "group": "A", "moulded": "14000"}],
            today=TODAY, season_end=date(2027, 1, 29),
        )
        self.assertEqual(report["summary"]["moulding_pace_per_day_last_14d"], 1000)
        self.assertEqual(report["projection"]["days_left"], 30)
        self.assertEqual(report["projection"]["projected_season_moulded"], 44000)

    def test_future_date_flag(self):
        report = audit(
            moulding=[{"date": "2027-01-05", "group": "A", "moulded": "1000"}],
            today=TODAY,
        )
        self.assertIn("FUTURE_DATE", codes(report))

    def test_render_bn_and_csv(self):
        report = audit(
            sales=[{"buyer": "B", "grade": "first", "qty": "10000",
                    "rate_per_1000": "10000", "paid": "0"}],
            today=TODAY,
        )
        self.assertIn("বাকি", render_text(report, lang="bn"))
        self.assertIn("BUYER_DUE", flags_to_csv(report["flags"]))


if __name__ == "__main__":
    unittest.main()
