"""Opt-in reference cross-check; uses only local synthetic config files."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from alertclock.cli import explain, instant
from alertclock.config import parse

HERE = Path(__file__).resolve().parents[1]


@unittest.skipUnless(os.environ.get("AMTOOL"), "set AMTOOL to a trusted local v0.28.1 binary")
class Reference(unittest.TestCase):
    def test_selected_route_names_agree(self):
        binary = str(Path(os.environ["AMTOOL"]).resolve(strict=True))
        fixture = (HERE / "examples/team.yml").read_text()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            env = {"HOME": directory, "XDG_CONFIG_HOME": directory, "PATH": os.defpath}
            def invoke(*args):
                return subprocess.run([binary, "--no-version-check", *args], cwd=root, env=env,
                                      check=True, capture_output=True, text=True).stdout.strip()
            self.assertIn("0.28.1", invoke("--version"))
            # No config evaluation leaves this temp directory. amtool validates and
            # reports ordered route receiver names; it does not evaluate our UTC instants.
            for text, team in [(fixture, "payments"), (fixture, "other"),
                               (fixture.replace("continue: true", "continue: false"), "payments")]:
                with self.subTest(team=team, cont="continue: true" in text):
                    conf = root / "team.yml"
                    conf.write_text(text)
                    invoke("check-config", str(conf))
                    native = invoke("config", "routes", "test", "--config.file=" + str(conf),
                                    "team=" + team).split(",")
                    rows = explain(parse(text), {"team": team}, instant("2026-03-30T08:00:00Z"))["selected"]
                    self.assertEqual([row["receiver"] for row in rows], native)
