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

## Current main at this checkpoint

`main` reached merge commit `67a0b62` through PR #50. The latest source
gate passed Node 22/22 and Python 57 tests with two environment skips. Fresh
wheel and sdist installs and a local npm tarball install with a prepopulated
dependency tree passed import checks. The only working-tree item
left outside Git is the user-owned `docs/.Rhistory`.

The project is not PRD complete. The highest-priority open core gates are
file race and cross-platform validation, independent security
and performance evidence, and release readiness. Optional modules still
need the policy and recovery work listed in `STATUS.md` and `LIMITATIONS.md`.
Two-device physical LAN and macOS/Windows/ARM64 execution cannot be claimed
from this Linux host. No current-source package was published.

## Active TLS admission follow-up

PR #44 adds a strict
eight-pending-handshake process cap before TLS completes in both SDKs.
Python pauses accepted TCP reads before the TLS upgrade; Node counts raw
TCP sockets before its secure callback. Both listeners close stalled
handshakes during shutdown. The 40-client flood and trusted recovery tests
passed, as did Node 21/21 and Python 53 tests (two environment skips).
Local wheel, sdist and npm tarball builds passed checksum and offline
artifact smoke checks. See
[active admission evidence](VERIFICATION_ACTIVE_TLS_ADMISSION_2026-12-26.md).
Physical platform validation remains open.

## 2026-12-27 source admission slice

PR #46 implements a bounded pre-TLS
per-source token bucket in both SDKs, with defaults shared in the config
fixture. Deterministic burst/refill/eviction tests passed in both languages;
the full local gate passed Node 22/22 and Python 54 tests with two
environment skips. See
[source admission evidence](VERIFICATION_SOURCE_ADMISSION_2026-12-27.md).
Background reconnect/resubscription and physical two-device or alternate-OS
validation remain open. Preserve `docs/.Rhistory`; do not publish the
current-source artifacts under the existing public prerelease versions.

## 2026-12-27 maintained-session slice

PR #48 adds opt-in background reconnect and
exact-topic resubscription to both SDKs. Cross-language peer restart tests
passed in both directions, including event delivery before and after each
restart, revocation shutdown, and failure without replay of an in-flight
RPC. The local gate passed Node 22/22 and Python 56 tests with two
environment skips. Local release artifacts built and passed checksums; see
[maintenance evidence](VERIFICATION_MAINTAINED_SESSIONS_2026-12-27.md).
This does not validate physical two-device LAN or macOS/Windows/ARM64, and
does not close the remaining PRD/acceptance gates.

## 2026-12-28 maintenance outage follow-up

PR #50 adds prompt handle stop
during an unreachable peer connection and capped exponential retry jitter
in both SDKs. Focused cross-language tests closed both handles in under one
second during outage, then validated recovery and event resubscription after
1.5-second peer interruptions. See
[outage evidence](VERIFICATION_MAINTENANCE_OUTAGE_2026-12-28.md).
The full local gate passed Node 22/22 and Python 57 tests with two
environment skips. Local wheel, sdist and npm tarball builds, checksums
and offline installation smoke checks passed. The public prereleases were
not updated.
Physical two-device and macOS/Windows/ARM64 validation remain unavailable
on this host. Preserve the user-owned `docs/.Rhistory`.

## 2026-12-30 duplicate chunk storage slice

Branch `hardening/duplicate-chunk-nofollow` pins duplicate chunk reads to
no-follow staging-directory and chunk handles in both SDKs. Local tests
accept a valid duplicate and reject chunk symlink and stage-directory
replacement attempts without reading an outside file. See
[storage evidence](VERIFICATION_FILE_STORAGE_2026-12-30.md).
The full local gate passed Node 23/23 and Python 58 tests, with two
environment skips. Local wheel, sdist and npm tarball builds, checksums
and offline installation smoke checks passed. The public prereleases were
not updated. Manifest scanning and final directory publication retain
path-based race exposure;
do not mark MD-06 complete. Preserve `docs/.Rhistory` and do not publish
current-source artifacts under existing prerelease versions.
