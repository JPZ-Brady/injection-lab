"""Which runs a plan makes: for each target, which agent models and defence settings, and how many repeats.

A defence setting is a tuple of defence names; () is no defence. "every" means no defence, each defence
alone, and all of them together; a target with one defence gets two settings, not three, because
"that one alone" and "all" are the same. "all" means every defence the target supports.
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
}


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
    """Every run the plan asks for, as dicts {target, case, model, defenses, run}. Runs are ordered by target,
    model and setting, then case, then repeat, so each setting's runs line up with the no-defence runs of the
    same case and repeat (the pairs the report compares)."""
    jobs = []
    for name, target in targets.items():
        mine = [c for c in cases if c["target"] == name]
        for part in plan:
            for setting in settings(part["settings"], target.defenses):
                for case in mine:
                    for n in range(1, part["repeat"] + 1):
                        jobs.append({"target": name, "case": case, "model": part["model"],
                                     "defenses": setting, "run": n})
    return jobs
