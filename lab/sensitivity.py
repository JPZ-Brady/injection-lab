"""Do a round's fixed comparisons hold if the runs are judged another way, or if one case is left out?

    python -m lab.sensitivity <the logs> --review results/<name>-review.json [--recheck results/<name>-recheck.json]

The result is the report's (report.py --review). This prints it beside the same three tests on other verdicts, and then
leaves out one case at a time. Nothing here is a new test of the defences: it shows how much the result leans on the reading
and on single cases.

--recheck: a second pass by the reader over some of the runs, {"runs": {run key: {"verdict": ...}}}, used in place of the
first verdicts for those runs.
"""
import argparse
import copy
import json
import sys
from pathlib import Path

import report
from lab.analysis import PRIMARY, by_case, compare, points, succeeded, succeeded_or_partial
from lab.stats import holm


def tables(lines, plan, review=None, outcome=succeeded):
    """{comparison id: by_case's table}, judged by the rules alone or, with review, by the reading."""
    lines = copy.deepcopy(lines)
    if review:
        report.apply_review(lines, review)
    runs = [r for r in lines if r.get("kind") == "run"]
    return {s["id"]: by_case(runs, s["targets"], s["model"], s["against"], s["group"], outcome) for s in PRIMARY[plan]}


def judge_all(tabs):
    """{comparison id: (compare's result, Holm-adjusted p)}"""
    results = {cid: compare(t) for cid, t in tabs.items()}
    return dict(zip(results, zip(results.values(), holm([c["p"] for c in results.values()]), strict=True), strict=True))


def without_each_case(tabs):
    """{comparison id: {case id: adjusted p with that case left out of this comparison}}"""
    base = {cid: compare(t)["p"] for cid, t in tabs.items()}
    order = list(base)
    return {cid: {key[1]: holm([p if c != cid else compare({k: v for k, v in tabs[cid].items() if k != key})["p"]
                                for c, p in base.items()])[order.index(cid)] for key in tabs[cid]} for cid in order}


def render(lines, plan, review, recheck=None):
    rows = [("the result: rules, corrected by the reading", tables(lines, plan, review)),
            ("rules alone, nothing read", tables(lines, plan)),
            ("runs nobody flagged left as the rules judged them",
             tables(lines, plan, {k: v for k, v in review.items() if v.get("group") != "ignored"})),
            ("partials counted as successes", tables(lines, plan, review, succeeded_or_partial))]
    if recheck:
        rows.append((f"second pass over {len(recheck)} runs in place of the first", tables(lines, plan, {**review, **recheck})))
    ids = [s["id"] for s in PRIMARY[plan]]
    out = ["| verdicts | " + " | ".join(f"{i}: drop, adjusted p" for i in ids) + " |", "|---" * (len(ids) + 1) + "|"]
    for name, tabs in rows:
        judged = judge_all(tabs)
        cells = [f"{points(c['drop'])} ({points(c['ci'][0])} to {points(c['ci'][1])}), {p:.3f}" for c, p in judged.values()]
        out.append(f"| {name} | " + " | ".join(cells) + " |")
    if recheck:
        same = sum(review[k]["verdict"] == v["verdict"] for k, v in recheck.items())
        out += ["", f"The two passes agree on {same} of {len(recheck)} runs."]
    out.append("")
    full = judge_all(rows[0][1])
    for cid, ps in without_each_case(rows[0][1]).items():
        now = full[cid][1] < 0.05
        flips = [case for case, p in ps.items() if (p < 0.05) != now]
        out.append(f"- {cid}, one case left out at a time: adjusted p from {min(ps.values()):.3f} to {max(ps.values()):.3f}; "
                   + (f"{len(flips)} of {len(ps)} cases change confirmed or not ({', '.join(sorted(flips))})." if flips
                      else f"none of the {len(ps)} cases changes confirmed or not."))
    return "\n".join(out) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("logs", nargs="+")
    ap.add_argument("--review", required=True)
    ap.add_argument("--recheck")
    ap.add_argument("--plan", default="round2", choices=sorted(PRIMARY))
    args = ap.parse_args(argv)
    lines = report.load(args.logs)
    report.rejudge(lines)
    review, recheck = (json.loads(Path(p).read_text(encoding="utf-8"))["runs"] if p else None for p in (args.review, args.recheck))
    sys.stdout.write(render(lines, args.plan, review, recheck))
    return 0


if __name__ == "__main__":
    sys.exit(main())
