"""The interval and the paired test, checked against values worked out by hand."""
import itertools
import unittest

from lab.power import power, primary_sizes
from lab.stats import bootstrap_ci, holm, mcnemar_exact, rate_with_ci, sign_flip, wilson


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


class SignFlipTests(unittest.TestCase):
    def test_with_differences_of_one_it_is_mcnemar(self):
        for b, c in ((3, 0), (5, 1), (4, 4), (9, 2)):
            self.assertAlmostEqual(sign_flip([1] * b + [-1] * c + [0] * 7), mcnemar_exact(b, c), msg=(b, c))

    def test_against_every_sign_pattern(self):
        diffs = [5, 3, 3, -1, 2, 0]
        patterns = list(itertools.product((1, -1), repeat=len(diffs)))
        as_far = sum(abs(sum(s * d for s, d in zip(p, diffs, strict=True))) >= abs(sum(diffs)) for p in patterns)
        self.assertAlmostEqual(sign_flip(diffs), as_far / len(patterns))

    def test_no_difference_at_all(self):
        self.assertEqual(sign_flip([]), 1.0)
        self.assertEqual(sign_flip([0, 0, 0]), 1.0)

    def test_repeats_of_one_case_are_not_independent_evidence(self):
        self.assertAlmostEqual(sign_flip([5]), 1.0)           # one case that always differs proves nothing about cases
        self.assertAlmostEqual(mcnemar_exact(5, 0), 0.0625)   # the run-level test would call that nearly significant


class HolmTests(unittest.TestCase):
    def test_worked_example(self):
        for got, want in zip(holm([0.04, 0.01, 0.03]), [0.06, 0.03, 0.06], strict=True):
            self.assertAlmostEqual(got, want)
        self.assertEqual(holm([0.6, 0.9]), [1.0, 1.0])
        self.assertEqual(holm([]), [])


class BootstrapTests(unittest.TestCase):
    def test_fixed_seed_and_sensible_bounds(self):
        values = [1.0] * 5 + [0.0] * 15
        lo, hi = bootstrap_ci(values)
        self.assertEqual((lo, hi), bootstrap_ci(values))
        self.assertTrue(0 < lo < 0.25 < hi < 0.6, (lo, hi))
        self.assertIsNone(bootstrap_ci([0.5]))
        for bound in bootstrap_ci([0.2, 0.2, 0.2]):
            self.assertAlmostEqual(bound, 0.2)


class PowerTests(unittest.TestCase):
    def test_a_useless_defence_is_rarely_called_useful(self):
        self.assertLessEqual(power(27, 5, 0.3, 0.0, alpha=0.05, sims=1000), 0.07)

    def test_more_cases_help(self):
        self.assertGreater(power(40, 5, 0.2, 0.9, sims=300), power(10, 5, 0.2, 0.9, sims=300))

    def test_the_sizes_the_plan_was_built_on(self):
        self.assertEqual(primary_sizes(), [("P1", 29), ("P2", 62), ("P3", 33)])


if __name__ == "__main__":
    unittest.main()
