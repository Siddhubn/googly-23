# Development checkpoint — 2026-12-26

The session lifecycle milestone merged as PR #38. It added 100
Python-initiated and 100 Node-initiated mutual TLS session connect/close
cycles, with zero tracked sessions/sockets afterward. The next change adds
explicit same-worker idempotent task retry with generations 0–2, stale
attempt fencing and cross-language tests. See `STATUS.md` and
`VERIFICATION_TASK_RETRY_2026-12-26.md` for results.

Resume on `main` after this change merges. Preserve the user-owned untracked
`docs/.Rhistory`. The local prerelease artifacts are untracked and newer than
the published alphas. They have not been published.

Next engineering work: bounded pre-handshake admission and automatic session
reconnect, file transfer/session lifecycle decisions, durable task callback
replay and safe reassignment/approval policy. Physical two-device LAN and
macOS/Windows/ARM64 tests require those environments. Do not mark the PRD or
context pack complete until their gates are actually met.

## Later core admission slice

After the retry merge, both listeners request an eight-entry TCP backlog;
Node caps raw accepted TCP connections at 32 before TLS. A 40-client raw
socket test and the full Node 21/21, Python 50-test package gate passed.
See [admission evidence](VERIFICATION_TCP_ADMISSION_2026-12-26.md). The
stricter eight-active-handshake limit still needs a dedicated admission
mechanism in both runtimes.

## File/session boundary

ADR-043 keeps `files:1` on a dedicated mutual-TLS connection. A real
cross-language test held receiver approval pending while a persistent
session continued RPC, acknowledged messaging and PING; transfers completed
in both directions. See [isolation evidence](VERIFICATION_FILE_SESSION_ISOLATION_2026-12-26.md).

## Bounded explicit reconnect

Both SDKs retry only connection establishment on explicit `reconnect`, at
most five attempts within the caller timeout. A real cross-language restart
test passed both directions. See [reconnect evidence](VERIFICATION_BOUNDED_RECONNECT_2026-12-26.md).
