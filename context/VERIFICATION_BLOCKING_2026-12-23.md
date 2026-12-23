# Peer blocking evidence — 2026-12-23

Environment: Linux, Python 3.12, Node 22, temporary local profiles and mutual
TLS loopback. Command:

```sh
cd packages/typescript && npm run build
PYTHONPATH=packages/python/src /tmp/googly23-release-venv/bin/python -m unittest tests.interop.test_mesh -v
/tmp/googly23-release-venv/bin/python scripts/test_all.py
```

Result: TypeScript built and the interoperability matrix passed. Python and
Node receivers rejected sends after `block(peer)`. An explicit re-pair with
the verified full certificate fingerprint restored communication. Python's
trust entry remained present with `blocked=true` until re-pair. Wrong-peer
certificate tests produced expected TLS rejection diagnostics.
The full source suite passed, including context/site checks, eight Node
subtests, two quickstarts and eleven Python tests. A CLI test ran `block` and
`untrust` in both Python and Node against isolated profiles, then checked the
stored trust state.

Untested: concurrent profile writers, block during an in-flight handler,
Windows/macOS permissions, and real LAN behavior.
