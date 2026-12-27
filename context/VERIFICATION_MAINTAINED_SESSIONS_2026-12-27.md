# Maintained session verification — 2026-12-27

Host: Linux x86_64, Python 3.12.3, Node 24.15.0. Loopback only.

Both SDKs expose an opt-in maintained-session handle. It reconnects through
mutual TLS and resubscribes exact topics after peer restart. Two real
cross-language restart tests passed: Python subscriber with Node publisher,
and Node subscriber with Python publisher. Each received an event before
and after restart. The Python subscriber's in-flight RPC returned
`UNAVAILABLE` on the dropped connection and was not replayed. Revocation
after recovery stopped maintenance in both language directions.

Focused command:
`PYTHONPATH=packages/python/src python3 -m unittest
tests.interop.test_mesh.Interop.test_python_maintained_session_resubscribes_after_node_restart
tests.interop.test_mesh.Interop.test_node_maintained_session_resubscribes_after_python_restart`
passed 2/2. `python3 scripts/test_all.py` passed Node 22/22 and Python
56 tests with two environment skips. The skips are the optional 45-second
heartbeat and private-interface test.

`PYTHONPATH=/tmp/googly23-build-tooling python3 scripts/build_release.py`
repeated that gate and built local wheel, sdist and npm tarball artifacts in
`artifacts/release/0.1.0-alpha.2/`. `sha256sum -c SHA256SUMS` passed for
all three. The public prerelease versions were not republished.
Fresh temporary Python environments installed the wheel and sdist with
`pip --no-index --no-deps`; the sdist used local cached build tooling.
Both imported `MaintainedSession`. A temporary npm project with an existing
local dependency tree installed the tarball using `npm install --offline
--ignore-scripts --no-audit --no-fund` and imported `Mesh` and
`MaintainedSession`. A dependency-closed air-gap install was not tested.

No physical second device, macOS, Windows or ARM64 host was available.
Those tests remain NOT RUN. Events during the outage are not retained.
