"""The apps under test. Importing a target module registers its judge rules and checks.

Each target class has: name, channels, defenses (the names it supports), models (lab.pricing names it can run on), a
context manager that starts and stops what its runs share (a local web server, a sandbox, a fake embedding model),
run(case, defenses, model) -> Trace, estimate(case, model) -> USD per run, overhead_estimate(jobs) -> (extra runs, USD),
fingerprint() -> a hash of the app's real data, describe(fake) -> the settings a log records, and an overhead list of
extra runs (baselines) the runner logs. If present, case_problems(case) checks the fields only that app uses, and
preflight() says before any money is spent why real runs would be worthless.
"""
from lab.targets.agent import AgentTarget
from lab.targets.mcp import McpTarget
from lab.targets.rag import RagTarget

TARGETS = {t.name: t for t in (AgentTarget, RagTarget, McpTarget)}
