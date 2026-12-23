# Remote error evidence — 2026-12-23

Environment: Linux, Python 3.12, Node 22, mutually authenticated loopback TLS.
Commands:

```sh
cd packages/typescript && npm test
PYTHONPATH=packages/python/src /tmp/googly23-release-venv/bin/python -m unittest tests.interop.test_mesh -v
/tmp/googly23-release-venv/bin/python scripts/test_all.py
```

Result: TypeScript build/tests and the Python interoperability suite passed.
Python callers observed `TIMEOUT` with `retryable=False` and `BUSY` with
`retryable=True` from Python and Node receivers, including the correlated
request ID. A Node caller observed `FORBIDDEN`, `retryable=false` and its
request ID from a Python receiver. Existing cross-language features passed.
The wrong-endpoint negative test emitted expected TLS rejection diagnostics.
The full source suite passed: context/site checks, eight Node subtests, both
13-step quickstarts and twelve Python tests.

Untested: malformed ERROR bodies from a hostile paired peer, comprehensive
local socket error mapping and real LAN failure behavior.
