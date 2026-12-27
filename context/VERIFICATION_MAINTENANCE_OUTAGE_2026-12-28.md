# Maintained-session outage hardening — 2026-12-28

Host: Linux x86_64, Python 3.12.3, Node 24.15.0. Loopback only.

Both supervisors now pace failed connection cycles with capped exponential
backoff and jitter. Python cancels the pending task on handle close. Node
stops waiting for its current bounded connect attempt and closes any late
successful session without subscribing. A cross-language test closed each
SDK's maintenance handle while its peer was offline and required completion
within one second. The restart tests held each peer offline for 1.5 seconds
and still received events after resubscription. Focused command:

`PYTHONPATH=packages/python/src python3 -m unittest
tests.interop.test_mesh.Interop.test_maintained_session_close_during_outage_both_sdks
tests.interop.test_mesh.Interop.test_python_maintained_session_resubscribes_after_node_restart
tests.interop.test_mesh.Interop.test_node_maintained_session_resubscribes_after_python_restart`

Result: 3/3 passed. `python3 scripts/test_all.py` passed Node 22/22 and
Python 57 tests, with two environment skips (optional heartbeat and private
interface). Physical LAN and alternate OS tests remain NOT RUN.

`PYTHONPATH=/tmp/googly23-build-tooling python3 scripts/build_release.py`
repeated the gate and built the wheel, sdist and npm tarball under
`artifacts/release/0.1.0-alpha.2/`. `sha256sum -c SHA256SUMS` passed all
three. Fresh temporary Python environments installed wheel and sdist with
`pip --no-index --no-deps` (sdist with locally cached build tooling) and
imported the maintenance module. A temporary npm project with an existing
local dependency tree installed the tarball using `npm install --offline
--ignore-scripts --no-audit --no-fund` and imported `MaintainedSession`.
No package was published. A dependency-closed air-gap install was not tested.
