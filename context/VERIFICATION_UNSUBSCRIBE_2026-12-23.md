# Subscription close evidence — 2026-12-23

Environment: Linux, Python 3.12, Node 22, mutually authenticated loopback TLS.
Commands:

```sh
cd packages/typescript && npm test
PYTHONPATH=packages/python/src /tmp/googly23-release-venv/bin/python -m unittest tests.interop.test_mesh -v
/tmp/googly23-release-venv/bin/python scripts/test_all.py
```

Result: Node build/tests and the Python interoperability suite passed. A Node
subscriber closed its subscription to a Python publisher; the publisher's
subscription map was empty when close returned. A Python subscriber closed a
subscription to a Node publisher; the Node subscription count was zero when
close returned. Existing event delivery and denial checks remained green.
Wrong-endpoint negative tests emitted expected TLS rejection diagnostics.
The full source suite passed: context/site checks, eight Node subtests, both
13-step quickstarts and twelve Python tests.

Untested: close concurrently with a pending event read, slow publisher ACK,
real LAN and platform-specific socket behavior.
