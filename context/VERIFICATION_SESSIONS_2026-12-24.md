# Persistent message session verification — 2026-12-24

Environment: Linux, Python 3.12.3 with cryptography 41.0.7, Node 24.15.0.
Loopback TLS only; test profiles created in temporary directories.

| Command | Result |
|---|---|
| `npm test` in `packages/typescript` | Pass: TypeScript build and 3 Node test files |
| `PYTHONPATH=packages/python/src python3 -m unittest tests.interop.test_mesh.Interop.test_persistent_message_sessions -v` | Pass: 1 cross-language test |
| `python3 scripts/test_all.py` | Pass: pack/site checks, both quickstarts, npm tests, 13 Python interoperability tests |

The session test covers Python→Node and Node→Python repeated sends on one
connection, correlated PING/PONG, explicit CLOSE cleanup, and a revoked then
restored message grant on an existing session. It does not exercise a 15-second
automatic heartbeat, a real LAN, alternate OS, crash recovery, concurrent
connects or the remaining stream/file operations. Negative TLS tests emit
expected Python handshake exceptions in the captured log while passing.
