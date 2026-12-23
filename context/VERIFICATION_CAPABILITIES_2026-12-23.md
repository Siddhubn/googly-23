# Capability advertisement evidence — 2026-12-23

Environment: Linux, Python 3.12, Node 22, four temporary profiles over
mutually authenticated loopback TLS. Commands:

```sh
cd packages/typescript && npm test
PYTHONPATH=packages/python/src /tmp/googly23-release-venv/bin/python -m unittest tests.interop.test_mesh -v
/tmp/googly23-release-venv/bin/python scripts/test_all.py
```

Result: TypeScript build and tests passed. The cross-language matrix passed
Python→Python/Node and Node→Python/Node capability listings. Each peer
advertised `sensor.temperature`; filtered listings returned only that name.
Invalid wildcard names and metadata larger than 16 KiB were rejected in both
SDKs. Existing RPC, messaging and event checks remained green. The negative
wrong-endpoint test emitted the expected TLS certificate rejection log.
The full source suite passed: context/site checks, eight Node subtests, both
13-step quickstarts and eleven Python tests.

Untested: real LAN, Windows/macOS, hostile paired peer sending malformed
CAP_RESULT, large registry stress, and capability update propagation.
