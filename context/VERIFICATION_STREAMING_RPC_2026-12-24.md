# JSON streaming RPC verification — 2026-12-24

Environment: Linux loopback, Python 3.12.3, cryptography 41.0.7, Node 24.15.0.

| Command | Result |
|---|---|
| `npm test` in `packages/typescript` | Pass: TypeScript build and 3 Node test files |
| `PYTHONPATH=packages/python/src python3 -m unittest tests.interop.test_mesh.Interop.test_streaming_rpc -v` | Pass: 1 cross-language test |
| `python3 scripts/test_all.py` | Pass: pack/site checks, both quickstarts, npm tests, 14 Python interoperability tests |

The cross-language test covers both sending directions, empty and variable
length JSON streams, pull credit, cancellation, denied invocation, and grant
revocation between chunks in both receivers. The suite exercises loopback TLS
only. Real LAN, alternate platforms, binary streams, concurrent stream load,
crash recovery and external providers remain untested.
