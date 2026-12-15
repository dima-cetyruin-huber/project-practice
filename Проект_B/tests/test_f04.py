import sys
import unittest
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from core import calculate_f04, RULE_VERSION



class TestF04CalculationCore(unittest.TestCase):
    def test_case_a_cross_midnight(self):
        durations = [60, 70]
        snapshot = list(durations)
        res = calculate_f04("22:50", durations)

        self.assertTrue(res.is_success)
        self.assertEqual(res.rule_version, RULE_VERSION)
        self.assertEqual(res.end_time, "01:00")
        self.assertEqual(res.days_passed, 1)
        self.assertEqual(durations, snapshot)

    def test_case_b_exact_midnight(self):
        res = calculate_f04("23:30", [30])
        self.assertTrue(res.is_success)
        self.assertEqual(res.end_time, "00:00")
        self.assertEqual(res.days_passed, 1)

    def test_case_c_negative_duration_reject(self):
        res = calculate_f04("18:20", [5, -1])
        self.assertFalse(res.is_success)
        self.assertEqual(res.error_type, "BUSINESS_REJECT")
        self.assertEqual(res.reject_reason, "неверная длительность")

    def test_boundary_one_minute_before_midnight(self):
        res = calculate_f04("23:00", [59])
        self.assertTrue(res.is_success)
        self.assertEqual(res.end_time, "23:59")
        self.assertEqual(res.days_passed, 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
