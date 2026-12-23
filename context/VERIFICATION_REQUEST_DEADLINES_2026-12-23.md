# Request handler deadline evidence — 2026-12-23

Environment: Linux, Python 3.12, Node 22, mutually authenticated loopback TLS.
Commands:

```sh
cd packages/typescript && npm test
PYTHONPATH=packages/python/src /tmp/googly23-release-venv/bin/python -m unittest tests.interop.test_mesh -v
/tmp/googly23-release-venv/bin/python scripts/test_all.py
```

Result: TypeScript build/tests and the Python interoperability suite passed.
An authenticated Python caller sent REQUEST with a 50 ms receiver deadline to
both Python and Node handlers that would otherwise take one second. Each
receiver returned correlated `TIMEOUT` with `retryable=false`. The existing
eight-handler RPC saturation and other cross-language tests remained green.
Wrong-endpoint negative checks emitted expected TLS rejection diagnostics.
The full source suite passed: context/site checks, eight Node subtests, both
13-step quickstarts and twelve Python tests.

Untested: mixed REQUEST/RPC saturation, noncooperative Node handler recovery,
wire CANCEL and real LAN behavior.
