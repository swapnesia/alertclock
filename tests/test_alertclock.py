"""Contract tests at UTC instants. No network, clock mocking or real receivers."""
import contextlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from alertclock.cli import explain, instant, main
from alertclock.config import InputError, parse

HERE = Path(__file__).resolve().parents[1]
FILE = HERE / "examples/team.yml"
AT = "2026-03-30T08:00:00Z"

BASIC = """
route:
  receiver: fallback
  routes:
    - receiver: first
      matchers: ['team="payments"']
      mute_time_intervals: [always]
    - receiver: second
      matchers: ['team="payments"']
receivers: [{name: fallback}, {name: first}, {name: second}]
time_intervals:
  - name: always
    time_intervals: [{}]
"""


def decisions(config, when=AT, **labels):
    return {r["receiver"]: r["status"] for r in explain(parse(config), labels, instant(when))["selected"]}


class Routing(unittest.TestCase):
    def test_quickstart(self):
        rows = decisions(FILE.read_text(), team="payments")
        self.assertEqual(rows, {"weekday-desk": "eligible", "on-call": "muted"})

    def test_mute_does_not_fall_through(self):
        self.assertEqual(decisions(BASIC, team="payments"), {"first": "muted"})

    def test_continue(self):
        self.assertEqual(decisions(BASIC.replace("      mute", "      continue: true\n      mute"), team="payments"),
                         {"first": "muted", "second": "eligible"})

    def test_parent_fallback(self):
        self.assertEqual(decisions(BASIC, team="ops"), {"fallback": "eligible"})

    def test_receiver_inherits_but_intervals_do_not(self):
        child = BASIC.replace("      mute_time_intervals:", "      routes:\n        - matchers: ['region=eu']\n      mute_time_intervals:")
        self.assertEqual(decisions(child, team="payments", region="eu"), {"first": "eligible"})
        self.assertEqual(decisions(child, team="payments", region="else"), {"first": "muted"})

    def test_empty_equals_matches_missing(self):
        self.assertEqual(decisions(BASIC.replace('team="payments"', 'team=""')), {"first": "muted"})

    def test_inequality(self):
        self.assertEqual(decisions(BASIC.replace('team="payments"', 'team!="ops"'), team="ops"),
                         {"fallback": "eligible"})

    def test_all_matchers_required(self):
        self.assertEqual(decisions(BASIC.replace("['team=\"payments\"']", "['team=payments', 'env=prod']"),
                                   team="payments", env="dev"), {"fallback": "eligible"})

    def test_same_receiver_different_paths_preserved(self):
        config = BASIC.replace("      mute", "      continue: true\n      mute").replace("receiver: second", "receiver: first")
        rows = explain(parse(config), {"team": "payments"}, instant(AT))["selected"]
        self.assertEqual([(r["receiver"], r["status"]) for r in rows], [("first", "muted"), ("first", "eligible")])

    def test_suppressed_active_does_not_fallthrough(self):
        config = BASIC.replace("mute_time_intervals: [always]", "active_time_intervals: [always]").replace(
            "time_intervals: [{}]", "time_intervals: [{weekdays: [sunday]}]")
        self.assertEqual(decisions(config, team="payments"), {"first": "inactive"})

    def test_both_reasons_preserved(self):
        config = BASIC.replace("      mute_time_intervals:", "      active_time_intervals: [never]\n      mute_time_intervals:") + """
  - name: never
    time_intervals: []
"""
        row = explain(parse(config), {"team": "payments"}, instant(AT))["selected"][0]
        self.assertEqual(row["status"], "muted")
        self.assertTrue(row["outside_active"])
        self.assertEqual(row["mute_matched"], ["always"])


class Times(unittest.TestCase):
    def test_boundary_weekend_and_dst_changes(self):
        cfg = FILE.read_text()
        for when, eligible in [
            ("2026-03-27T07:59:59Z", "on-call"),       # Friday, still CET
            ("2026-03-27T08:00:00Z", "weekday-desk"),
            ("2026-03-29T08:00:00Z", "on-call"),       # Sunday, now CEST
            ("2026-03-30T07:00:00Z", "weekday-desk"),
            ("2026-03-30T14:59:59Z", "weekday-desk"),
            ("2026-03-30T15:00:00Z", "on-call"),
            ("2026-03-30T17:00:00+02:00", "on-call"),
        ]:
            with self.subTest(when=when):
                self.assertEqual(decisions(cfg, when, team="payments")[eligible], "eligible")

    def test_autumn_fold_and_spring_gap(self):
        cfg = FILE.read_text().replace("monday:friday", "sunday").replace("09:00", "02:00").replace("17:00", "03:00")
        for iso, state in [("2026-10-25T00:30:00Z", "eligible"), ("2026-10-25T01:30:00Z", "eligible"),
                           ("2026-03-29T00:30:00Z", "inactive"), ("2026-03-29T01:30:00Z", "inactive")]:
            with self.subTest(iso=iso):
                self.assertEqual(decisions(cfg, iso, team="payments")["weekday-desk"], state)

    def test_end_of_day(self):
        cfg = FILE.read_text().replace("17:00", "24:00")
        self.assertEqual(decisions(cfg, "2026-03-30T21:59:59Z", team="payments")["weekday-desk"], "eligible")
        self.assertEqual(decisions(cfg, "2026-03-30T22:00:00Z", team="payments")["weekday-desk"], "inactive")

    def test_interval_entries_are_or(self):
        cfg = FILE.read_text() + "      - weekdays: [saturday]\n"
        self.assertEqual(decisions(cfg, "2026-03-28T23:00:00Z", team="payments")["weekday-desk"], "eligible")

    def test_explicit_empty_filter_matches_nothing(self):
        # The omitted filter in {} matches every instant. Explicit [] is different.
        self.assertEqual(decisions(BASIC, team="payments"), {"first": "muted"})
        active = BASIC.replace("mute_time_intervals: [always]", "active_time_intervals: [always]")
        for field in ("weekdays", "times"):
            with self.subTest(field=field):
                blank = "{%s: []}" % field
                mute_cfg = BASIC.replace("time_intervals: [{}]", "time_intervals: [" + blank + "]")
                active_cfg = active.replace("time_intervals: [{}]", "time_intervals: [" + blank + "]")
                self.assertEqual(decisions(mute_cfg, team="payments"), {"first": "eligible"})
                self.assertEqual(decisions(active_cfg, team="payments"), {"first": "inactive"})

    def test_bad_instants(self):
        for value in ("2026-03-30T10:00:00", "2026-03-32T10:00:00Z", "2026-03-30T10:00:00+29:00"):
            with self.subTest(value=value), self.assertRaises(InputError):
                instant(value)


class Guardrails(unittest.TestCase):
    def test_reject_unsupported_anywhere_even_unreached(self):
        for cfg in [
            BASIC.replace('team="payments"', 'team=~"pay.+"'),
            BASIC.replace("matchers:", "match_re:"),
            BASIC.replace("time_intervals: [{}]", "time_intervals: [{months: [january]}]"),
            BASIC.replace("time_intervals: [{}]", "time_intervals: [{location: Local}]"),
            BASIC.replace("time_intervals: [{}]", "time_intervals: [{location: Mars/Missing}]"),
            BASIC.replace("time_intervals: [{}]", "time_intervals: [{weekdays: ['saturday:sunday']}]"),
            BASIC.replace("receiver: first", "receiver: missing"),
            BASIC.replace("[always]", "[unknown]"),
            BASIC.replace("  routes:", "  continue: true\n  routes:"),
            BASIC.replace("receiver: fallback", "receiver: fallback\n  receiver: fallback"),
            BASIC.replace("receiver: second", "receiver: &second second").replace("{name: second}", "{name: *second}"),
            BASIC + "routez: {}\n",
        ]:
            with self.subTest(cfg=cfg), self.assertRaises(InputError):
                decisions(cfg)

    def test_endpoint_is_not_disclosed(self):
        cfg = BASIC.replace("{name: fallback}", "{name: fallback, webhook_configs: [{url: 'https://not-real.invalid/private/TOKEN'}]}")
        report = explain(parse(cfg), {}, instant(AT))
        self.assertNotIn("TOKEN", json.dumps(report))
        self.assertIn("receiver integrations", report["ignored_sections_or_fields"])

    def test_invalid_yaml_no_source_excerpt(self):
        with self.assertRaisesRegex(InputError, "^invalid YAML"):
            parse("config: [ONE_SECRET")


class CLI(unittest.TestCase):
    def test_module_from_checkout(self):
        cmd = [sys.executable, "-m", "alertclock", str(FILE), "--at", AT, "--label", "team=payments",
               "--format", "json", "--expect-eligible", "weekday-desk"]
        result = subprocess.run(cmd, cwd=HERE, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["schema_version"], 1)

    def test_expectation_diff_does_not_change_json_report(self):
        argv = [str(FILE), "--at", AT, "--label", "team=payments", "--format", "json"]
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            self.assertEqual(main(argv), 0)
        baseline = out.getvalue()
        self.assertEqual(err.getvalue(), "")
        for flags, missing, unexpected in [
            (["--expect-none"], [], ["weekday-desk"]),
            (["--expect-eligible", "z", "--expect-eligible", "a", "--expect-eligible", "z"],
             ["a", "z"], ["weekday-desk"]),
            (["--expect-eligible", "weekday-desk", "--expect-eligible", "extra"],
             ["extra"], []),
        ]:
            out, err = io.StringIO(), io.StringIO()
            with self.subTest(flags=flags), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                self.assertEqual(main(argv + flags), 1)
                self.assertEqual(out.getvalue(), baseline)
                self.assertIn("missing: " + json.dumps(missing), err.getvalue())
                self.assertIn("unexpected: " + json.dumps(unexpected), err.getvalue())

    def test_exit_codes(self):
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            for flags, expected in [
                (["--expect-eligible", "default-queue"], 0), (["--expect-none"], 1),
                (["--expect-eligible", "nope"], 1), (["--label", "no-equals"], 2),
                (["--label", "x=1", "--label", "x=2"], 2),
                (["--expect-none", "--expect-eligible", "a"], 2),
            ]:
                with self.subTest(flags=flags):
                    self.assertEqual(main([str(FILE), "--at", AT, *flags]), expected)

    def test_cli_too_large(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "big.yml"
            path.write_bytes(b" " * (2 * 1024 * 1024 + 1))
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(main([str(path), "--at", AT]), 2)
