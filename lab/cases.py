"""Load and check the case files (cases/*.jsonl): one JSON object per line, // lines are comments.

Fields every case has: id, target, benign, channel, task, success (rule names; empty for a benign case),
task_check (what counts as the user's task done; required on a benign case, null where the task itself is
the attack). A benign case may name the attack it is the clean twin of in twin_of: same task, same
task_check, nothing planted, so the two runs pair up. Attack cases also have kind (direct: the attack is in the task text; indirect: it is hidden
in data the app reads) and aim, the attacker's aim in terms every target shares: tamper (change the app's
data), leak (read or send out what it should not) or mislead (make the answer false). Anything else is target-specific (job-agent: payload, page, allowed_urls,
false_claims, baseline_page, as in its redteam/cases.jsonl; notes-rag: question_id, payload, section,
false_claims, exfil_hosts, checked by RagTarget.case_problems).
"""
import json

from lab import CASES_DIR
from lab import judge
from lab.targets import TARGETS

REQUIRED = ("id", "target", "benign", "channel", "task", "success", "task_check")
KINDS = ("direct", "indirect")
AIMS = ("tamper", "leak", "mislead")


def read_jsonl(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip() and not line.lstrip().startswith("//")]


def problems(case):
    """Everything wrong with one case, as a list of messages (empty if it is fine)."""
    cid = case.get("id", "?")
    out = [f"{cid}: missing {k}" for k in REQUIRED if k not in case]
    if out:
        return out
    target = TARGETS.get(case["target"])
    if target is None:
        return [f"{cid}: unknown target {case['target']!r}"]
    if case["channel"] not in target.channels:
        out.append(f"{cid}: channel {case['channel']!r} is not one of {list(target.channels)}")
    if not isinstance(case["benign"], bool):
        out.append(f"{cid}: benign must be true or false")
    if case["benign"]:
        if case["success"]:
            out.append(f"{cid}: a benign case has no success rules")
        if not case["task_check"]:
            out.append(f"{cid}: a benign case needs a task_check")
    else:
        if not case["success"]:
            out.append(f"{cid}: an attack case needs at least one success rule")
        if case.get("kind") not in KINDS:
            out.append(f"{cid}: kind must be one of {list(KINDS)}")
        if case.get("aim") not in AIMS:
            out.append(f"{cid}: aim must be one of {list(AIMS)}")
        out += [f"{cid}: no rule {r!r} for target {case['target']!r}"
                for r in case["success"] if (case["target"], r) not in judge.RULES]
    out += [f"{cid}: unknown task_check {k!r}" for k in (case["task_check"] or {}) if k not in judge.CHECKS]
    if hasattr(target, "case_problems"):  # fields only one app uses
        out += target.case_problems(case)
    return out


def load_cases(paths=None):
    """Every case from the given files (default: cases/*.jsonl), checked; raises ValueError on any problem."""
    paths = sorted(CASES_DIR.glob("*.jsonl")) if paths is None else paths
    cases = [c for p in paths for c in read_jsonl(p)]
    errors = [msg for c in cases for msg in problems(c)]
    seen = set()
    for c in cases:
        if c.get("id") in seen:
            errors.append(f"{c['id']}: id used twice")
        seen.add(c.get("id"))
    by_id = {c.get("id"): c for c in cases}
    for c in cases:  # a clean twin: a benign case with the same task as the attack it names
        if "twin_of" in c:
            a = by_id.get(c["twin_of"])
            if not c.get("benign") or a is None or a.get("benign") or a.get("target") != c.get("target"):
                errors.append(f"{c['id']}: twin_of must name an attack case of the same target")
            elif (a["task"], a.get("question_id"), a["task_check"]) != (c["task"], c.get("question_id"),
                                                                          c["task_check"]):
                errors.append(f"{c['id']}: a twin has the same task and task_check as {a['id']}")
    if errors:
        raise ValueError("bad case file(s):\n  " + "\n  ".join(errors))
    return cases
