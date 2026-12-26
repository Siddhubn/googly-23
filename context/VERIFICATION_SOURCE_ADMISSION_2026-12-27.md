# Per-source connection admission — 2026-12-27

Host: Linux x86_64, Python 3.12.3, Node 24.15.0. Local source only.

The Python and Node listeners use the same token-bucket defaults from
`protocol/test-vectors/config-defaults.json`: 64 connection attempts per
second, burst 128, and 256 tracked source addresses. Source state is bounded
and cleared on shutdown. Real loopback sockets still exercise the eight
pending TLS handshake cap; deterministic tests verify burst exhaustion,
refill, independent source budgets, and map eviction in both languages.

Commands: `PYTHONPATH=packages/python/src python3 -m unittest
tests.interop.test_admission` passed 1/1; `npm test` passed 22/22. The full
`python3 scripts/test_all.py` gate passed Node 22/22 and Python 54 tests
with two environment skips (the optional 45-second heartbeat and
private-interface test).

`PYTHONPATH=/tmp/googly23-build-tooling python3 scripts/build_release.py`
repeated the gate and built a local wheel, sdist and npm tarball under
`artifacts/release/0.1.0-alpha.2/`. `sha256sum -c SHA256SUMS` passed for all
three. A temporary Python virtual environment installed the wheel with
`pip --no-index --no-deps` and imported the limiter. A temporary npm project
with a copy of the locally installed dependency tree installed the tarball
using `npm install --offline --ignore-scripts --no-audit --no-fund`, then
imported `Mesh`. These artifacts were not published.
The sdist also installed in a separate virtual environment with `pip
--no-index --no-deps --no-build-isolation` using the local build-tool cache;
its limiter import passed.

No physical second device, macOS, Windows, or ARM64 machine was supplied to
this environment. Those validations remain NOT RUN. This limit uses source
IP as observed by TCP, so NAT-shared clients share a budget and source
rotation can evade an individual bucket; the global handshake cap still
applies.
