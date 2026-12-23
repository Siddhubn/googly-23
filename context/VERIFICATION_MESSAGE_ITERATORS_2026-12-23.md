# Async message iterator evidence — 2026-12-23

Environment: Linux, Python 3.12, Node 22, mutually authenticated loopback TLS.
Commands:

```sh
cd packages/typescript && npm test
PYTHONPATH=packages/python/src /tmp/googly23-release-venv/bin/python -m unittest tests.interop.test_mesh -v
/tmp/googly23-release-venv/bin/python scripts/test_all.py
```

Result: Node build/tests and the Python interoperability suite passed. A fresh
Python peer sent to a Node async iterator, and a Node peer sent to a Python
async iterator. Both yielded the authenticated sender and JSON payload.
Closing the Python peer woke a waiting iterator and ended it. The established
four-pairing message, RPC, event and capability tests remained green. Expected
wrong-endpoint TLS rejection logs appeared in the negative test.
The full source suite passed: context/site checks, eight Node subtests, both
13-step quickstarts and twelve Python tests.

Untested: high-rate slow-consumer stress, process-restart durability, real LAN
and Windows/macOS behavior.
