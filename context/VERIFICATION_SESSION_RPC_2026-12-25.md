# Persistent session RPC evidence — 2026-12-25

Source branch: `feature/session-rpc-multiplex`.

- A live Python-to-Node session ran a slow RPC concurrently with a fast RPC; the fast result arrived before the slow handler finished, and the receiver kept one inbound session.
- A live Node-to-Python session completed concurrent RPC calls. Both directions also exchanged request/reply and capability listing on the session.
- Grant removal denied RPC without closing the channel; restoring the grant allowed another call.
- Disconnect failed a pending RPC with `UNAVAILABLE`, without automatic replay.
- `python3 scripts/test_all.py` with local socket access: 30 Python tests passed, 2 environment skips. TypeScript compilation and tests passed within the runner. The disconnect case was rerun separately after it was added.

These tests use local loopback. Session stream/file/event multiplexing, physical LAN, alternate platforms and independent security review remain open.
