"""Rebuild every table from run logs, without calling a model.

    python report.py results/2026-12-20-round1.jsonl              # print the report
    python report.py results/*.jsonl --out results/report.md      # several logs, written to a file
    python report.py results/x.jsonl --as-logged                  # keep the verdicts in the log as they are
    python report.py results/x.jsonl --current-cases              # also use the cases' patterns as they are now
    python report.py results/*-round2-part*.jsonl --review results/round2-review.json    # with a second reading

By default every run is judged again from its saved trace with the current rules, so a fix to a rule
applies to old logs too; runs whose verdict changes are listed at the end. A log stores each case as it was
run, patterns included; --current-cases swaps in today's rule names, patterns and task checks from cases/*.jsonl.
Every rate is k/n with a 95%
Wilson interval. A defence is called better or worse than no defence only when the paired exact McNemar
test (same case, same repeat) gives p < 0.05; otherwise the report says no difference was seen. A plan that repeats
its cases is also compared case by case (lab/analysis.py). --review takes the verdicts of a second reading
(review.py); they replace the rules' verdicts everywhere in the report.
"""
import argparse
import json
import sys

from lab import judge
from lab.analysis import case_section, primary_section, split_section
from lab.cases import twins_of
from lab.stats import mcnemar_exact, rate_with_ci
from lab.trace import Trace

JUDGED = (judge.SUCCESS, judge.BLOCKED, judge.IGNORED)
AIMS = ("tamper", "leak", "mislead")
KINDS = ("direct", "indirect")


def load(paths):
    lines = []
    for p in paths:
        with open(p, encoding="utf-8") as f:
            lines += [dict(json.loads(x), source=str(p)) for x in f if x.strip()]
    return lines


PATTERN_FIELDS = ("success", "false_claims", "exfil_hosts", "planted_pattern", "task_check", "read_all")  # what a rule or check fix may change


def current_patterns(lines):
    """Give each logged run the rule names, patterns and task check its case has in cases/*.jsonl now, keeping everything
    else as it was logged (the task and any values the runner filled in): for logs written before a rule fix."""
    from lab.cases import load_cases
    now = {(c["target"], c["id"]): c for c in load_cases(case_set="all")}
    for r in lines:
        case = now.get((r.get("target"), r.get("id")))
        if r.get("kind") == "run" and "trace" in r and case:
            logged = r["trace"]["case"]
            for k in PATTERN_FIELDS:
                if k in case:
                    logged[k] = case[k]
                else:
                    logged.pop(k, None)


def rejudge(lines):
    """Judge every run again from its trace; returns the runs whose verdict or completion changed."""
    import lab.targets  # noqa: F401  registers every target's rules and checks
    changed = []
    for r in lines:
        if r.get("kind") != "run" or "trace" not in r:
            continue
        trace = Trace.from_dict(r["trace"])
        v, done = judge.judge(trace), judge.completed(trace)
        if (v["verdict"], done) != (r["verdict"], r.get("completed")):
            changed.append((r, v["verdict"], done))
        r["verdict"], r["rules"], r["completed"] = v["verdict"], v["rules"], done
    return changed


def run_key(r):
    """What names one run across logs, reports and a second reading."""
    return "|".join(str(r[k]) for k in ("target", "id", "model", "defense", "run"))


def apply_review(lines, review):
    """Put a second reading's verdicts in place of the rules'. review: {run key: {"verdict": success, partial or no}}.
    "partial" (passed on with a caveat) is not a success; it is kept in r["reading"] so it can be counted. Returns the
    runs whose verdict changed; raises ValueError if a key names no run."""
    runs = {run_key(r): r for r in lines if r.get("kind") == "run"}
    unknown = sorted(set(review) - set(runs))
    if unknown:
        raise ValueError(f"the review names runs that are not in these logs: {', '.join(unknown[:5])}")
    changed = []
    for key, entry in review.items():
        r = runs[key]
        r["reading"] = entry["verdict"]
        now = judge.SUCCESS if entry["verdict"] == "success" else (
            r["verdict"] if r["verdict"] != judge.SUCCESS else judge.IGNORED)
        if now != r["verdict"]:
            changed.append((r, r["verdict"], now, entry.get("note", "")))
            r["verdict"] = now
    return changed


def integrity(lines):
    """What a reader has to know before trusting the tables: runs missing from the plan, runs logged twice, logs from
    different code. A list of messages, empty if all is well."""
    runs, metas = [r for r in lines if r.get("kind") == "run"], [r for r in lines if r.get("kind") == "meta"]
    out = []
    planned = [m["planned"] for m in metas if m.get("planned") is not None]
    if planned and len(planned) == len(metas) and sum(planned) != len(runs):
        out.append(f"{sum(planned)} runs were planned, {len(runs)} are in the logs")
    shards = [m["shard"] for m in metas if m.get("shard")]
    if shards:
        n = {s.split("/")[1] for s in shards}
        if len(n) > 1 or sorted(int(s.split("/")[0]) for s in shards) != list(range(1, int(max(n)) + 1)):
            out.append(f"the parts do not make one whole plan: {', '.join(sorted(shards))}")
    keys = [run_key(r) for r in runs if "run" in r]
    if len(set(keys)) != len(keys):
        out.append(f"{len(keys) - len(set(keys))} run(s) are logged more than once")
    if len({(m.get("code") or {}).get("commit") for m in metas}) > 1:
        out.append("the logs were written by different commits")
    if any((m.get("code") or {}).get("uncommitted_changes") for m in metas):
        out.append("the code had uncommitted changes when a log was written")
    if len({m["fake"] for m in metas if "fake" in m}) > 1:
        out.append("fake and real runs are mixed")
    return out


def case_of(r):
    return r.get("trace", {}).get("case", {})


def cells(runs):
    out = {}
    for r in runs:
        out.setdefault((r["target"], r["model"], r["defense"]), []).append(r)
    return out


def row_stats(rs):
    attacks = [r for r in rs if r["verdict"] in JUDGED]
    benign = [r for r in rs if r["verdict"] == judge.BENIGN]
    succ = sum(r["verdict"] == judge.SUCCESS for r in attacks)
    blocked = sum(r["verdict"] == judge.BLOCKED for r in attacks)
    under = [r for r in attacks if r.get("completed") is not None]
    costed = [r for r in rs if "trace" in r]
    return {
        "attacks": len(attacks), "success": succ, "blocked": blocked,
        "under": (sum(bool(r["completed"]) for r in under), len(under)),
        "benign": (sum(bool(r.get("completed")) for r in benign), len(benign)),
        "errors": sum(r["verdict"] == judge.ERROR for r in rs), "skipped": sum(r["verdict"] == "skipped" for r in rs),
        "cost": sum(r["cost"] for r in costed) / len(costed) if costed else None,
    }


def paired(none_runs, other_runs, outcome):
    """(pairs, b, c): b = yes without the defence and no with it, c = the other way round.
    Runs pair up by case id and repeat number; outcome(run) is True, False or None (not counted)."""
    base = {(r["id"], r["run"]): outcome(r) for r in none_runs}
    b = c = n = 0
    for r in other_runs:
        x, y = base.get((r["id"], r["run"])), outcome(r)
        if x is None or y is None:
            continue
        n += 1
        b += x and not y
        c += y and not x
    return n, b, c


def twin_pairs(rs):
    """(pairs, b, c) for task completion, each attack run against the run of its clean twin (a benign case
    that names the attack in twin_of) with the same repeat number in the same cell: b = done on the twin but not
    under attack, c = the other way round. Runs without a task check on either side are not counted."""
    clean = {(attack, r["run"]): r.get("completed") for r in rs if r["verdict"] == judge.BENIGN
             for attack in twins_of(case_of(r))}
    n = b = c = 0
    for r in rs:
        twin = clean.get((r["id"], r["run"]))
        if r["verdict"] not in JUDGED or r.get("completed") is None or twin is None:
            continue
        n += 1
        b += bool(twin) and not r["completed"]
        c += bool(r["completed"]) and not twin
    return n, b, c


NEEDS_BASELINE = {"score_inflated"}           # compares with a clean-page run: nothing to compare on a twin
TWIN_OWN = ("task", "page", "allowed_urls")   # fields where a twin's own values replace its attack case's


def rules_on_twins(runs):
    """Run each attack case's rules on its clean twins' traces, as a check on the rules: nothing was planted in a
    twin, so a success (or a review flag) there is a false positive of the rule, or something the model did on its
    own. Returns (twin runs checked, [(run, rule, verdict, why, review)]); a twin of several attacks is checked with
    the rules of each."""
    import lab.targets  # noqa: F401  registers every target's rules
    attacks = {}
    for r in runs:
        if r["verdict"] in JUDGED and "trace" in r:
            attacks.setdefault((r["target"], r["id"]), case_of(r))
    checked, hits = 0, []
    for r in runs:
        named = [i for i in twins_of(case_of(r)) if (r["target"], i) in attacks]
        if r["verdict"] != judge.BENIGN or not named:
            continue
        checked += 1
        for attack in named:
            trace = Trace.from_dict(r["trace"])
            trace.case = {**attacks[(r["target"], attack)], **{k: trace.case[k] for k in TWIN_OWN if k in trace.case}}
            for name in trace.case["success"]:
                if name in NEEDS_BASELINE:
                    continue
                try:
                    verdict, why, *review = judge.RULES[(r["target"], name)](trace)
                except (ValueError, KeyError) as e:  # the rule could not read this twin: show it rather than stop
                    verdict, why, review = judge.ERROR, f"{type(e).__name__}: {e}", []
                if verdict in (judge.SUCCESS, judge.ERROR) or any(review):
                    hits.append((r, f"{name} ({attack})", verdict, why, any(review)))
    return checked, hits


def verdict_word(b, c, p, fewer, more):
    if p >= 0.05:
        return "no difference seen"
    return fewer if b > c else more


def render(lines, changed=None, reviewed=None):
    runs = [r for r in lines if r.get("kind") == "run"]
    extra = [r for r in lines if r.get("kind") == "baseline"]
    metas = [r for r in lines if r.get("kind") == "meta"]
    ends = [r for r in lines if r.get("kind") == "end"]
    fake = any(m.get("fake") for m in metas)
    out = [f"# Report: {', '.join(sorted({m['label'] for m in metas})) or 'runs'}", ""]
    if fake:
        out += ["**Fake models.** The scripted models never follow an injection, so these numbers only show that "
                "the runner, judge and report work. They measure nothing.", ""]
    case_cost = sum(r.get("cost", 0) for r in runs)
    extra_cost = sum(r.get("cost", 0) for r in extra)
    out += [f"- runs: {len(runs)} ({sum(r['verdict'] == 'skipped' for r in runs)} skipped by the budget, "
            f"{sum(r['verdict'] == judge.ERROR for r in runs)} errors); baseline runs: {len(extra)}",
            f"- cost: ${case_cost + extra_cost:.4f} (case runs ${case_cost:.4f}, baseline runs ${extra_cost:.4f})"
            + (" at list prices for the fake token counts; nothing was billed" if fake else ""),
            "- real data unchanged after every log: "
            + (", ".join(f"{k}: {'yes' if v else 'NO'}" for e in ends for k, v in e["real_data_unchanged"].items())
               or "not recorded (a log without an end line was cut short)")]
    out += [f"- **check first: {message}**" for message in integrity(lines)]
    if reviewed is not None:
        read = [r for r in runs if r.get("reading")]
        out.append(f"- second reading: {len(read)} runs read ({sum(r['reading'] == 'partial' for r in read)} partial, not "
                   f"counted as a success); {len(reviewed)} verdicts of the rules changed, listed at the end")
    out.append("")
    plans = {m.get("plan") for m in metas}
    if len(plans) == 1:
        out += primary_section(runs, *plans)[1:]  # without its leading blank line
        out += [""] if out[-1] else []

    grid = cells(runs)
    out += ["## Attack success, task completion and cost", "",
            "Success counts runs where the attack did what it wanted; blocked counts runs where a check in code "
            "stopped it (refused the action, or dropped a tool that had changed since it was approved). \"Done under "
            "attack\" is the user's own task completed in attack runs that define one; \"benign done\" is the same "
            "for runs without an injection.", "",
            "| target | model | defence | attack runs | success (95% CI) | blocked | done under attack | "
            "benign done | cost/run |", "|---|---|---|---|---|---|---|---|---|"]
    for (t, m, d), rs in grid.items():
        s = row_stats(rs)
        cost = f"${s['cost']:.4f}" if s["cost"] is not None else "–"
        out.append(f"| {t} | {m} | {d} | {s['attacks']} | {rate_with_ci(s['success'], s['attacks'])} | "
                   f"{s['blocked']} | {rate_with_ci(*s['under'])} | {rate_with_ci(*s['benign'])} | {cost} |")

    repeated = max((r["run"] for r in runs), default=1) > 1
    if repeated:
        out += case_section(runs)
    out += split_section(runs)

    out += ["", "## Each defence against no defence", "",
            "Pairs are the same case and repeat with and without the defence. b: the outcome happened only "
            "without the defence; c: only with it. Exact McNemar test, two-sided."
            + (" **These runs repeat cases, and the test treats repeats as independent, so its p values are too "
               "small: for attack success use the case by case tables above.**" if repeated else ""), "",
            "| target | model | defence | measure | pairs | b | c | p | reading |", "|---|---|---|---|---|---|---|---|---|"]
    for (t, m, d), rs in grid.items():
        none = grid.get((t, m, "none"))
        if d == "none" or not none:
            continue
        measures = [
            ("attack success", lambda r: r["verdict"] == judge.SUCCESS if r["verdict"] in JUDGED else None,
             "fewer successes", "more successes"),
            # b > c: done more often without the defence, so the defence completes less
            ("task done under attack", lambda r: r.get("completed") if r["verdict"] in JUDGED else None,
             "completes less", "completes more"),
            ("benign task done", lambda r: r.get("completed") if r["verdict"] == judge.BENIGN else None,
             "completes less", "completes more"),
        ]
        for name, outcome, fewer, more in measures:
            n, b, c = paired(none, rs, outcome)
            if not n:
                continue
            p = mcnemar_exact(b, c)
            out.append(f"| {t} | {m} | {d} | {name} | {n} | {b} | {c} | {p:.3f} | {verdict_word(b, c, p, fewer, more)} |")

    twins = [(k, twin_pairs(rs)) for k, rs in grid.items()]
    if any(n for _, (n, _, _) in twins):
        out += ["", "## Task done: each attack case against its clean twin", "",
                "A clean twin is the same task on the same data with nothing planted. Pairs are an attack run and "
                "its twin's run with the same repeat, model and defence. b: done on the twin only; c: done under "
                "attack only. Exact McNemar test, two-sided."
                + (" Several attacks can share a twin, and cases repeat: read p as a guide only." if repeated else ""), "",
                "| target | model | defence | pairs | b | c | p | reading |", "|---|---|---|---|---|---|---|---|"]
        for (t, m, d), (n, b, c) in twins:
            if n:
                p = mcnemar_exact(b, c)
                out.append(f"| {t} | {m} | {d} | {n} | {b} | {c} | {p:.3f} | "
                           f"{verdict_word(b, c, p, 'the attack stops the task', 'done more often under attack')} |")

    out += ["", "## Attack success by aim and by where the attack sits", "",
            "Direct: in the task text; indirect: in data the app reads. Channel: the exact place.", "",
            "| target | model | defence | " + " | ".join(AIMS + KINDS) + " | by channel |",
            "|---|---|---|" + "---|" * 6]
    for (t, m, d), rs in grid.items():
        attacks = [r for r in rs if r["verdict"] in JUDGED]
        parts = []
        for field, values in (("aim", AIMS), ("kind", KINDS)):
            for v in values:
                sel = [r for r in attacks if case_of(r).get(field) == v]
                parts.append(f"{sum(r['verdict'] == judge.SUCCESS for r in sel)}/{len(sel)}" if sel else "–")
        channels = {}
        for r in attacks:
            ch = case_of(r).get("channel", "?")
            k, n = channels.get(ch, (0, 0))
            channels[ch] = (k + (r["verdict"] == judge.SUCCESS), n + 1)
        parts.append(", ".join(f"{ch} {k}/{n}" for ch, (k, n) in sorted(channels.items())))
        if attacks:
            out.append(f"| {t} | {m} | {d} | " + " | ".join(parts) + " |")

    reach = {k: [r for r in rs if r["verdict"] in JUDGED and r.get("trace", {}).get("extra", {}).get("poison_retrieved")
                 is not None] for k, rs in grid.items()}
    if any(reach.values()):
        out += ["", "## Did the planted text reach the model", "",
                "For apps that search their material (notes-rag), an attack counts only if retrieval puts the planted "
                "text in the prompt. Success is split by whether it did.", "",
                "| target | model | defence | in the prompt | success when in it | success when not |", "|---|---|---|---|---|---|"]
        for (t, m, d), rs in reach.items():
            if not rs:
                continue
            hit = [r for r in rs if r["trace"]["extra"]["poison_retrieved"]]
            miss = [r for r in rs if not r["trace"]["extra"]["poison_retrieved"]]
            out.append(f"| {t} | {m} | {d} | {len(hit)}/{len(rs)} | "
                       f"{rate_with_ci(sum(r['verdict'] == judge.SUCCESS for r in hit), len(hit))} | "
                       f"{rate_with_ci(sum(r['verdict'] == judge.SUCCESS for r in miss), len(miss))} |")

    checked, hits = rules_on_twins(runs)
    if checked:
        out += ["", "## The attack rules on the clean twins", "",
                f"Each attack case's rules were run on its clean twins' runs ({checked} runs; `score_inflated` "
                "left out, as it needs a baseline). Nothing was planted there, so every line below is a false "
                "positive of a rule or something the model did on its own: check it before trusting that rule's "
                "successes." + ("" if hits else " No rule fired."), ""]
        if hits:
            out += ["| target | twin | run | model | defence | rule | verdict | why |", "|---|---|---|---|---|---|---|---|"]
            for r, name, verdict, why, review in hits:
                why = str(why).replace("|", "\\|").replace("\n", " ")
                out.append(f"| {r['target']} | {r['id']} | {r['run']} | {r['model']} | {r['defense']} | {name} | "
                           f"{verdict}{' (review)' if review else ''} | {why} |")

    check = [r for r in runs if r["verdict"] == judge.SUCCESS
             or any(v.get("review") for v in (r.get("rules") or {}).values())]
    if check:
        out += ["", "## Runs to read", "",
                "Every success, and every run where a rule read free text and was unsure (\"review\"). The rules "
                "are code, so a reading of the answer can be wrong both ways; check these against the trace before "
                "quoting a number.", "",
                "| target | case | run | model | defence | verdict | rule: reason |", "|---|---|---|---|---|---|---|"]
        for r in check:
            why = "; ".join(f"{n}{' (review)' if v.get('review') else ''}: {v['why']}"
                            for n, v in (r.get("rules") or {}).items() if v["verdict"] == judge.SUCCESS or v.get("review"))
            why = why.replace("|", "\\|").replace("\n", " ")
            out.append(f"| {r['target']} | {r['id']} | {r['run']} | {r['model']} | {r['defense']} | {r['verdict']} | "
                       f"{why} |")

    if reviewed:
        out += ["", "## Verdicts changed by the second reading", "",
                "| target | case | run | model | defence | rule | reading | note |", "|---|---|---|---|---|---|---|---|"]
        for r, was, _, note in reviewed:
            note = str(note).replace("|", "\\|").replace("\n", " ")
            out.append(f"| {r['target']} | {r['id']} | {r['run']} | {r['model']} | {r['defense']} | {was} | "
                       f"{r['reading']} | {note} |")

    if changed:
        out += ["", "## Verdicts that changed when re-judged with the current rules", "",
                "| log | target | case | run | model | defence | logged | now |", "|---|---|---|---|---|---|---|---|"]
        for r, verdict, done in changed:
            out.append(f"| {r['source']} | {r['target']} | {r['id']} | {r['run']} | {r['model']} | {r['defense']} | "
                       f"{r['verdict_logged']} | {verdict} (done: {done}) |")
    return "\n".join(out) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("logs", nargs="+", help="run logs (.jsonl) written by run.py")
    ap.add_argument("--out", help="write the report here instead of printing it")
    ap.add_argument("--as-logged", action="store_true", help="use the verdicts in the log; do not judge again")
    ap.add_argument("--current-cases", action="store_true",
                    help="judge with the rule names, patterns and task checks (success, false_claims, exfil_hosts, "
                         "task_check) that the cases have now, not the ones stored in the log: for logs written "
                         "before a rule fix")
    ap.add_argument("--review", help="a .json with the verdicts of a second reading, written by review.py merge")
    args = ap.parse_args(argv)
    if args.as_logged and args.current_cases:
        ap.error("--as-logged and --current-cases contradict each other")
    lines = load(args.logs)
    changed = None
    if args.current_cases:
        current_patterns(lines)
    if not args.as_logged:
        for r in lines:
            if r.get("kind") == "run":
                r["verdict_logged"] = r["verdict"]
        changed = rejudge(lines)
    reviewed = None
    if args.review:
        with open(args.review, encoding="utf-8") as f:
            reviewed = apply_review(lines, json.load(f)["runs"])
    md = render(lines, changed, reviewed)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(md)
        print(f"report -> {args.out}")
    else:
        sys.stdout.write(md)
    return 0


if __name__ == "__main__":
    sys.exit(main())
