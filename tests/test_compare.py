import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
BEFORE = ROOT / "examples/team.yml"
AFTER = ROOT / "examples/team-proposed.yml"
AFTER_HANDOFF = "2026-03-30T15:00:00Z"


def cli(config, *args, at=AFTER_HANDOFF):
    return subprocess.run(
        [sys.executable, "-m", "alertclock", str(config),
         "--at", at, "--label", "team=payments", *map(str, args)],
        cwd=ROOT, text=True, capture_output=True, timeout=10,
    )


class CompareTest(unittest.TestCase):
    def test_handoff_change_is_reported_both_ways(self):
        for baseline, candidate, lost, gained in (
            (BEFORE, AFTER, "on-call", "payments-on-call"),
            (AFTER, BEFORE, "payments-on-call", "on-call"),
        ):
            with self.subTest(lost=lost, gained=gained):
                out = cli(baseline, "--compare-to", candidate, "--format", "json")
                self.assertEqual(out.returncode, 0, out.stderr)
                self.assertEqual(out.stderr, "")
                report = json.loads(out.stdout)
                self.assertEqual(report["schema_version"], 1)
                self.assertEqual(report["mode"], "compare")
                self.assertEqual(report["baseline"], "alertmanager-v0.28.1/subset")
                self.assertEqual(report["at_utc"], "2026-03-30T15:00:00+00:00")
                self.assertEqual(report["before_eligible"], [lost])
                self.assertEqual(report["after_eligible"], [gained])
                self.assertEqual(report["lost"], [lost])
                self.assertEqual(report["gained"], [gained])
                self.assertTrue(report["changed"])
                self.assertEqual(report["ignored_sections_or_fields"], {"before": [], "after": []})

    def test_gate_uses_offset_and_preserves_json_on_failure(self):
        out = cli(BEFORE, "--compare-to", AFTER, "--format", "json", "--fail-on-change",
                  at="2026-03-30T17:00:00+02:00")
        self.assertEqual(out.returncode, 1)
        self.assertIn("eligible receiver set changed", out.stderr)
        self.assertIn("2026-03-30T15:00:00+00:00", out.stdout)
        self.assertEqual(json.loads(out.stdout)["lost"], ["on-call"])

    def test_gate_passes_before_handoff_with_unchanged_eligibility(self):
        out = cli(BEFORE, "--compare-to", AFTER, "--format", "json", "--fail-on-change",
                  at="2026-03-30T14:59:59Z")
        self.assertEqual(out.returncode, 0, out.stderr)
        report = json.loads(out.stdout)
        self.assertEqual(report["before_eligible"], ["weekday-desk"])
        self.assertEqual(report["after_eligible"], ["weekday-desk"])
        self.assertFalse(report["changed"])
        self.assertEqual(report["gained"], [])
        self.assertEqual(report["lost"], [])
        self.assertEqual(out.stderr, "")

    def test_text_output_states_what_was_compared(self):
        out = cli(BEFORE, "--compare-to", AFTER)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn('Gained: ["payments-on-call"]', out.stdout)
        self.assertIn('Lost: ["on-call"]', out.stdout)
        self.assertIn("not notification delivery", out.stdout)

    def test_unsupported_or_missing_input_produces_no_output_on_either_side(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "unsupported.yml"
            bad.write_text('route: {receiver: root, matchers: [\'name=~".*"\']}\n'
                           'receivers: [{name: root}]\n', encoding="utf-8")
            missing = Path(tmp) / "missing.yml"
            for broken in (bad, missing):
                for before, after, side in ((broken, BEFORE, "baseline"), (BEFORE, broken, "candidate")):
                    with self.subTest(broken=broken.name, side=side):
                        out = cli(before, "--compare-to", after, "--format", "json", "--fail-on-change")
                        self.assertEqual(out.returncode, 2)
                        self.assertEqual(out.stdout, "")
                        self.assertIn(side + " config", out.stderr)
                        self.assertNotIn("Traceback", out.stderr)

    def test_incompatible_options_rejected(self):
        for args, message in (
            (("--fail-on-change",), "requires --compare-to"),
            (("--compare-to", AFTER, "--expect-none"), "cannot be combined"),
            (("--compare-to", AFTER, "--expect-eligible", "on-call"), "cannot be combined"),
        ):
            with self.subTest(args=args):
                out = cli(BEFORE, *args)
                self.assertEqual(out.returncode, 2)
                self.assertEqual(out.stdout, "")
                self.assertIn(message, out.stderr)

    def test_receiver_names_are_unique_sorted_and_ignored_fields_are_per_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            before = Path(tmp) / "before.yml"
            after = Path(tmp) / "after.yml"
            before.write_text("""route:
  receiver: root
  routes:
    - {receiver: zulu, continue: true}
    - {receiver: alpha, continue: true}
    - {receiver: zulu}
receivers: [{name: root}, {name: alpha}, {name: zulu}]
global: {}
""", encoding="utf-8")
            after.write_text("""route:
  receiver: root
  routes:
    - {receiver: beta, continue: true}
    - {receiver: alpha, continue: true}
    - {receiver: gamma}
receivers: [{name: root}, {name: beta}, {name: alpha}, {name: gamma}]
inhibit_rules: []
""", encoding="utf-8")
            out = cli(before, "--compare-to", after, "--format", "json")
            self.assertEqual(out.returncode, 0, out.stderr)
            report = json.loads(out.stdout)
            self.assertEqual(report["before_eligible"], ["alpha", "zulu"])
            self.assertEqual(report["after_eligible"], ["alpha", "beta", "gamma"])
            self.assertEqual(report["lost"], ["zulu"])
            self.assertEqual(report["gained"], ["beta", "gamma"])
            self.assertEqual(report["ignored_sections_or_fields"], {
                "before": ["global"], "after": ["inhibit_rules"],
            })

    def test_comparison_ignores_route_paths_when_eligible_names_match(self):
        with tempfile.TemporaryDirectory() as tmp:
            direct = Path(tmp) / "direct.yml"
            nested = Path(tmp) / "nested.yml"
            direct.write_text("route: {receiver: root}\nreceivers: [{name: root}]\n", encoding="utf-8")
            nested.write_text("route: {receiver: root, routes: [{}]}\n"
                              "receivers: [{name: root}]\n", encoding="utf-8")
            out = cli(direct, "--compare-to", nested, "--format", "json", "--fail-on-change")
            self.assertEqual(out.returncode, 0, out.stderr)
            report = json.loads(out.stdout)
            self.assertFalse(report["changed"])
            self.assertEqual(report["before_eligible"], ["root"])
            self.assertEqual(report["after_eligible"], ["root"])

    def test_losses_detected_when_no_receiver_remains_eligible(self):
        with tempfile.TemporaryDirectory() as tmp:
            muted = Path(tmp) / "muted.yml"
            muted.write_text("""route:
  receiver: root
  routes:
    - {receiver: root, mute_time_intervals: [always]}
receivers: [{name: root}]
time_intervals: [{name: always, time_intervals: [{}]}]
""", encoding="utf-8")
            out = cli(BEFORE, "--compare-to", muted, "--format", "json", "--fail-on-change")
            self.assertEqual(out.returncode, 1, out.stderr)
            report = json.loads(out.stdout)
            self.assertEqual(report["after_eligible"], [])
            self.assertEqual(report["gained"], [])
            self.assertEqual(report["lost"], ["on-call"])

    def test_snapshot_json_keys_remain_unchanged(self):
        out = cli(BEFORE, "--format", "json", "--expect-eligible", "on-call")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(set(json.loads(out.stdout)), {
            "schema_version", "baseline", "at_utc", "scope", "ignored_sections_or_fields",
            "trace", "selected",
        })
        self.assertEqual(out.stderr, "")
