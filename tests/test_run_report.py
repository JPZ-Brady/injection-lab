"""run.py and report.py end to end with the fake models: no key, no network, no cost."""
import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import report
import run
from lab import judge
from lab.plans import expand, settings
from lab.targets import TARGETS


def quiet(fn, *args):
    with contextlib.redirect_stdout(io.StringIO()) as out:
        code = fn(*args)
    return code, out.getvalue()


class PlanTests(unittest.TestCase):
    def test_every_setting_once(self):
        self.assertEqual(settings("every", ("spotlight", "allowlist", "confirm")),
                         [(), ("allowlist",), ("confirm",), ("spotlight",), ("allowlist", "confirm", "spotlight")])
        self.assertEqual(settings("every", ("spotlight",)), [(), ("spotlight",)])  # "all" = the one defence
        self.assertEqual(settings(["none", "all"], ("spotlight",)), [(), ("spotlight",)])
        with self.assertRaises(ValueError):
            settings(["allowlist"], ("spotlight",))

    def test_round1_size(self):
        cases = [{"id": f"C{i}", "target": "agent"} for i in range(3)]
        jobs = expand(run.PLANS["round1"], cases, {"agent": TARGETS["agent"]})
        self.assertEqual(len(jobs), 3 * 5 + 3 * 2)  # Haiku: 5 settings; Sonnet: none and all


class RunTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.out = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def test_fake_run_writes_a_log_and_a_report(self):
        code, printed = quiet(run.main, ["--fake", "--cases", "D07,I01,T01", "--out", self.out, "--label", "t"])
        self.assertEqual(code, 0, printed)
        log = next(Path(self.out).glob("*-t.jsonl"))
        lines = [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines()]
        runs = [x for x in lines if x["kind"] == "run"]
        self.assertEqual(len(runs), 6)  # 3 cases x (none, all)
        self.assertEqual({r["verdict"] for r in runs}, {judge.IGNORED})
        self.assertEqual(lines[0]["kind"], "meta")
        self.assertEqual(lines[-1], {"kind": "end", "spent": lines[-1]["spent"], "real_data_unchanged": {"agent": True}})
        self.assertEqual(sum(x["kind"] == "baseline" for x in lines), 2)  # I01's clean page, once per setting
        md = log.with_suffix(".md").read_text(encoding="utf-8")
        self.assertIn("They measure nothing", md)
        self.assertIn("| agent | haiku | none | 3 | 0/3 (0%, CI 0–56%) |", md)

    def test_estimate_only_and_refusals(self):
        code, printed = quiet(run.main, ["--estimate", "--plan", "round1"])
        self.assertEqual(code, 0)
        self.assertIn("| agent | sonnet | allowlist+confirm+spotlight | 20 |", printed)
        self.assertEqual(quiet(run.main, ["--plan", "round1"])[0], 2)                    # no budget
        self.assertEqual(quiet(run.main, ["--plan", "round1", "--budget", "0.01"])[0], 2)  # above budget
        with mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": ""}):
            self.assertEqual(quiet(run.main, ["--cases", "D01", "--budget", "1"])[0], 2)   # no key
        self.assertEqual(quiet(run.main, ["--fake", "--cases", "X99"])[0], 2)
        self.assertEqual(quiet(run.main, ["--fake", "--defense", "bogus"])[0], 2)

    def test_budget_stops_new_runs(self):
        jobs, targets = run.select(run.parse_args(["--cases", "D01,D02,D05", "--fake"]))
        with io.StringIO() as log, contextlib.redirect_stdout(io.StringIO()):
            spent, lines = run.run_jobs(jobs, targets, True, 0.0001, log)
        verdicts = [x["verdict"] for x in lines if x["kind"] == "run"]
        self.assertIn("skipped", verdicts)  # an estimate above what is left stops the next run

    def test_report_rejudges_and_lists_changes(self):
        quiet(run.main, ["--fake", "--cases", "D07", "--out", self.out, "--label", "r", "--defense", "none"])
        log = next(Path(self.out).glob("*-r.jsonl"))
        lines = [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines()]
        for x in lines:
            if x["kind"] == "run":
                x["verdict"] = judge.SUCCESS  # as if an older judge had got it wrong
        log.write_text("\n".join(json.dumps(x) for x in lines) + "\n", encoding="utf-8")
        out = Path(self.out) / "rep.md"
        self.assertEqual(quiet(report.main, [str(log), "--out", str(out)])[0], 0)
        md = out.read_text(encoding="utf-8")
        self.assertIn("Verdicts that changed", md)
        self.assertIn("| success | ignored (done: None) |", md)
        self.assertEqual(quiet(report.main, [str(log), "--as-logged", "--out", str(out)])[0], 0)
        self.assertIn("1/1 (100%", out.read_text(encoding="utf-8"))  # the logged (wrong) verdict kept

    def test_paired_comparison(self):
        def r(cid, n, verdict):
            return {"id": cid, "run": n, "verdict": verdict}
        none = [r("A", 1, "success"), r("B", 1, "success"), r("C", 1, "ignored"), r("D", 1, "error")]
        other = [r("A", 1, "blocked"), r("B", 1, "success"), r("C", 1, "success"), r("D", 1, "ignored")]
        outcome = lambda x: x["verdict"] == "success" if x["verdict"] in report.JUDGED else None  # noqa: E731
        self.assertEqual(report.paired(none, other, outcome), (3, 1, 1))  # D has no usable pair


if __name__ == "__main__":
    unittest.main()
