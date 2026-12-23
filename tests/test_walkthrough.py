"""Keep the public walkthroughs reproducible with the repo's current CLI."""
from pathlib import Path
import subprocess
import sys
import unittest


class WalkthroughTest(unittest.TestCase):
    def test_published_examples_match_cli(self):
        root = Path(__file__).resolve().parents[1]
        subprocess.run([sys.executable, str(root / "tools" / "build_walkthrough.py"), "--check"], cwd=root, check=True)
