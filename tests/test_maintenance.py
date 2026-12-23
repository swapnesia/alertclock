import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


BASE = Path(__file__).resolve().parents[1]
AT = "2026-03-30T14:59:59Z"


def invoke(conf, *args):
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "routes.yml"
        path.write_text(conf, encoding="utf-8")
        return subprocess.run([sys.executable, "-m", "alertclock", str(path), "--label",
                               "team=payments", "--at", AT, *args], text=True, capture_output=True)


class Maintenance(unittest.TestCase):
    def test_matched_branch_explains_skipped_siblings(self):
        config = (BASE / "examples/team.yml").read_text().replace("continue: true", "continue: false")
        run = invoke(config, "--format", "json")
        self.assertEqual(run.returncode, 0, run.stderr)
        report = json.loads(run.stdout)
        self.assertEqual([(x["route"], x["skipped_siblings"]) for x in report["trace"]
                          if "skipped_siblings" in x], [("route.routes[0]", 1)])
        self.assertEqual([x["receiver"] for x in report["selected"]], ["weekday-desk"])
        self.assertIn("continue: false, skipped 1 later sibling", invoke(config).stdout)

    def test_no_skips_for_continue_or_final_sibling(self):
        run = invoke((BASE / "examples/team.yml").read_text(), "--format", "json")
        self.assertEqual(run.returncode, 0)
        self.assertFalse(any("skipped_siblings" in x for x in json.loads(run.stdout)["trace"]))

    def test_ignored_integration_bad_scalar_reports_line_not_value(self):
        prefix = "route: {receiver: demo}\nreceivers:\n  - name: demo\n    integration: "
        for tag in ("!!int", "!!timestamp", "!!bool"):
            with self.subTest(tag=tag):
                run = invoke(prefix + tag + " fixture-value-to-withhold\n")
                self.assertEqual(run.returncode, 2)
                self.assertEqual(run.stdout, "")
                self.assertIn("line 4", run.stderr)
                self.assertNotIn("fixture-value", run.stderr)
                self.assertNotIn("Traceback", run.stderr)
