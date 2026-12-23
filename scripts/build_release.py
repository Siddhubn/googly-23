"""Build local release artifacts without publishing or reading credentials."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tomllib
from importlib.metadata import version

if int(version("setuptools").split(".")[0]) < 77:
    raise SystemExit("Release builds require setuptools >= 77 for normalized source archives")

root = Path(__file__).resolve().parents[1]
py = tomllib.loads((root / "packages/python/pyproject.toml").read_text())["project"]
js = json.loads((root / "packages/typescript/package.json").read_text())
assert py["name"] == js["name"] == "googly-23"
assert py["version"] == "0.1.0a1" and js["version"] == "0.1.0-alpha.2", "Review version mapping before release"
out = root / "artifacts" / "release" / js["version"]
out.mkdir(parents=True, exist_ok=True)
def run(args, cwd):
    subprocess.run(args, cwd=cwd, check=True)

run([sys.executable, "scripts/test_all.py"], root)
run([sys.executable, "-m", "pip", "wheel", "--no-index", "--no-deps",
     "--no-build-isolation", str(root / "packages/python"), "-w", str(out)], root)
run([sys.executable, "-c",
     "from setuptools.build_meta import build_sdist; import sys; build_sdist(sys.argv[1])",
     str(out)], root / "packages/python")
run(["npm", "pack", "--pack-destination", str(out)], root / "packages/typescript")
files = sorted(p for p in out.iterdir() if p.name.endswith((".whl", ".tar.gz", ".tgz")))
assert len(files) == 3, "Release directory contains unexpected artifacts"
(out / "SHA256SUMS").write_text("".join(
    f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}\n" for p in files))
print(f"Built and tested release artifacts in {out}")
