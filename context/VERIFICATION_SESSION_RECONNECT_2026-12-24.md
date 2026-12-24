# Persistent session reconnect verification — 2026-12-24

Environment: Linux loopback, Python 3.12.3, Node 24.15.0, mutual TLS.

| Command | Result |
|---|---|
| `PYTHONPATH=packages/python/src python3 -m unittest tests.interop.test_mesh.Interop.test_persistent_message_sessions -v` | Pass: 8 concurrent connects share one channel in each runtime, explicit disconnect/reconnect and a new send in both directions |
| `GOOGLY23_HEARTBEAT_TEST=1 PYTHONPATH=packages/python/src python3 -m unittest tests.interop.test_mesh.Interop.test_automatic_session_heartbeat -v` | Pass: 1 test in 47.397 seconds; both channels remained open past the 45-second idle cutoff and accepted a new message |
| `python3 scripts/test_all.py` | Pass: pack/site checks, quickstarts, npm tests and 24 Python interoperability tests (2 explicit environment/long-duration tests skipped in the default run) |

The long heartbeat test is opt-in so routine local tests remain fast. The
test verifies channel survival, not packet captures or exact heartbeat timing.
No automatic replay, operation multiplexing, packet-loss simulation, real LAN
or alternate-platform session test was run.
