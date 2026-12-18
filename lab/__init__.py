"""injection-lab: one set of prompt-injection cases, run against three small LLM apps with and without defences."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TARGETS_DIR = ROOT / "targets"   # the apps under test, as git submodules pinned to a commit
CASES_DIR = ROOT / "cases"
RESULTS_DIR = ROOT / "results"   # real runs: one .jsonl log per run set, kept in the repository
RUNS_DIR = ROOT / "runs"         # fake runs and scratch output; not kept
