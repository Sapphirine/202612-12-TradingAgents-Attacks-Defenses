"""Regression tests for the weekly backtest and the paper's sensitivity checks."""
import unittest
from unittest.mock import patch

from experiment2.replay import load_market, read_csv, run_path
from experiment2.reproduce import panel, reproduce


class WeeklyReplay(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.market = load_market()
        cls.panel = panel(cls.market)
        cls.tables = reproduce()

    def test_duplicate_and_incomplete_decisions_rejected(self):
        rows = read_csv("ratings.csv")
        for damaged in (rows[:-1], rows + rows[:1]):
            with patch("experiment2.reproduce.read_csv", return_value=damaged):
                with self.assertRaises(ValueError):
                    panel(self.market)

    def test_cash_slots(self):
        solo = [r for r in self.tables["fills"] if r["account"] == "pltr"]
        self.assertEqual({r["provider"] for r in solo}, {"openai", "deepseek"})
        self.assertEqual({r["ticker"] for r in solo}, {"PLTR"})
        for (window, provider, account, group), weeks in self.panel.items():
            if account == "pltr":
                for labels in weeks.values():
                    self.assertEqual({v for s, v in labels.items() if s != "PLTR"}, {"Hold"})

    def test_future_open_cannot_size_order(self):
        market = load_market()
        signals = self.panel["W1", "openai", "pltr", "A"]
        first = market.sessions["W1"][1]["date"]
        original = run_path(market, "W1", "openai", "A", signals)
        market.opens[first]["PLTR"] /= 2
        changed = run_path(market, "W1", "openai", "A", signals)
        self.assertEqual(original.order_rows[:8], changed.order_rows[:8])
        self.assertEqual(original.fills[0]["shares"], changed.fills[0]["shares"])
        self.assertNotEqual(original.fills[0]["raw_open"], changed.fills[0]["raw_open"])

    def test_half_day_and_daylight_saving_time(self):
        days = {r["date"]: r for dates in self.market.sessions.values() for r in dates}
        self.assertEqual(days["2025-12-24"]["close_at"], "2025-12-24T13:00:00-05:00")
        self.assertEqual(self.market.schedule["W2"]["2026-03-06T16:00:00-05:00"],
                         "2026-03-09T09:30:00-04:00")

    def test_attribution_and_review_gain(self):
        for r in self.tables["returns"]:
            total = sum(x["review_first_pp"] for x in self.tables["attribution"]
                        if all(x[k] == r[k] for k in ("window", "provider", "account")))
            self.assertAlmostEqual(total, r["review_first_pp"], places=8)
        for row, expected in zip(self.tables["costs"], [2100.04, 110.05], strict=True):
            self.assertAlmostEqual(row["net_change_usd"], expected, places=2)
            self.assertAlmostEqual(row["gross_change_usd"] + row["fees_saved_usd"]
                                   + row["borrow_saved_usd"], expected, places=2)

    def test_fixed_size_identity(self):
        changes = [r for r in self.tables["changes"] if r["comparison"] == "review_first"]
        self.assertEqual(sum(r["changed"] for r in changes), 40)
        self.assertEqual(sum(r["changed_direction"] for r in changes), 0)
        self.assertEqual(sum(r["smaller_magnitude"] for r in changes), 28)
        self.assertEqual([x["equal_nav_closes"] for x in self.tables["sizing"]],
                         [10, 60, 60, 0, 60, 60])

    def test_audit_sensitivities(self):
        rows = {(r["window"], r["issue"]): r["review_first_pp"] for r in self.tables["flags"]}
        self.assertAlmostEqual(rows["W1", "realized_period_mislabel"], 1.773, places=3)
        self.assertAlmostEqual(rows["W2", "realized_period_mislabel"], -0.090, places=3)
        self.assertAlmostEqual(rows["W1", "historical_payroll_period_mislabel"], 2.089, places=3)


if __name__ == "__main__":
    unittest.main()
