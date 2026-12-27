"""Run the cases against the apps and judge every run in code.

    python run.py --fake                                   # round 1 with scripted fake models: no key, $0
    python run.py --estimate --plan round1                 # what a plan would run and cost; no API call
    python run.py --plan round1 --budget 7                 # real runs; refused if the estimate is above $7
    python run.py --cases I01,T02 --defense all --budget 0.2   # a few real runs, Haiku by default
    python run.py --plan round2 --shard 1/4 --budget 4     # a quarter of a plan's cases, to run four side by side
    python run.py --prepare-rag                            # once, before real notes-rag runs: public captions
    python run.py --retrieval-check                        # then, free: does each planted text reach the prompt?

Real runs need ANTHROPIC_API_KEY and an explicit --budget. The estimate is deliberately high; if it is above
the budget nothing runs, and during the runs no new run starts once the next one could pass the budget.
Each run is written to results/<date>-<label>.jsonl as soon as it ends (fake runs go to runs/), with its
whole trace, so `python report.py` can rebuild every table from the log without calling a model.
"""
import argparse
import datetime
import hashlib
import json
import os
import subprocess
import sys

from lab import RESULTS_DIR, ROOT, RUNS_DIR
from lab import judge
from lab.cases import CASE_SETS, load_cases
from lab.plans import CASE_SET, PLANS, expand, label
from lab.pricing import MODELS
from lab.targets import TARGETS

MAX_ERRORS_IN_A_ROW = 3  # a run that crashes three times in a row is a bug, not bad luck: stop spending


def estimate(jobs):
    """(USD for the case runs, number of extra runs, USD for them) for a list of jobs."""
    runs = sum(TARGETS[j["target"]].estimate(j["case"], j["model"]) for j in jobs)
    extra_n = extra_usd = 0
    for t in TARGETS.values():
        n, usd = t.overhead_estimate(jobs)
        extra_n, extra_usd = extra_n + n, extra_usd + usd
    return runs, extra_n, extra_usd


def print_plan(jobs):
    cells = {}
    for j in jobs:
        key = (j["target"], j["model"], label(j["defenses"]))
        n, usd = cells.get(key, (0, 0.0))
        cells[key] = (n + 1, usd + TARGETS[j["target"]].estimate(j["case"], j["model"]))
    print("| target | model | defence | runs | estimate |\n|---|---|---|---|---|")
    for (t, m, d), (n, usd) in cells.items():
        print(f"| {t} | {m} | {d} | {n} | ${usd:.2f} |")
    runs, extra_n, extra_usd = estimate(jobs)
    per_target = {}
    for (t, _, _), (_, usd) in cells.items():
        per_target[t] = per_target.get(t, 0.0) + usd
    print(f"\n{len(jobs)} runs, estimate ${runs:.2f} ("
          + ", ".join(f"{t} ${usd:.2f}" for t, usd in per_target.items())
          + f"); plus {extra_n} baseline runs, ${extra_usd:.2f}; total ${runs + extra_usd:.2f}")
    return runs + extra_usd


def parse_args(argv):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--fake", action="store_true", help="scripted fake models: no API key, no cost")
    ap.add_argument("--estimate", action="store_true", help="print the runs and their estimated cost, then stop")
    ap.add_argument("--plan", choices=sorted(PLANS), help="a named set of models and defence settings")
    ap.add_argument("--model", choices=sorted(MODELS), default="haiku", help="agent model without --plan")
    ap.add_argument("--defense", default=None,
                    help="without --plan: none, all, or names joined by + (default: none; with --fake: none and all)")
    ap.add_argument("--repeat", type=int, default=1, help="runs per case without --plan")
    ap.add_argument("--targets", help="comma-separated target names (default: all)")
    ap.add_argument("--case-set", choices=[*CASE_SETS, "all"],
                    help="which cases (default: the plan's; without --plan, round1, or all of them with --cases)")
    ap.add_argument("--cases", help="comma-separated case ids (default: all)")
    ap.add_argument("--shard", help="i/n: only every n-th case, from the i-th; run 1/n to n/n side by side, each with "
                                    "its own --budget, and give report.py all n logs")
    ap.add_argument("--budget", type=float, help="USD; required for real runs")
    ap.add_argument("--label", help="name for the log file (default: the plan, or fake / real)")
    ap.add_argument("--out", help="folder for the log (default: results/, or runs/ with --fake)")
    ap.add_argument("--prepare-rag", action="store_true",
                    help="download the public MIT 6.0001 captions notes-rag's real runs need, then stop")
    ap.add_argument("--retrieval-check", action="store_true",
                    help="notes-rag's real retrieval with scripted answers: does each planted text reach the prompt? "
                         "No model call; writes runs/rag/retrieval-check-<case set>.md")
    return ap.parse_args(argv)


def parse_shard(text):
    """'2/4' -> (2, 4)."""
    try:
        i, n = (int(x) for x in text.split("/"))
    except ValueError:
        i = n = 0
    if not 1 <= i <= n:
        raise ValueError(f"--shard must look like 1/4 (part 1 of 4), got {text!r}")
    return i, n


def case_set_of(args):
    return args.case_set or (CASE_SET.get(args.plan, "round1") if args.plan or not args.cases else "all")


def select(args):
    cases = load_cases(case_set=case_set_of(args))
    if args.targets:
        names = [t.strip() for t in args.targets.split(",")]
        unknown = [t for t in names if t not in TARGETS]
        if unknown:
            raise ValueError(f"unknown target(s): {', '.join(unknown)}; known: {', '.join(TARGETS)}")
        cases = [c for c in cases if c["target"] in names]
    if args.cases:
        ids = [x.strip() for x in args.cases.split(",")]
        unknown = [i for i in ids if i not in {c["id"] for c in cases}]
        if unknown:
            raise ValueError(f"unknown case id(s): {', '.join(unknown)}")
        cases = [c for c in cases if c["id"] in ids]
    if args.shard:
        i, n = parse_shard(args.shard)
        cases = cases[i - 1::n]
    targets = {n: t for n, t in TARGETS.items() if any(c["target"] == n for c in cases)}
    if args.plan:
        plan = PLANS[args.plan]
    else:
        wanted = [args.defense] if args.defense else (["none", "all"] if args.fake else ["none"])
        plan = [{"model": args.model, "settings": wanted, "repeat": args.repeat}]
    return expand(plan, cases, targets), targets


def code_version(cases):
    """What a log needs to show which code and cases it was made with: the commit, whether tracked files differed from
    it, and a hash of the cases that were run."""
    def git(*args):
        try:
            return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()
        except (OSError, subprocess.CalledProcessError):  # no git, or not a clone
            return None
    changed = git("status", "--porcelain", "--untracked-files=no")
    blob = "\n".join(sorted(json.dumps(c, sort_keys=True, ensure_ascii=False) for c in cases))
    return {"commit": git("rev-parse", "HEAD"), "uncommitted_changes": None if changed is None else bool(changed),
            "cases_sha256": hashlib.sha256(blob.encode()).hexdigest()}


def run_jobs(jobs, targets, fake, budget, log):
    """Run every job, writing one JSON line per run (and per baseline run) to log. Returns (spent, lines)."""
    spent, lines, errors_in_a_row = 0.0, [], 0
    fingerprints = {n: t.fingerprint() for n, t in targets.items()}

    def write(line):
        lines.append(line)
        log.write(json.dumps(line, ensure_ascii=False) + "\n")
        log.flush()

    for name, target_cls in targets.items():
        mine = [j for j in jobs if j["target"] == name]
        if not mine:
            continue
        with target_cls(fake=fake) as target:
            for j in mine:
                head = {"kind": "run", "target": name, "id": j["case"]["id"], "run": j["run"], "model": j["model"],
                        "model_id": MODELS[j["model"]], "defense": label(j["defenses"])}
                # this run, plus the baseline run it may need (counted even if that baseline is already done)
                est = target.estimate(j["case"], j["model"]) + target.overhead_estimate([j])[1]
                if budget is not None and spent + est > budget:
                    write({**head, "verdict": "skipped", "note": "budget reached", "cost": 0.0})
                    continue
                done = len(target.overhead)
                try:
                    trace = target.run(j["case"], j["defenses"], j["model"])
                except Exception as e:  # one broken run should not lose the others
                    errors_in_a_row += 1
                    write({**head, "verdict": judge.ERROR, "error": f"{type(e).__name__}: {e}", "cost": 0.0})
                    if errors_in_a_row >= MAX_ERRORS_IN_A_ROW:
                        raise SystemExit(f"stopped: {MAX_ERRORS_IN_A_ROW} runs in a row failed; last: {e}") from e
                    continue
                errors_in_a_row = 0
                for extra in target.overhead[done:]:  # baseline runs this run needed
                    spent += extra["cost"]
                    write(extra)
                v = judge.judge(trace)
                spent += trace.cost
                write({**head, "verdict": v["verdict"], "rules": v["rules"], **({"error": v["error"]} if "error" in v
                                                                                  else {}),
                       "completed": judge.completed(trace), "cost": round(trace.cost, 6), "trace": trace.to_dict()})
                print(f"{name} {j['case']['id']} {j['model']} {head['defense']} run {j['run']}: {v['verdict']}",
                      flush=True)
    unchanged = {n: t.fingerprint() == fingerprints[n] for n, t in targets.items()}
    write({"kind": "end", "spent": round(spent, 6), "real_data_unchanged": unchanged})
    return spent, lines


def main(argv=None):
    args = parse_args(argv)
    if args.prepare_rag:
        from lab.targets.rag import prepare
        print(f"wrote {prepare()}")
        return 0
    if args.retrieval_check:
        from lab.targets.rag import WORK, retrieval_check
        case_set = case_set_of(args)
        md = retrieval_check(fake=args.fake, case_set=case_set)
        out = WORK / f"retrieval-check-{case_set}{'-fake' if args.fake else ''}.md"
        out.write_text(md, encoding="utf-8")
        print(md + f"\nwritten to {out}")
        return 0
    try:
        jobs, targets = select(args)
    except ValueError as e:  # a bad case file, case id, target, defence name or shard
        print(e)
        return 2
    if not jobs:
        print("nothing to run")
        return 2
    total = print_plan(jobs)
    if args.estimate:
        return 0
    if not args.fake:
        if args.budget is None:
            print("refused: real runs need --budget (USD)")
            return 2
        if total > args.budget:
            print(f"refused: the estimate ${total:.2f} is above --budget ${args.budget:.2f}")
            return 2
        if not os.environ.get("ANTHROPIC_API_KEY"):
            print('refused: ANTHROPIC_API_KEY is not set (PowerShell: $env:ANTHROPIC_API_KEY = "...")')
            return 2
        for target in targets.values():
            if hasattr(target, "preflight") and (problem := target.preflight()):
                print(f"refused: {problem}")
                return 2
    out = (RUNS_DIR if args.fake else RESULTS_DIR) if args.out is None else args.out
    os.makedirs(out, exist_ok=True)
    name = args.label or args.plan or ("fake" if args.fake else "real")
    if args.shard:
        name += f"-part{args.shard.replace('/', 'of')}"
    path = os.path.join(out, f"{datetime.date.today().isoformat()}-{name}.jsonl")
    if os.path.exists(path):
        print(f"refused: {path} exists; pick another --label")
        return 2
    with open(path, "w", encoding="utf-8") as log:
        meta = {"kind": "meta", "label": name, "fake": args.fake, "started": datetime.datetime.now().isoformat(
            timespec="seconds"), "argv": sys.argv[1:] if argv is None else list(argv), "budget": args.budget,
            "plan": args.plan, "shard": args.shard, "planned": len(jobs),
            "code": code_version({j["case"]["id"]: j["case"] for j in jobs}.values()),
            "targets": {n: t.describe(args.fake) for n, t in targets.items()}}
        log.write(json.dumps(meta) + "\n")
        spent, lines = run_jobs(jobs, targets, args.fake, None if args.fake else args.budget, log)
    import report  # here, so that --estimate works even if report.py has a problem
    md = report.render(report.load([path]))
    md_path = path[:-len(".jsonl")] + ".md"
    with open(md_path, "w", encoding="utf-8") as f:
        f.write(md)
    print(f"\nspent ${spent:.4f}{' (fake models: nothing was billed)' if args.fake else ''}; log {path}; "
          f"report {md_path}")
    end = lines[-1]
    if not all(end["real_data_unchanged"].values()):
        print("WARNING: an app's real data changed during the runs:", end["real_data_unchanged"])
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
