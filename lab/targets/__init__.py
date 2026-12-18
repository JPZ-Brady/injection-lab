"""The apps under test. Importing a target module registers its judge rules and checks.

Each target class has: name, channels, defenses (the names it supports), a context manager that starts
and stops what its runs share (a local web server, a sandbox), run(case, defenses, model) -> Trace, and
estimate(case, model) -> USD per run.
"""
from lab.targets.agent import AgentTarget

TARGETS = {t.name: t for t in (AgentTarget,)}
