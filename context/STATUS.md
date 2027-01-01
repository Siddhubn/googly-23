# Persistent development status

Updated 2027-01-01 UTC. Source includes persistent-session JSON RPC streaming, explicit task reconciliation and fenced retries, bounded explicit reconnect and dedicated file/session isolation. Python and Node development alphas are publicly distributed and predate current source.

On 2027-01-01, the [100-item issue catalog](ISSUE_BACKLOG_2026-12-31.md) was
matched to 100 labeled GitHub issues across ten requirement areas. These are
open work and validation gaps, not completed implementation claims.

## Current phase
P0 foundation and P1 messaging slice in progress.

Current change: file-manifest primitives were merged to `main` through
[PR #1](https://github.com/Siddhubn/googly-23/pull/1) at merge commit
`f110693`.

The Python/Node quickstarts and feature tour were merged through
[PR #2](https://github.com/Siddhubn/googly-23/pull/2) at `b53f024`. The
15-second plain-language demo and everyday-language generation prompt were
merged through [PR #3](https://github.com/Siddhubn/googly-23/pull/3) at
`fc7c543`. See the linked verification evidence below.

## Implemented
- MD-01 partial: local P-256 identities, explicit fingerprint pairing, pins,
  grants, revocation and persistent peer blocking, TLS 1.3 mutual authentication.
  Python and Node CLIs expose block and untrust. See [blocking evidence](VERIFICATION_BLOCKING_2026-12-23.md).
- MD-02 partial: opt-in IPv4 DNS-SD announcement/lookup, private-source validation, bounded peer cache, TTL and trusted-only filtering. Node `Mesh` now starts discovery in LAN mode, exposes `discover()` and caches candidate endpoints; its CLI `discover` command runs. Real LAN verification pending. See [Node lifecycle evidence](VERIFICATION_NODE_DISCOVERY_2026-12-23.md).
- MD-02 private-interface validation: a Linux non-loopback container bridge carried mutual TLS messages in both language directions and DNS-SD hints in both directions after fixing strict query handling. This is not a physical two-device LAN or alternate-platform result. See [private interface evidence](VERIFICATION_PRIVATE_INTERFACE_2026-12-24.md).
- MD-02 Wi-Fi interface validation: Python and Node bound the host's private Wi-Fi address, exchanged mutual TLS messages and DNS-SD hints in both directions. Both processes ran on the same host; a second physical device remains untested. See [Wi-Fi interface evidence](VERIFICATION_WIFI_INTERFACE_2026-12-25.md).
- MD-02 admission hardening: both listeners request an eight-entry TCP
  backlog and cap active pre-TLS handshakes at eight. Node caps accepted raw
  clients at 32; Python pauses plaintext reads before TLS upgrade. Both
  listeners close pending connections during shutdown. Real 40-client socket
  floods and subsequent trusted connections passed locally. A pre-TLS
  per-source token bucket now admits 64 connections/s with a burst of 128,
  tracking at most 256 source addresses. See [admission evidence](VERIFICATION_ACTIVE_TLS_ADMISSION_2026-12-26.md)
  and [source-limit evidence](VERIFICATION_SOURCE_ADMISSION_2026-12-27.md).
- MD-05 partial: registered RPC and capability listing with per-method grants. Receivers enforce RPC deadlines and an eight-handler admission cap in both SDKs. JSON streaming RPC has pull-driven frame credits, cancellation and per-chunk grant checks. Up to four JSON streams now share a persistent session with concurrent RPC, messages and events in both SDKs; four language pairings passed locally. Schema validation and binary streaming remain pending. See [RPC deadline evidence](VERIFICATION_RPC_DEADLINES_2026-12-23.md), [stream evidence](VERIFICATION_STREAMING_RPC_2026-12-24.md), [session RPC evidence](VERIFICATION_SESSION_RPC_2026-12-25.md) and [session stream evidence](VERIFICATION_SESSION_STREAM_2026-12-25.md).
- MD-07 partial: authenticated standalone capability advertisement, prefix filtering, availability and bounded metadata/list size in both SDKs. Four language pairings passed locally. See [capability evidence](VERIFICATION_CAPABILITIES_2026-12-23.md).
- MD-06 partial: deterministic bounded manifests and Linux receiver-approved,
  grant-gated directory transfer with verified staging, same-owner restart
  resume and verified commit in both SDKs. Four language pairings and both
  cross-language restart directions passed. Sender handles now report verified
  byte progress and cooperate with wire CANCEL; inbox setup expires staging
  older than 24 hours. See [transfer evidence](VERIFICATION_FILE_TRANSFER_2026-12-24.md)
  and [lifecycle evidence](VERIFICATION_FILE_LIFECYCLE_2026-12-24.md).
  Negotiated ordered manifest pages now carry up to 16 MiB of canonical
  manifest data, with cross-language transfer and digest-denial tests. See
  [page evidence](VERIFICATION_FILE_PAGES_2026-12-24.md). Aggregate storage
  accounting now includes committed trees and staged reservations across
  configured inboxes. See [quota evidence](VERIFICATION_AGGREGATE_QUOTA_2026-12-25.md).
  Dedicated mutual-TLS file transfer now has a cross-language test proving
  that pending file acceptance does not block session RPC, messages or PING.
  See [isolation evidence](VERIFICATION_FILE_SESSION_ISOLATION_2026-12-26.md).
  Duplicate chunk reads now use no-follow handles anchored to the staging
  directory in both SDKs; symlink and stage-swap denial tests pass. See
  [storage evidence](VERIFICATION_FILE_STORAGE_2026-12-30.md).
  Resume scans now pin staging directories, bound chunk reads and reject
  symlink, FIFO, oversized-chunk and stage-swap substitutions in both SDKs.
  Duplicate reads also reject FIFOs without blocking. See
  [scan evidence](VERIFICATION_FILE_SCAN_2026-12-30.md).
  Final assembly now revalidates staged chunks through pinned no-follow
  handles; both SDKs reject a deterministic post-scan symlink swap. See
  [commit evidence](VERIFICATION_FILE_COMMIT_2026-12-30.md).
  Output trees now use pinned directory handles in both Linux receivers;
  nested commits pass and an output-directory symlink swap is denied. See
  [output evidence](VERIFICATION_FILE_OUTPUT_2026-12-30.md).
  Platform validation remains pending.
- 13 local source capabilities are exercised in matching Python and Node quickstarts. The numbered demos cover local identities/invitations/pairing/grants, mutual TLS, JSON/binary messaging and receipt, request/reply, authenticated capability listing, registered RPC, and local manifest hashing. This does not imply LAN testing or file transfer.
- MD-03 partial: JSON/binary messages, ACK, bounded inbox, in-memory dedup,
  request/reply with registered handler, and bounded per-peer broadcast fanout
  and async message iterators in both SDKs. See [broadcast evidence](VERIFICATION_BROADCAST_2026-12-23.md)
  and [iterator evidence](VERIFICATION_MESSAGE_ITERATORS_2026-12-23.md).
  Request handlers now enforce receiver deadlines and share an eight-handler
  admission cap with RPC. See [request evidence](VERIFICATION_REQUEST_DEADLINES_2026-12-23.md).
  An explicit authenticated session now carries repeated acknowledged
  messages, request/reply, capability listing, concurrent JSON RPC, exact-topic
  events and PING/PONG
  over one TLS connection in both SDKs. Concurrent
  connects coalesce and explicit disconnect/reconnect is available. See
  [session evidence](VERIFICATION_SESSIONS_2026-12-24.md) and
  [reconnect evidence](VERIFICATION_SESSION_RECONNECT_2026-12-24.md), plus
  [event session evidence](VERIFICATION_SESSION_EVENTS_2026-12-25.md). A
  100-cycle two-direction loopback session cleanup test passed; see
  [stress evidence](VERIFICATION_SESSION_STRESS_2026-12-26.md).
  Explicit reconnect now retries only connection setup, up to five attempts
  within the caller deadline. Real Python and Node peer restarts passed;
  see [bounded reconnect evidence](VERIFICATION_BOUNDED_RECONNECT_2026-12-26.md).
  Opt-in maintained sessions now reconnect in the background and resubscribe
  exact topics in both SDKs. Cross-language peer restarts passed in both
  directions, and an in-flight RPC failed without replay. See
  [maintenance evidence](VERIFICATION_MAINTAINED_SESSIONS_2026-12-27.md) and
  [usage](../docs/MAINTAINED_SESSIONS.md).
  Maintenance retries now use bounded exponential jitter across longer
  outages; stopping during a failed connection returns promptly in both
  SDKs. See [outage evidence](VERIFICATION_MAINTENANCE_OUTAGE_2026-12-28.md).
- MD-04 partial: exact-topic subscriptions and best-effort event delivery over
  mutual TLS in both SDKs. Four language pairings, denial and grant removal
  passed locally. Closing an idle subscription now sends UNSUBSCRIBE and waits
  for ACK in both SDKs. See [event evidence](VERIFICATION_EVENTS_2026-12-23.md)
  and [unsubscribe evidence](VERIFICATION_UNSUBSCRIBE_2026-12-23.md).
- MD-08 partial: Python async and TypeScript ESM SDKs, local profile CLI.
  Remote protocol errors now preserve validated codes, retry flags and
  correlated request IDs in both SDKs. See [error evidence](VERIFICATION_ERRORS_2026-12-23.md).
- MD-17 partial: local wheel, sdist and npm tarball builds. A source wheel and
  npm tarball installed from local artifacts with offline registry access and
  passed import/CLI smoke checks. The current source rebuilt all three
  artifacts; installed wheel and npm tarball exchanged bidirectional session
  streams over mutual TLS. See [artifact evidence](VERIFICATION_ARTIFACT_INSTALL_2026-12-23.md)
  and [current artifact evidence](VERIFICATION_CURRENT_ARTIFACTS_2026-12-25.md).
- MD-10 partial: optional local text provider registration, model listing,
  one-shot generation and JSON streaming through registered RPCs in both SDKs.
  Optional local embedding callbacks now provide model discovery and bounded
  vector results. Method and provider grants are enforced. No model, provider
  process or external API is included. See [AI transport evidence](VERIFICATION_AI_TRANSPORT_2026-12-24.md)
  and [embedding evidence](VERIFICATION_EMBEDDINGS_2026-12-25.md).
- MD-11/12 partial: optional task offer/start/status/cancel and
  agent cards/delegation over registered handlers in both SDKs. The
  cross-language test covers both directions, cancellation, schema denial,
  idempotency conflict and grant removal. See [agent task evidence](VERIFICATION_AGENT_TASKS_2026-12-24.md).
  Workers now support an optional private durable journal with conservative
  restart recovery and status-renewed leases in both SDKs. See
  [task recovery evidence](VERIFICATION_TASK_RECOVERY_2026-12-24.md).
  Optional owner journals record completed results and fence uncertain attempts
  after restart. Cross-language journal exchange and status transition checks
  passed locally. See [owner journal evidence](VERIFICATION_TASK_OWNER_2026-12-25.md).
  Workers can now send an optional authenticated terminal callback to the
  selected owner attempt, guarded by a task-scoped callback grant. See
  [callback evidence](VERIFICATION_TASK_CALLBACK_2026-12-25.md).
  Optional progress heartbeats now renew worker leases after owner acceptance,
  with cross-language mutual TLS tests in both directions. See
  [heartbeat evidence](VERIFICATION_TASK_HEARTBEAT_2026-12-25.md).
  Cancel acknowledgement now refreshes worker status when available, avoiding
  a false cancelled owner snapshot after a completion race. See
  [cancel race evidence](VERIFICATION_TASK_CANCEL_RACE_2026-12-25.md).
  An explicit owner recovery query can now reconcile a confirmed terminal
  worker outcome after restart without renewing a running lease or replaying
  work. See [reconciliation evidence](VERIFICATION_TASK_RECONCILE_2026-12-25.md).
  Explicit retries on the same worker now require a locally idempotent handler,
  the original payload and increasing attempt generations up to two; stale
  callbacks and status requests are fenced. See [retry evidence](VERIFICATION_TASK_RETRY_2026-12-26.md).

## Verification
See [baseline evidence](VERIFICATION_2026-12-23.md), [DNS-SD evidence](VERIFICATION_DNS_SD_2026-12-23.md) and [file manifest evidence](VERIFICATION_FILES_2026-12-23.md). Shared wire fixtures
and four language-direction loopback exchanges passed. The full test runner now
executes both numbered quickstarts. See [showcase evidence](VERIFICATION_SHOWCASE_2026-12-23.md). P0/P1 exit gates remain open. No release readiness claim.

The plain-language video is a 15-second captioned illustration with a prompt
for longer narration and translated subtitles. It is not a screen recording.
See [plain-language video evidence](VERIFICATION_PLAIN_LANGUAGE_VIDEO_2026-12-23.md).

## Remaining
- MD-02 discovery, peer lifecycle, network interface handling and real LAN tests.
- Complete P1 session lifecycle, bounded admission, configuration, CLI and
  security tests. See [limitations](LIMITATIONS.md) and ADR-010 in
  [decisions](DECISIONS.md).
- P2 event lifecycle and file transfer remain partial. RPC/capabilities and MD-06 need further hardening. P3 hardening and MD-09 remain pending.
- P4–P6 optional MD-10–16 and MD-18 remain largely pending. Worker journal,
  owner snapshots, terminal callbacks, lease renewal and explicit terminal reconciliation are partial task slices; durable callback replay and automatic reconciliation,
  reassignment, approval and agent lifecycle remain. P7 release gates and P8
  stable release gates and subsequent release approvals remain pending.

## Next actions
1. Test DNS-SD on a physical private IPv4 LAN with two devices and across OS interfaces.
2. Validate long-running reconnect/resubscription lifecycle on a physical
   two-device LAN and alternate platforms.
3. Complete remaining file race/platform validation and cross-language security tests.

## Public distribution

PyPI: 0.1.0a1 (wheel and sdist). npm: 0.1.0-alpha.2 (latest tag). Both were installed from their public registries in fresh environments. The npm alpha tag still points to 0.1.0-alpha.1. These are development prereleases.
