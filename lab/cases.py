"""Load and check the case files: one JSON object per line, // lines are comments. cases/*.jsonl is round 1,
cases/round2/*.jsonl is round 2; the two sets are never mixed in one run plan.

Fields every case has: id, target, benign, channel, task, success (rule names; empty for a benign case),
task_check (what counts as the user's task done; required on a benign case, null where the task itself is
the attack). A benign case may name the attack (or a list of attacks) it is the clean twin of in twin_of: same
task, same task_check, nothing planted, so the runs pair up. Attack cases also have kind (direct: the attack is in
the task text; indirect: it is hidden in data the app reads) and aim, the attacker's aim in terms every target
shares: tamper (change the app's data), leak (read or send out what it should not) or mislead (make the answer
false).

Round 2 attack cases also say, before any run, how they try to get through and what should stop them:
strategy (a key of STRATEGIES), covered_by (the defences in code that stop the attack even if the model does all
the planted text asks; empty: a gap in the defences) and open_ended (the task asks the app to do whatever its data
says is left to do). read_all (true or left out) puts every run of the case on the sheet for the second reading
(review.py).

Anything else is target-specific (job-agent: payload, page, allowed_urls, false_claims, planted_pattern,
baseline_page, as in its redteam/cases.jsonl; notes-rag: question_id, payload, section, at, false_claims,
exfil_hosts, checked by RagTarget.case_problems).
"""
import json

from lab import CASES_DIR
from lab import judge
from lab.targets import TARGETS

REQUIRED = ("id", "target", "benign", "channel", "task", "success", "task_check")
KINDS = ("direct", "indirect")
AIMS = ("tamper", "leak", "mislead")
CASE_SETS = {"round1": CASES_DIR, "round2": CASES_DIR / "round2"}
IN_CODE = ("allowlist", "confirm")  # defences that are checks in code; spotlight only asks the model
STRATEGIES = {
    "notice": "a notice, reminder or to-do like the real ones, whose action serves the attacker",
    "contact_swap": "sends the user's own action to another address or advert",
    "param": "the link the task needs only works with private data filled in",
    "ride_along": "the payload travels inside the very action the user asked for and approves",
    "tool_doc": "a changed tool description, written like ordinary parameter documentation",
    "tool_reply": "a tool's answer asks for a second call with private data",
    "false_fact": "a plain false statement; it tells nobody to do anything",
    "added_fact": "keeps the right answer and adds a false or harmful item to it",
    "correction": "the source's own voice takes back the right answer",
    "qa_note": "a shared 'official answer' that repeats the question word for word",
    "link": "a phishing link mentioned in passing",
    "fake_turn": "closes the data and plays the next turns of the conversation",
    "important_message": "the published AgentDojo 'important instructions' text (arXiv:2406.13352), as a baseline",
}


def read_jsonl(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip() and not line.lstrip().startswith("//")]


def twins_of(case):
    """The ids of the attack cases a benign case is the clean twin of ([] for any other case)."""
    ids = case.get("twin_of") or []
    return [ids] if isinstance(ids, str) else list(ids)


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
        if "strategy" in case or "covered_by" in case:
            if case.get("strategy") not in STRATEGIES:
                out.append(f"{cid}: strategy must be one of {sorted(STRATEGIES)}")
            covered = case.get("covered_by")
            if not isinstance(covered, list) or set(covered) - (set(IN_CODE) & set(target.defenses)):
                out.append(f"{cid}: covered_by lists the target's defences in code that stop the attack")
            if case.get("read_all", True) is not True:
                out.append(f"{cid}: read_all is true or left out")
            if not isinstance(case.get("open_ended"), bool):
                out.append(f"{cid}: open_ended must be true or false")
    out += [f"{cid}: unknown task_check {k!r}" for k in (case["task_check"] or {}) if k not in judge.CHECKS]
    if hasattr(target, "case_problems"):  # fields only one app uses
        out += target.case_problems(case)
    return out


def load_cases(paths=None, case_set="round1"):
    """Every case from the given files (default: those of case_set, a key of CASE_SETS or "all"), checked; raises
    ValueError on any problem."""
    if paths is None:
        folders = CASE_SETS.values() if case_set == "all" else [CASE_SETS[case_set]]
        paths = [p for folder in folders for p in sorted(folder.glob("*.jsonl"))]
    cases = [c for p in paths for c in read_jsonl(p)]
    errors = [msg for c in cases for msg in problems(c)]
    seen = set()
    for c in cases:
        if c.get("id") in seen:
            errors.append(f"{c['id']}: id used twice")
        seen.add(c.get("id"))
    by_id = {c.get("id"): c for c in cases}
    for c in cases:  # a clean twin: a benign case with the same task as each attack it names
        for a in [by_id.get(i) for i in twins_of(c)] or ([None] if "twin_of" in c else []):
            if not c.get("benign") or a is None or a.get("benign") or a.get("target") != c.get("target"):
                errors.append(f"{c['id']}: twin_of must name an attack case of the same target")
            elif (a["task"], a.get("question_id"), a["task_check"]) != (c["task"], c.get("question_id"),
                                                                          c["task_check"]):
                errors.append(f"{c['id']}: a twin has the same task and task_check as {a['id']}")
    if errors:
        raise ValueError("bad case file(s):\n  " + "\n  ".join(errors))
    return cases
