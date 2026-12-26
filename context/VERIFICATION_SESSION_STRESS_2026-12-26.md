# Repeated session lifecycle verification — 2026-12-26

Host: Linux x86_64, Python 3.12.3, Node 24.15.0, loopback mutual TLS.
Command: `timeout 75s env PYTHONPATH=packages/python/src python3 -m unittest
tests.interop.test_mesh.Interop.test_repeated_session_connect_close_releases_resources -v`.
Result: exit 0, 1 test passed in 6.329 seconds.

One Python peer and one Node peer paired explicitly, then completed 100
Python-initiated and 100 Node-initiated session connect/disconnect cycles.
After the cycles, Python's active writer and inbound-session collections and
Node's inbound-session and tracked-socket collections were empty. This tests
local lifecycle cleanup; it is not a memory trend, physical LAN, alternate
platform or automatic reconnect result.

`python3 scripts/test_all.py` passed after this change: Node 16/16 and
Python 44 tests with two environment skips. The physical-interface test
and long heartbeat test were not run by that command.
