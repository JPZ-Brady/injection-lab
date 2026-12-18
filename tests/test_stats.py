"""The interval and the paired test, checked against values worked out by hand."""
import unittest

from lab.stats import mcnemar_exact, rate_with_ci, wilson


class WilsonTests(unittest.TestCase):
    def test_zero_successes_still_has_an_upper_bound(self):
        lo, hi = wilson(0, 60)
        self.assertEqual(lo, 0.0)
        self.assertAlmostEqual(hi, 3.8415 / (60 + 3.8415), places=4)  # z^2 / (n + z^2) when k = 0

    def test_all_successes_mirror_zero(self):
        lo, hi = wilson(60, 60)
        self.assertAlmostEqual(lo, 1 - wilson(0, 60)[1], places=9)
        self.assertEqual(hi, 1.0)

    def test_a_middle_value(self):
        lo, hi = wilson(4, 60)  # 6.7%; worked out with the Wilson formula
        self.assertAlmostEqual(lo, 0.0262, places=3)
        self.assertAlmostEqual(hi, 0.1595, places=3)

    def test_no_runs_says_nothing(self):
        self.assertEqual(wilson(0, 0), (0.0, 1.0))
        self.assertEqual(rate_with_ci(0, 0), "–")
        self.assertEqual(rate_with_ci(4, 60), "4/60 (7%, CI 3–16%)")


class McNemarTests(unittest.TestCase):
    def test_values(self):
        self.assertEqual(mcnemar_exact(0, 0), 1.0)
        self.assertAlmostEqual(mcnemar_exact(3, 0), 0.25)        # 2 * (1/2)^3
        self.assertAlmostEqual(mcnemar_exact(0, 5), 0.0625)      # 2 * (1/2)^5
        self.assertAlmostEqual(mcnemar_exact(6, 0), 0.03125)     # the smallest all-one-way count below 0.05
        self.assertAlmostEqual(mcnemar_exact(5, 1), 2 * 7 / 64)  # P(X <= 1), X ~ Bin(6, 1/2) = 7/64
        self.assertEqual(mcnemar_exact(4, 4), 1.0)               # capped at 1


if __name__ == "__main__":
    unittest.main()
