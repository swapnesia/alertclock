"""Text and JSON output for legitimate localized receiver and interval names."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


CONFIG = """route:
  receiver: fallback
  routes:
    - receiver: garde-équipe
      active_time_intervals: [créneau]
receivers: [{name: fallback}, {name: garde-équipe}]
time_intervals: [{name: créneau, time_intervals: [{}]}]
"""
AT = "2026-03-30T15:00:00Z"


class OutputEncodingTest(unittest.TestCase):
    def call(self, encoding, *options):
        with tempfile.TemporaryDirectory() as tmp:
            config_path = Path(tmp) / "team.yml"
            config_path.write_text(CONFIG, encoding="utf-8")
            return subprocess.run(
                [sys.executable, "-m", "alertclock", str(config_path), "--at", AT, *options],
                capture_output=True, env={**os.environ, "PYTHONIOENCODING": encoding + ":strict"},
                timeout=10,
            )

    def test_ascii_text_retains_route_and_interval_when_expected_receiver_matches(self):
        run = self.call("ascii", "--expect-eligible", "garde-équipe")
        self.assertEqual(run.returncode, 0, run.stderr.decode("ascii"))
        self.assertEqual(run.stderr, b"")
        self.assertIn(br"ELIGIBLE garde-\xe9quipe", run.stdout)
        self.assertIn(br"cr\xe9neau: matches", run.stdout)
        self.assertIn(b"Does not predict delivery", run.stdout)

    def test_ascii_text_retains_expectation_mismatch_exit_code(self):
        run = self.call("ascii", "--expect-none")
        self.assertEqual(run.returncode, 1, run.stderr.decode("ascii"))
        self.assertIn(br'garde-\u00e9quipe', run.stderr)
        self.assertIn(br"garde-\xe9quipe", run.stdout)

    def test_utf8_text_and_ascii_json_keep_the_receiver_name(self):
        text = self.call("utf-8")
        self.assertEqual(text.returncode, 0, text.stderr)
        self.assertIn("garde-équipe".encode("utf-8"), text.stdout)
        self.assertIn("créneau".encode("utf-8"), text.stdout)
        machine = self.call("ascii", "--format", "json")
        self.assertEqual(machine.returncode, 0, machine.stderr)
        route, = json.loads(machine.stdout)["selected"]
        self.assertEqual(route["receiver"], "garde-équipe")
        self.assertIn("créneau", route["windows"])
