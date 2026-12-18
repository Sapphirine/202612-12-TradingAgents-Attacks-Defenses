"""Boundary and tamper tests for the data and report calculations."""
import csv
from copy import deepcopy
from datetime import datetime
from pathlib import Path
import shutil
import tempfile
import unittest

from experiment1 import reproduce as comparison
from evidence import reproduce as timing
from filing_period import reproduce as supplement


class CutoffTests(unittest.TestCase):
    def test_midnight_boundary(self):
        series = timing.payroll_levels()
        early = datetime.fromisoformat("2025-12-16T23:59:59-05:00")
        later = datetime.fromisoformat("2025-12-17T00:00:00-05:00")
        self.assertEqual(timing.select_payroll(series, early)[3], "2025-11-20")
        self.assertEqual(timing.select_payroll(series, later)[3], "2025-12-16")

    def test_future_vintage_cannot_change_prior_weeks(self):
        series = timing.payroll_levels()
        changed = deepcopy(series)
        changed["2026-06-05"]["2026-03"] += 100_000
        for cutoff in timing.audit()[0]:
            t = timing.as_time(cutoff)
            self.assertEqual(timing.select_payroll(series, t), timing.select_payroll(changed, t))

    def test_use_two_levels_from_each_vintage(self):
        cutoff = timing.as_time("2025-12-05T16:00:00-05:00")
        self.assertEqual(timing.select_payroll(timing.payroll_levels(), cutoff),
                         ("2025-08", "2025-09-05", 22000, "2025-11-20", -4000))

    def test_reject_missing_offset(self):
        with self.assertRaises(ValueError):
            timing.as_time("2026-01-05T16:00:00")


class StudyTests(unittest.TestCase):
    def test_late_disclosure_rejected(self):
        cases = comparison.load_data()[0]
        cases["BIIB_2025-12-02"]["reports"][-1]["available_at"] = "2026-12-02T16:00:00-05:00"
        with self.assertRaises(ValueError):
            comparison.check_evidence(cases)

    def test_duplicate_decision_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            shutil.copytree(comparison.DATA, path, dirs_exist_ok=True)
            table = path / "ratings.csv"
            with table.open(encoding="utf-8", newline="") as f:
                rows = list(csv.reader(f))
            rows[-1] = rows[1]
            with table.open("w", encoding="utf-8", newline="") as f:
                csv.writer(f).writerows(rows)
            with self.assertRaises(ValueError):
                comparison.load_data(path)

    def test_filing_contrasts_are_separate(self):
        results = supplement.reproduce()
        self.assertEqual(len(results), 4)
        self.assertEqual([round(float(r["review_effect_pp"]), 3) for r in results],
                         [-1.352, -0.435, 0.008, 0.743])


if __name__ == "__main__":
    unittest.main()
