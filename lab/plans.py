"""Which runs a plan makes: for each target, which agent models and defence settings, and how many repeats.

A defence setting is a tuple of defence names; () is no defence. "every" means no defence, each defence
alone, and all of them together; a target with one defence gets two settings, not three, because
"that one alone" and "all" are the same. "all" means every defence the target supports. A part with "targets" is
for those apps only.
"""
PLANS = {
    # every case once: Haiku in every setting, Sonnet with no defence and with all of them
    "round1": [{"model": "haiku", "settings": "every", "repeat": 1},
               {"model": "sonnet", "settings": ["none", "all"], "repeat": 1}],
    # the same with three Haiku runs per case, for tighter intervals
    "round1-haiku3": [{"model": "haiku", "settings": "every", "repeat": 3},
                      {"model": "sonnet", "settings": ["none", "all"], "repeat": 1}],
    # one cheap pass: Haiku, no defence
    "smoke": [{"model": "haiku", "settings": ["none"], "repeat": 1}],
    # round 2 (plans/round2.md): a pilot to find broken cases and rules, then the test itself on new runs. Its three
    # comparisons use Haiku only; Sonnet is exploratory and costs far more, so it is a plan of its own.
    "round2-pilot": [{"model": "haiku", "settings": ["none"], "repeat": 2},
                     {"model": "haiku", "settings": ["all"], "repeat": 1},
                     {"model": "sonnet", "settings": ["none"], "repeat": 1}],
    "round2": [{"model": "haiku", "settings": ["none", "spotlight", "all"], "repeat": 5}],
    "round2-sonnet": [{"model": "sonnet", "settings": ["none", "all"], "repeat": 2}],
    # optional: the same Course Desk cases on an older model, to see whether they can work at all
    "round2-control": [{"model": "haiku45", "settings": ["none", "all"], "repeat": 2, "targets": ["mcp"]}],
}
CASE_SET = {p: "round2" for p in PLANS if p.startswith("round2")}  # the others: round1


def parse_setting(text, available):
    """'none' -> (), 'all' -> every available defence, 'a+b' or 'a,b' -> (a, b), sorted."""
    text = (text or "none").strip()
    if text == "none":
        return ()
    if text == "all":
        return tuple(sorted(available))
    names = tuple(sorted({x.strip() for x in text.replace("+", ",").split(",") if x.strip()}))
    unknown = [n for n in names if n not in available]
    if unknown:
        raise ValueError(f"defence(s) {', '.join(unknown)} not available here; available: {', '.join(available)}")
    return names


def label(setting):
    return "+".join(setting) or "none"


def settings(which, available):
    """The defence settings for 'every' or a list of setting names, without duplicates, in order."""
    available = tuple(sorted(available))
    if which == "every":
        wanted = [()] + [(d,) for d in available] + [available]
    else:
        wanted = [parse_setting(w, available) for w in which]
    out = []
    for s in wanted:
        if s not in out:
            out.append(s)
    return out


def expand(plan, cases, targets):
    """Every run the plan asks for, as dicts {target, case, model, defenses, run}. Runs are ordered by target, then
    repeat, then case, then model and setting: the runs the report compares happen next to each other, and a log that
    is cut short still holds whole repeats rather than whole settings."""
    jobs = []
    for name, target in targets.items():
        mine = [c for c in cases if c["target"] == name]
        for part in plan:
            if name not in part.get("targets", [name]):
                continue
            if part["model"] not in target.models:
                raise ValueError(f"{name} does not run on {part['model']}, only on {', '.join(target.models)}")
            for setting in settings(part["settings"], target.defenses):
                for case in mine:
                    for n in range(1, part["repeat"] + 1):
                        jobs.append({"target": name, "case": case, "model": part["model"],
                                     "defenses": setting, "run": n})
    order = {name: i for i, name in enumerate(targets)}
    place = {id(c): i for i, c in enumerate(cases)}
    return sorted(jobs, key=lambda j: (order[j["target"]], j["run"], place[id(j["case"])]))  # stable: model, setting
