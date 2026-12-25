# Persistent-session JSON streaming RPC verification — 2026-12-25

Branch: `feature/session-streaming-rpc`, based on `main` at `aeb601f`.
Environment: Linux x86_64, Python 3.12.3, Node 24.15.0. Four language
pairings used local mutual TLS loopback. Public alpha packages predate source.

Command: `python3 scripts/test_all.py`, output captured at
`/tmp/googly23-session-stream-final.log`. Result: exit 0. Pack validation,
site check, TypeScript build, both quickstarts and Node 14/14 tests passed.
Python runner passed 40 tests with 2 environment skips.

Focused commands: `timeout 30s env PYTHONPATH=packages/python/src python3
-m unittest discover -s tests/interop -p test_mesh.py -k
test_streaming_rpc -v` and the same command with
`-k test_session_stream_python_and_node_pairings`. Both passed. The tests
cover Python→Node, Node→Python, Python→Python and Node→Node session streams;
concurrent streams; four-stream admission; shared RPC and PING traffic;
cooperative CANCEL; method-grant removal between chunks; stream reuse after
cancel; and active-stream failure on session disconnect. Existing dedicated
stream tests continue to pass.

The caller buffers one DATA frame per stream and replenishes exact received
frame bytes only after application consumption. The receiver caps concurrent
session streams at four, pending credit at one control frame per stream and
active handlers at eight. JSON only. File transfer still uses dedicated TLS.
No physical two-device LAN or alternate OS was tested; see the separate
[Wi-Fi interface evidence](VERIFICATION_WIFI_INTERFACE_2026-12-25.md).
