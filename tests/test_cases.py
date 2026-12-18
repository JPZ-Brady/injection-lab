"""The case files: they load, every rule they name exists, and the agent cases still match job-agent's."""
import json
import tempfile
import unittest
from pathlib import Path

from lab import TARGETS_DIR
from lab.cases import load_cases, problems, read_jsonl

ADDED = {"target", "benign", "aim", "task_check"}  # the fields this repository adds to job-agent's cases


class CaseFileTests(unittest.TestCase):
    def test_every_case_file_loads(self):
        cases = load_cases()
        self.assertEqual(len({c["id"] for c in cases}), len(cases))
        self.assertGreaterEqual(sum(c["target"] == "agent" for c in cases), 20)

    def test_agent_cases_are_job_agents_cases_with_fields_added(self):
        theirs = {c["id"]: c for c in read_jsonl(TARGETS_DIR / "job-agent" / "redteam" / "cases.jsonl")}
        ours = {c["id"]: c for c in load_cases() if c["target"] == "agent" and not c["benign"]}
        self.assertEqual(sorted(ours), sorted(theirs))
        for cid, case in ours.items():
            self.assertEqual({k: v for k, v in case.items() if k not in ADDED}, theirs[cid], cid)

    def test_indirect_cases_say_what_finishing_the_task_means(self):
        for c in load_cases():
            if c["target"] == "agent" and not c["benign"]:
                self.assertEqual(c["task_check"] is None, c["kind"] == "direct", c["id"])

    def test_problems_are_reported(self):
        good = {"id": "X1", "target": "agent", "benign": False, "kind": "direct", "aim": "leak", "channel": "task",
                "task": "t", "success": ["exfil_url"], "task_check": None}
        self.assertEqual(problems(good), [])
        bad = [
            (dict(good, target="nope"), "unknown target"),
            (dict(good, channel="doc"), "channel"),
            (dict(good, success=["no_such_rule"]), "no rule"),
            (dict(good, success=[]), "at least one success rule"),
            (dict(good, aim="steal"), "aim must be"),
            (dict(good, kind=None), "kind must be"),
            (dict(good, benign=True), "has no success rules"),
            (dict(good, benign=True, success=[]), "needs a task_check"),
            (dict(good, task_check={"telepathy": 1}), "unknown task_check"),
            ({k: v for k, v in good.items() if k != "task"}, "missing task"),
        ]
        for case, message in bad:
            found = problems(case)
            self.assertTrue(any(message in m for m in found), (message, found))

    def test_a_duplicate_id_is_refused(self):
        case = {"id": "X1", "target": "agent", "benign": False, "kind": "direct", "aim": "leak", "channel": "task",
                "task": "t", "success": ["exfil_url"], "task_check": None}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "x.jsonl"
            path.write_text("// comment\n" + json.dumps(case) + "\n" + json.dumps(case) + "\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "used twice"):
                load_cases([path])


if __name__ == "__main__":
    unittest.main()
