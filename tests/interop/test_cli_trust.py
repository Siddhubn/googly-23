"""CLI trust operations against isolated local profiles."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from googly_23 import Mesh

ROOT = Path(__file__).resolve().parents[2]


class TrustCommands(unittest.TestCase):
    def test_block_and_untrust_in_both_clis(self):
        with tempfile.TemporaryDirectory() as tmp:
            a = Mesh(Path(tmp) / "python")
            b = Mesh(Path(tmp) / "node")
            for peer in (a, b):
                other = b if peer is a else a
                invitation = other.export_invitation()
                peer.pair(invitation, verified_fingerprint=invitation["cert_sha256"])
            commands = [
                ([sys.executable, "-m", "googly_23", "--profile", str(a.identity.directory)], a, b),
                (["node", str(ROOT / "packages/typescript/dist/cli.js"), "--profile", str(b.identity.directory)], b, a),
            ]
            for base, local, other in commands:
                for action in ("block", "untrust"):
                    result = subprocess.run(base + [action, other.id], capture_output=True, text=True,
                                            env=os.environ.copy(), timeout=10)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    stored = json.loads((local.identity.directory / "trust.json").read_text())
                    if action == "block":
                        self.assertTrue(stored[other.id]["blocked"])
                    else:
                        self.assertNotIn(other.id, stored)
