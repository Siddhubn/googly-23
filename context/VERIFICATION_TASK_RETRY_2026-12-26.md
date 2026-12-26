# Explicit task retry and generation fencing — 2026-12-26

Host: Linux x86_64, Python 3.12.3, Node 24.15.0. Branch source follows
merged `main` at `ed8927e`; no registry publication.

`python3 scripts/test_all.py` passed Node 20/20 and Python 50 tests with two
environment skips. Focused Python and Node journal tests exercised two
idempotent retries through generation 2, journal reload, changed-payload
denial, stale handle/status/callback rejection and non-idempotent worker
denial, plus malformed owner journal metadata rejection. The shared
`protocol/test-vectors/tasks.json` passed in both SDKs.
Generation-one owner journals loaded in both Python-to-Node and Node-to-Python
directions.
`tests.interop.test_mesh.Interop.test_idempotent_retry_generation_cross_language`
passed 1/1 over loopback mutual TLS: Python owner to Node worker and Node
owner to Python worker each failed one attempt and completed an explicit
generation-1 retry. Existing task and agent tests also passed in the full
suite.

`PYTHONPATH=/tmp/googly23-build-tooling python3 scripts/build_release.py`
passed the 50-test Python and 20-test Node gate and built wheel, sdist and
npm tarball. The tooling
was isolated cached setuptools 84.2.1, wheel 0.48.0 and packaging 26.4.
Fresh temporary wheel and sdist environments installed with pip `--no-index
--no-deps`; the sdist used cached tooling and `--no-build-isolation`. A fresh
npm project installed the tarball with `--offline --ignore-scripts --no-audit
--no-fund`. All three installed packages exposed their retry APIs.
`sha256sum -c SHA256SUMS`, `scripts/verify_pack.py` and `scripts/check_site.py`
passed. The local artifact SHA-256 values are:

- npm tarball: `d5636ad04782ab7d18ff6dec1d33622271cdbca23483b0c48b3a541fdb9eadce`
- wheel: `da48c1036e4cb2f7805e19171dfdead3c4d314bd80a830827d0599f500a8acde`
- sdist: `2062a203847058f2a4a89c0b5830ccf6844abe423339cdea4fd54853282e388c`

Physical two-device LAN, macOS, Windows, ARM64, dependency-closed air-gap
installation, automatic retry/reassignment and external side-effect
idempotence remain NOT RUN or unimplemented. The test handlers deliberately
fail before side effects. These artifacts reuse development prerelease
version numbers and were not published.
