#!/usr/bin/env python3
"""Run local tests; loopback TCP access is required for interoperability."""
import os
from pathlib import Path
import subprocess
import sys

root = Path(__file__).resolve().parents[1]
env = dict(os.environ, PYTHONPATH=str(root/"packages/python/src"))
for command, cwd in [
    ([sys.executable, "scripts/verify_pack.py"], root),
    ([sys.executable, "scripts/check_site.py"], root),
    (["npm", "test"], root/"packages/typescript"),
    ([sys.executable, "examples/quickstart.py"], root),
    (["node", "examples/quickstart.mjs"], root),
    ([sys.executable, "-m", "unittest", "discover", "-s", "tests/interop", "-v"], root),
]:
    subprocess.run(command, cwd=cwd, env=env, check=True)
