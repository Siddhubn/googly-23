# Current source artifact and shutdown verification — 2026-12-25

Host: Linux x86_64, Python 3.12.3, Node 24.15.0. The local build used
open-source setuptools 84.2.1, wheel 0.48.0 and packaging 26.4 from a
prepopulated cache in `/tmp/googly23-build-tooling`. No registry publish.

`PYTHONPATH=/tmp/googly23-build-tooling python3 scripts/build_release.py`
passed fixture/link checks, quickstarts, Node 16/16 and Python 43 tests with
two environment skips, then built the wheel, sdist and npm tarball under
`artifacts/release/0.1.0-alpha.2/`. `sha256sum -c SHA256SUMS` passed all
three. Their SHA-256 values are recorded in that local checksum file.

Fresh temporary environments installed the wheel and sdist with `pip
--no-index --no-deps`; the sdist used `--no-build-isolation` and the cached
build tooling. A fresh npm project installed the tarball with `npm install
--offline --ignore-scripts --no-audit --no-fund`. Imports and both CLI help
commands passed. The installed final wheel and npm tarball then paired over
loopback mutual TLS, connected persistent sessions and consumed a two-item
JSON RPC stream in both Python-to-Node and Node-to-Python directions. Both
peers shut down cleanly. The earlier wheel exposed a Python shutdown wait
with a live inbound connection; the source fix and regression test are in
this change, and the final rebuilt wheel passed the same smoke test.

Offline install evidence uses system-provisioned cryptography for pip and a
prepopulated npm dependency cache. It does not prove a dependency-closed
air-gapped install. Physical two-device LAN, macOS, Windows and ARM64 remain
untested. The artifacts have the existing prerelease version numbers and
were not published; the public alphas predate this source.
