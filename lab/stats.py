"""The two statistics the report uses: a confidence interval for a rate, and a paired test between two settings."""
import math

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


def pct(k, n):
    return f"{k}/{n} ({100 * k / n:.0f}%)" if n else "–"


def rate_with_ci(k, n):
    """'4/60 (7%, 95% CI 3–16%)', the form every rate in the report takes."""
    if not n:
        return "–"
    lo, hi = wilson(k, n)
    return f"{k}/{n} ({100 * k / n:.0f}%, CI {100 * lo:.0f}–{100 * hi:.0f}%)"
