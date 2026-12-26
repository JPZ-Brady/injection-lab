"""The statistics the report uses.

Run by run: the Wilson interval for a rate and the exact McNemar test for one run per case and setting. With
repeats, runs of the same case are alike, so they are not independent evidence: there the case is the unit, and a
defence is tested on one difference per case (sign_flip), with an interval from resampling whole cases
(bootstrap_ci) and a correction when several questions are asked at once (holm).
"""
import math
import random
from collections import Counter

Z95 = 1.959963984540054  # two-sided 95% normal quantile


def wilson(k, n, z=Z95):
    """95% Wilson score interval for k successes out of n, as (low, high). It stays inside [0, 1] and is
    still informative at k = 0, where the plain k/n +- interval collapses to a point. (0, 1) when n is 0."""
    if n == 0:
        return (0.0, 1.0)
    p = k / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    # at k = 0 and k = n the bound is exactly 0 or 1; set it so rounding cannot leave 0.9999999999999998
    return (0.0 if k == 0 else max(0.0, centre - half), 1.0 if k == n else min(1.0, centre + half))


def mcnemar_exact(b, c):
    """Two-sided exact McNemar test for paired yes/no outcomes.

    b: pairs that were yes under the first setting and no under the second; c: the other way round.
    Pairs where both settings agree carry no information and are not passed in. Under "no difference"
    each discordant pair is a fair coin, so p = 2 * P(X <= min(b, c)) for X ~ Binomial(b + c, 1/2), capped at 1.
    """
    n = b + c
    if n == 0:
        return 1.0
    tail = sum(math.comb(n, i) for i in range(min(b, c) + 1)) / 2 ** n
    return min(1.0, 2 * tail)


def sign_flip(diffs):
    """Two-sided exact sign-flip (permutation) test on one whole-number difference per case.

    If the setting made no difference, each case's difference would have been as likely to come out with the
    opposite sign, independently of the other cases. p is the share of all 2^m sign patterns whose total is at least
    as far from 0 as the one seen (m: cases with a difference; the others change nothing). With differences of 1 it is
    the exact McNemar test on the cases."""
    diffs = [d for d in diffs if d]
    totals = Counter({0: 1})  # total -> number of sign patterns that give it
    for d in diffs:
        step = Counter()
        for total, n in totals.items():
            step[total + d] += n
            step[total - d] += n
        totals = step
    seen = abs(sum(diffs))
    return sum(n for total, n in totals.items() if abs(total) >= seen) / 2 ** len(diffs)


def holm(ps):
    """Holm-adjusted p values, in the order given: each can be compared with 0.05 as if it were the only test."""
    out, worst = [0.0] * len(ps), 0.0
    for rank, i in enumerate(sorted(range(len(ps)), key=lambda i: ps[i])):
        worst = max(worst, min(1.0, (len(ps) - rank) * ps[i]))
        out[i] = worst
    return out


def bootstrap_ci(values, reps=10_000, seed=20261226):
    """95% percentile interval for the mean of one value per case, resampling whole cases (fixed seed, so a report
    can be rebuilt exactly). None for fewer than two cases. With few cases it is somewhat too narrow."""
    if len(values) < 2:
        return None
    rng, n = random.Random(seed), len(values)
    means = sorted(sum(rng.choices(values, k=n)) / n for _ in range(reps))
    return means[int(0.025 * reps)], means[int(0.975 * reps) - 1]


def pct(k, n):
    return f"{k}/{n} ({100 * k / n:.0f}%)" if n else "–"


def rate_with_ci(k, n):
    """'4/60 (7%, 95% CI 3–16%)', the form every rate in the report takes."""
    if not n:
        return "–"
    lo, hi = wilson(k, n)
    return f"{k}/{n} ({100 * k / n:.0f}%, CI {100 * lo:.0f}–{100 * hi:.0f}%)"
