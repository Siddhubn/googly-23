# Event subscription evidence — 2026-12-23

Environment: Linux, Python 3.12, Node 22, loopback TLS, two Python and two Node
profiles in temporary directories. The Python virtual environment was
`/tmp/googly23-release-venv`; TypeScript was built from source. No WAN service
or model was used.

Commands:

```sh
cd packages/typescript && npm test
PYTHONPATH=packages/python/src /tmp/googly23-release-venv/bin/python -m unittest tests.interop.test_mesh -v
/tmp/googly23-release-venv/bin/python scripts/test_all.py
```

Result: Node build and three test files passed. Interop matrix and wire vectors
passed. Python→Node, Node→Python, Python→Python and Node→Node event delivery
passed, with exact topic validation, explicit grant denial and removal of an
active subscriber grant before publishing. The negative wrong-endpoint test
emitted the expected TLS self-signed-certificate rejection log. Loopback tests
needed local socket permissions in this environment.
The full source suite passed: context and site checks, seven Node subtests,
both 13-step local quickstarts and ten Python tests.

Untested: real LAN, supported Windows/macOS systems, subscriber flood under
load, slow-reader throughput, reconnect/resubscribe and session heartbeat.
