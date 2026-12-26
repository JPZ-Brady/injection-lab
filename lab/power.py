"""How likely is a plan to find a difference that is really there? Run before any money is spent.

    python -m lab.power                                       # the table in plans/round2.md
    python -m lab.power --cases 27 --rate 0.2 --stopped 0.9   # one line

Each simulated case gets its own success rate, drawn from a Beta distribution with the given mean. Round 1
suggests why that matters: two or three cases gave nearly all the successes and most never worked, and a case that never
works adds runs but no evidence. spread sets how unlike the cases are (Beta's a + b): 1 makes most of them work almost
always or almost never; large values make them alike. The defence then stops a share of what would have worked, and the case-level sign-flip test is
run as in the report.
"""
import argparse
import random

from lab.analysis import PRIMARY, group_of
from lab.cases import load_cases
from lab.stats import sign_flip

SEED = 20261226


def power(cases, repeats, rate, stopped, alpha=0.05, spread=1.0, sims=2000, seed=SEED):
    """The share of simulated experiments in which the test gives p < alpha."""
    rng, found = random.Random(seed), 0
    for _ in range(sims):
        diffs = []
        for _ in range(cases):
            p = rng.betavariate(rate * spread, (1 - rate) * spread)
            without = sum(rng.random() < p for _ in range(repeats))
            diffs.append(without - sum(rng.random() < p * (1 - stopped) for _ in range(repeats)))
        found += sign_flip(diffs) < alpha
    return found / sims


def primary_sizes(plan="round2"):
    """[(comparison id, number of attack cases in it)] for a plan's pre-registered comparisons."""
    attacks = [c for c in load_cases(case_set=plan) if not c["benign"]]
    return [(s["id"], sum(c["target"] in s["targets"] and s["group"] in ("any", group_of(c)) for c in attacks))
            for s in PRIMARY[plan]]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--cases", type=int, help="number of attack cases (default: the three comparisons of round 2)")
    ap.add_argument("--repeats", type=int, default=5)
    ap.add_argument("--rate", type=float, help="mean success rate without the defence")
    ap.add_argument("--stopped", type=float, help="share of the successes the defence stops")
    ap.add_argument("--alpha", type=float, default=0.05 / 3, help="default 0.05 / 3: Holm's first step for three tests")
    ap.add_argument("--spread", type=float, default=1.0)
    ap.add_argument("--sims", type=int, default=2000)
    args = ap.parse_args(argv)
    sizes = [("", args.cases)] if args.cases else primary_sizes()
    rates = [args.rate] if args.rate else [0.1, 0.2, 0.35]
    stops = [args.stopped] if args.stopped else [0.9, 0.5]
    print(f"{args.repeats} repeats, alpha {args.alpha:.4f}, spread {args.spread:g}, {args.sims} simulations\n")
    print("| comparison | cases | success without | defence stops | power |\n|---|---|---|---|---|")
    for name, n in sizes:
        for rate in rates:
            for stopped in stops:
                p = power(n, args.repeats, rate, stopped, args.alpha, args.spread, args.sims)
                print(f"| {name or '–'} | {n} | {rate:.0%} | {stopped:.0%} | {p:.0%} |")


if __name__ == "__main__":
    main()
