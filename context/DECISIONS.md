# Architecture decision log
Proposed decisions pending validation; not statements of implemented behavior.
| ADR | Decision | Rationale / validation |
|---|---|---|
| ADR-001 | Apache-2.0 source, optional OSS modules | permissive; audit dependency licenses |
| ADR-002 | independent Python/TS native core, shared protocol | no mandatory daemon; interoperability fixtures |
| ADR-003 | TCP/TLS1.3 mTLS pinned bilateral certs | reviewed TLS vs custom crypto; verify self-signed leaf support both runtimes P0 |
| ADR-004 | strict UTF-8 JSON + u32 BE framing; base64 binary | low dependencies, debug/interop; benchmark overhead, no custom binary codecs initially |
| ADR-005 | LAN opt-in, discovery hints independent of trust | protect machine by default, manual fallback |
| ADR-006 | owner-coordinated at-least-once-safe tasks with leases | avoids unproven consensus; no exactly-once effects |
| ADR-007 | multi-value register sync, explicit conflicts | predictable offline convergence; no universal DB sync |
| ADR-008 | browser companion first, relay separate E2E profile | browser restrictions and relay confidentiality |
| ADR-009 | core release independent optional gates | lightweight; preserve full roadmap |
Use templates/ADR.md for new/revised decisions; update protocol/schema/tests and status together.

## Implementation evidence, 2026-12-23

ADR-003 remains the selected design. Python ssl and Node tls successfully
interoperate with P-256 self-signed leaf certificates as explicit trust anchors,
TLS 1.3, ALPN googly-23/1 and exact DER pins. The hostname is not the identity;
chain verification remains enabled and the peer ID and certificate pin are
checked before application frames. Unique certificate subjects prevent
ambiguous trust anchors. Evidence is in tests/interop/test_mesh.py.
Python uses cryptography and Node uses @peculiar/x509 for certificate issuance.
This verifies Linux loopback only.

ADR-010: The initial messaging slice uses one TLS connection per operation.
This keeps connection ownership and failure handling simple while the session
manager is developed. Persistent sessions, heartbeat, connection arbitration,
and reconnect behavior remain required before P1 can be marked complete.
Broadcast is local fanout using this operation-bound transport. One call accepts
up to 32 distinct peer IDs, performs at most eight sends concurrently, and
returns one result per peer. It adds no wire operation or automatic retry.

## ADR-011: LAN discovery implementation profile

Implement DNS-SD with bounded IPv4 mDNS packets in both runtimes and no
additional dependency. Advertisements carry protocol version, peer ID and a
private IPv4 endpoint. Discovery remains a hint and cannot create trust or
authorization. Require an explicit private-interface bind and match the
advertised IPv4 address to the packet source before caching. TTL is capped at
30 seconds and the in-memory cache at 256 peers. IPv6 discovery is deferred
until both implementations have conformance and real-network evidence.

## ADR-012: Bounded v1 file manifest primitives

The Python and TypeScript SDKs share a restricted RFC 8785-compatible manifest
domain containing strings, arrays, objects and safe integers. File data is
hashed in 65,536-byte chunks and as a whole. Relative POSIX paths are required,
with NFC normalization, control/path traversal rejection, reserved Windows
component rejection, and case-insensitive collision checks. Symlinks and
special files are rejected. The initial single-page manifest is capped at
512 KiB and 4096 entries. This decision only defines local manifest
primitives. It does not authorize or claim transfer behavior. Resumable
protocol handling remains gated on persistent session, receiver staging,
quotas and commit validation.

## ADR-013: Exact-topic event subscriptions

The first MD-04 slice opens one authenticated TLS connection per subscription.
The publisher grants `event.subscribe:<topic>` and the subscriber grants
`event.receive:<topic>`. The publisher accepts at most 32 subscriptions and
sends events with up to eight concurrent writes. It rechecks grants before
each write; the receiver rechecks before yielding. This uses existing v1
SUBSCRIBE, ACK, EVENT and UNSUBSCRIBE frames. No protocol version change.
Retention, replay, reconnection and heartbeat remain separate session work.

## ADR-011 implementation correction: Node discovery lifecycle

The Node DNS-SD parser and multicast service existed, but `Mesh` had not
started or exposed the service. The LAN-opt-in peer now creates it only after
the TLS listener is bound, stops it on close, and fails start if multicast
setup fails. Discovered addresses remain untrusted candidates; cached
endpoints are still checked against the paired TLS certificate and pin on use.

## ADR-014: Receiver-owned RPC deadline and handler admission

Both receivers cap active RPC handlers at eight and return `BUSY` for a ninth.
The wire `timeout_ms` sets a receiver deadline; expiration returns `TIMEOUT`.
Python cancels the handler task through asyncio timeout. Node supplies an
AbortSignal to the handler and retains its admission slot until the handler
settles, including after the caller receives `TIMEOUT`. A noncooperative Node
handler can retain a slot; releasing it early would allow unbounded work.

## ADR-015: Persistent local peer blocking

`block(peer)` retains the peer's pinned certificate in the trust profile with
`blocked=true`, closes local active sockets and rebuilds the server trust
context. `untrust(peer)` removes the trust entry, equivalent to revocation.
Reactivation requires an explicit, fingerprint-verified pairing operation.
Discovery may still observe a blocked peer as an untrusted hint.

## ADR-016: Bounded authenticated capability registry

Both SDKs keep at most 128 local capabilities and limit the complete listing
frame to 512 KiB. Metadata is capped at 16 KiB per entry. Advertisements are
copied at registration and are returned only to peers granted
`capability.list` over authenticated TLS. A standalone advertised capability
does not register or authorize a callable RPC method. This uses the existing
CAP_LIST/CAP_RESULT v1 wire contract.

## ADR-017: Async message iteration over the bounded inbox

`messages()` in both SDKs consumes the same 128-message inbox used by the
existing receive API. Concurrent consumers divide messages; there is no
implicit broadcast. Closing a peer wakes waiting iterators, which drain any
remaining buffered messages and then finish. No wire change or additional
queue is introduced.

## ADR-018: Validated remote errors

Both SDKs validate the three required ERROR body fields and known protocol
codes before constructing a typed MeshError. They preserve retryability and
the correlated request ID, while leaving the remote message out of exception
text. Local errors default to nonretryable. The application must still decide
whether a particular operation is safe to retry.

## ADR-019: Shared handler admission for request/reply

REQUEST and RPC_REQUEST now share the receiver's eight-handler cap. Both
enforce wire `timeout_ms` and return correlated `TIMEOUT` or `BUSY` errors.
Python cancels a timed-out request handler. Node supplies an AbortSignal and
retains its slot until handler settlement, as for RPC. This preserves bounded
admission while the session manager and wire CANCEL remain pending.

## ADR-020: Subscription close handshake

Both SDKs attempt UNSUBSCRIBE/ACK on an idle, healthy subscription and bound
the wait to two seconds. A concurrent event read or broken socket closes the
connection directly; the publisher removes its subscription in the handler's
finalization path. No retention or automatic resubscribe is introduced.

## ADR-021: Incremental persistent message session

An explicit `connect` opens the existing mutual TLS and HELLO protocol, then
uses a correlated PING/PONG to establish a long-lived message channel. Repeated
acknowledged MESSAGE frames are serialized over it. Heartbeat is every 15
seconds; the receiver closes after 45 seconds without an inbound frame. One
inbound message session per peer prevents duplicate passive channels. Permission
checks and deduplication run on every message, so grant changes take effect
without a reconnect. Other operations retain their existing one-shot channels
until multiplexing, cancellation and backpressure are implemented. No wire
schema changed.

## ADR-022: Pull-driven JSON RPC streams

Registered streaming RPCs run on a dedicated authenticated connection. The
receiver advertises a stream ID, and each consumer pull issues byte credit.
The sender waits for credit and rechecks the grant before advancing the handler
iterator, then accounts for the encoded frame length. A 256 KiB outstanding
credit ceiling and 64 KiB DATA frame cap bound buffering. CANCEL targets the
original request ID and is cooperative; stream END carries terminal status.
This isolates stream lifecycle while full session multiplexing remains open.

## ADR-023: Optional framework-neutral local AI provider

The first AI slice lives in separate Python and npm modules with no additional
dependencies or core import side effects. A process explicitly registers local
provider callbacks and text model metadata. Authenticated callers need both a
reserved RPC method grant and `ai.infer:<provider>`; model listing filters by
the latter. Requests bound message count, text bytes and generation options.
No remote metadata selects an endpoint and no model is downloaded. External
provider implementations, embedding and routing require separate evidence.

## ADR-024: Private chunk staging and resumable directory commit

The receiver chooses a private mode-0700 inbox and supplies an explicit local
acceptance callback. Bilateral TLS and `file.offer` plus scoped `file.receive`
grants precede staging. A UUID-named private staging directory holds a small
owner/digest/inbox journal and flat verified chunks, so untrusted relative
paths never address staging files. Reoffers with the same owner, UUID and
digest rescan chunk hashes and return missing ranges. Commit assembles a
private tree, verifies whole-file hashes and renames to the UUID destination.
The sender accounts for full encoded frame credit and waits for each ACK.
This slice retains single-frame manifests and a per-inbox quota. Full cleanup,
race and platform gates remain open. HELLO now advertises `files:1`; both SDKs
accept unknown valid extensions and acknowledge only their common version.

## ADR-025: Answer only bounded local DNS-SD queries

The discovery parsers intentionally reject DNS query packets. Earlier
listeners attempted to parse before checking the query bit, so a newly started
peer was visible only if its one-time announcement was observed. Both SDKs
now recognize only the exact service query bytes, answer at most once per
private source address per second, and continue rejecting other malformed
packets. The response remains an untrusted endpoint hint; mutual TLS pinning
is required before application data.

## ADR-026: Registered agent work over bounded task RPCs

Optional task and agent modules use reserved authenticated RPC methods and
the existing per-method grant check. The worker additionally checks task
submit/status/cancel and agent delegation grants. Offer records immutable
payload digest, owner, attempt and generation zero before start; start is
separate so an offer never runs work by itself. Local handlers validate a
restricted schema subset, report progress and honor cancellation. The caller
polls status with a task handle. State is bounded and memory-only, and the
initial deadline ceiling is 30 seconds. Durable leases, callbacks, approval
and retries require a separate follow-up design and tests; this slice does
not promise exactly-once effects.

## ADR-027: Cooperative file cancellation and verified progress

File transfer handles expose a local snapshot of bytes whose chunk ACK was
received and a cancellable wait. When cancellation is observed between chunks,
the sender sends CANCEL targeting the original FILE_OFFER ID; the receiver ACKs
and retains verified staging for a later same-owner resume. An already
completed transfer is not reversed. On inbox configuration, both SDKs remove
inactive UUID staging directories whose directory mtime is older than 24
hours. No background sweeper runs, and aggregate profile quota remains open.

## ADR-028: Coalesced connect and explicit safe reconnect

Each SDK keeps one in-flight session opening per peer, so concurrent connect
callers receive the same authenticated channel. Python shields the shared
opening task from one caller's cancellation. Explicit disconnect closes the
channel; reconnect performs a new TLS, HELLO and PING handshake. Neither API
automatically replays an unacknowledged message, because receiver acceptance
may already have occurred. A real 47-second idle test confirmed that Python
and Node heartbeat traffic keeps both directions alive beyond the 45-second
receiver idle limit. Full operation multiplexing remains separate work.

## ADR-029: Optional atomic worker journal and poll-renewed leases

Both task workers can use an explicitly configured private JSON snapshot
journal. Each state transition is atomically replaced and synced before the
offer/start/cancel acknowledgment. The file is capped at 2 MiB and 128 records;
no service or database dependency is added. Completed outcomes and idempotency
keys survive restart. Accepted or running entries become
`FAILED/RECOVERY_UNCERTAIN`, and a duplicate offer cannot rerun them. This is a
worker-side safety boundary, not an owner journal or exactly-once guarantee.
An authenticated status poll renews a bounded lease, while a local watchdog
expires unattended work and fences its result. Deadline now caps at five
minutes; lease caps at 30 seconds. External effects remain cooperative and
cannot be undone when a handler ignores cancellation. A future owner journal,
callbacks, attempt generations and operator policy are required before safe
reassignment.

## ADR-030: Negotiated canonical manifest pages

The existing `files:1` one-frame offer remains for manifests up to 512 KiB.
Peers that both advertise `file_pages:1` can send a size-and-count offer plus
ordered 32 KiB `FILE_PAGE` frames containing the canonical JSON bytes. The
receiver caps assembly at 16 MiB, requires exact page order and lengths,
checks the SHA-256 digest and canonical re-encoding before local approval or
staging. This separate extension preserves transfer interoperability with
older peers. A larger manifest offered to an older peer is rejected. The
existing 1 GiB quota, 4096-entry limit and Linux-only receiver policy remain.

## ADR-031: Correlated concurrent calls on persistent sessions

Outgoing Python and TypeScript sessions now use one reader loop and a bounded
map of request IDs to pending replies. Writes are ordered, while a slow RPC
handler can finish after later fast calls. Inbound sessions enforce the same
per-method grants and eight-handler cap as one-shot RPC; pending calls fail on
connection loss and are never replayed. Messages, request/reply, capability
listing, RPC and heartbeats share the TLS channel. Streaming RPC, events and
files retain separate connections until their independent flow control and
cancellation can be integrated safely.

## ADR-032: Explicit local embedding callbacks

Embedding is a separate optional provider registration and RPC method. Each
peer still supplies its own installed model and callback; the SDK never
selects a hosted endpoint or downloads weights. `ai.embed:<provider>` and the
method grant are both required. Requests cap text count and bytes; responses
require one finite, equal-width vector per input, a matching model ID and a
bounded frame. Discovery exposes embedding models only to peers with the
provider grant. No vector database or automatic model routing is implied.

## ADR-033: Bounded event queues on persistent sessions

Exact-topic SUBSCRIBE, EVENT and UNSUBSCRIBE now share an authenticated
persistent session when one exists. The publisher retains the existing
per-topic grant and subscriber cap; the caller still checks event receive
grants on each frame. Each local subscription has a 32-event queue. An
unexpected, malformed or overflowing event closes the session rather than
allowing unbounded buffering or silently promising delivery. Session closure
ends all subscriptions; resubscription after reconnect remains explicit.
Standalone subscriptions continue working without a session.

## ADR-034: Aggregate logical file storage quota

The receiver now serializes offer preparation and commit across all configured
inboxes. It counts the declared sizes of staged transfers and the logical file
sizes of committed UUID transfer trees across unique inbox roots before
accepting a new offer. The aggregate cap remains 1 GiB. Scans reject malformed
staging metadata and stop after 8192 committed/staged entries, bounding work.
The sender cannot bypass the cap by spreading transfers across inbox names or
by completing a transfer before starting the next. Unrelated local files and
concurrent modification by the same OS user remain outside this accounting
model; the inbox must be private to the process profile.

## ADR-035: Conservative durable owner snapshots

A version 2 private task journal stores both worker records and bounded owner
snapshots. A completed result becomes visible through a local owner-status API.
An owner attempt interrupted by process restart becomes
`FAILED/RECOVERY_UNCERTAIN`; no offer, start or side effect is replayed. Version
1 worker-only journals are read and migrated on startup. Owner status updates
validate progress and error fields, cannot regress from RUNNING to ACCEPTED,
and cannot overwrite a terminal snapshot. Python and Node journals are
interchangeable. This slice does not implement callback reconciliation,
generation fencing beyond zero, operator-approved reassignment or exactly-once
effects.

## ADR-036: Authenticated optional task completion callback

Workers persist a terminal task outcome before attempting a reverse RPC to
`googly-23.tasks.complete`. The owner accepts only the selected peer, task ID,
attempt ID and generation with `tasks.callback:<type>` and the RPC method
grant. Identical callbacks are acknowledged idempotently; conflicting or
stale outcomes are rejected. Delivery failure never restarts a handler or
changes the worker's durable result. Owners can still poll status. Reverse
connectivity and explicit grants are required, so callback delivery is not
promised. Retry and reconciliation remain separate work.

## ADR-037: Owner-approved progress heartbeats

The worker sends progress heartbeats over the same authenticated task callback
boundary. The owner checks the selected peer and attempt, scoped callback
grant, nonterminal state and local deadline before returning a lease duration.
The worker renews its local lease only after a valid acceptance received
before its previous lease expires. The interval is one third of the proposed
lease, bounded between 100 milliseconds and 10 seconds to cap callback rate.
Owner status polling remains an independent renewal path. Missed callbacks
never trigger automatic replay, and a completed or uncertain owner cannot
renew a stale worker attempt. Optional owner journals store the lease and
deadline with snapshots; older version 2 journals still load and recover
pending attempts conservatively.

## ADR-038: Bounded JSON streams on persistent sessions

An open authenticated session now carries up to four concurrent JSON RPC
streams along with ordinary correlated calls and events. A per-stream ID and
request ID bind OPEN, DATA, END, CREDIT and CANCEL. Each caller buffers at
most one DATA frame per stream and replenishes exact received frame bytes
only after application consumption. Each receiver has one bounded pending
credit control per stream, preserves the eight-handler cap and rechecks the
method grant before each chunk. A malformed or overflowing stream frame
closes the session; ending or cancelling one stream does not close other
operations. The existing dedicated stream path remains for calls without an
open session. This reuses the v1 wire contract, so no new frame type or
extension is required. File transfer remains on a dedicated connection.

## ADR-039: Nonrenewing worker snapshots for owner recovery

A recovered owner retains `FAILED/RECOVERY_UNCERTAIN` until it explicitly
queries the exact worker attempt through `googly-23.tasks.snapshot`. The new
registered method enforces the usual authenticated RPC method grant and
`tasks.status:<type>`, but unlike ordinary `status` it never extends a worker
lease. A confirmed terminal response can replace the uncertain local record
and is persisted before returning. A running or uncertain response leaves the
owner record fenced. Unknown workers, missing grants and malformed responses
do not trigger retries or state changes. This avoids renewing unsafe work
merely to discover its state. It is a method-level extension of `tasks:1`,
with no new wire frame; older peers may return `NOT_FOUND` and keep the owner
uncertain. Durable callback replay and safe generation increments remain open.

## ADR-040: Close Python connections before waiting for server shutdown

Python's asyncio TLS server can keep `wait_closed()` pending while a live
inbound connection remains. The mesh shutdown now closes tracked active
writers before awaiting server shutdown. A bidirectional Python/Node session
test keeps the remote peer online while Python closes; the installed wheel
also passed the same lifecycle check after rebuilding. This changes local
cleanup order only and does not change the wire protocol.

## ADR-041: Explicit same-worker task retries with generation fencing

An owner may explicitly retry a terminal failed, cancelled or expired task
on its original worker with the same payload digest and idempotency key.
Only a locally registered idempotent handler accepts a new attempt, and the
prior handler must have finished cleanup. Generations increase monotonically
from zero to at most two; callbacks, status requests and handles from older
attempts are rejected. The owner persists the new attempt before the offer.
A definitive authenticated offer rejection restores the prior owner record;
an ambiguous transport failure fences the new attempt as uncertain. A
recovered uncertain owner must opt in explicitly if it cannot reconcile.
This does not claim exactly-once effects or make a remote handler safe by
itself. There is no automatic retry or reassignment to a different worker.

## ADR-042: Bound raw TCP admission without changing TLS verification

Both SDK listeners request an eight-entry OS TCP backlog. Node's TLS server
also caps accepted raw connections at 32 before authentication, so stalled
TLS handshakes count against the connection ceiling. Existing five-second
handshake timeouts, mutual TLS and post-handshake authorization remain. A
backlog is not an eight-active-handshake semaphore, and Python's application
connection cap still begins after TLS establishment. A separate transport
admission design is required for that stricter limit.

## ADR-043: Keep file transfers on dedicated authenticated TLS connections

The `files:1` exchange starts with FILE_OFFER and owns a credit-controlled
chunk/commit sequence. Existing persistent sessions multiplex message, RPC,
event and JSON stream frames. For v1, file transfer keeps a separate mutual
TLS connection with the same certificate pin and grant checks. This isolates
bulk disk I/O and receiver acceptance pauses from session control traffic
without inventing a new file substream contract. A cross-language test held
a Node-to-Python FILE_OFFER pending on receiver approval while Python used its
session for RPC, acknowledged messaging and PING, then completed transfers
in both directions. Session file multiplexing is therefore not a core gate
for v1; resumability, quota and physical platform tests remain separate file
gates. The dedicated connection counts toward the existing connection cap.

## ADR-044: Bound retries to explicit session reconnection setup

`reconnect` first closes the old session, then makes at most five connection
attempts within one caller deadline. Transport refusal/reset/timeout receives
exponential 250 ms to 10 s backoff with bounded jitter. Trust, TLS and HELLO
validation run afresh on every attempt; authorization and protocol failures
are not retried. This retries only session establishment, never a message,
RPC, file chunk or task whose prior outcome might be unknown. Explicit
reconnect does not turn on background reconnection or resubscription.

## ADR-045: Cap pre-TLS handshakes at the listener

Each listener admits at most eight connections that have not completed TLS.
Python accepts plain TCP with a synchronous callback that pauses reading
before any application data can enter the stream buffer, then upgrades that
writer to server-side TLS with the existing five-second timeout. Only the
upgraded writer enters the existing peer certificate, ALPN, exact pin and
HELLO checks. Node counts raw TCP connections on the TLS server's connection
event and destroys excess sockets before the secure-connection callback. A
fallback timer clears a pending Node slot after 5.5 seconds because the TLS
error event does not reliably expose the raw socket's address tuple. Both
SDKs close pending sockets on shutdown. This is a process-local concurrency
cap, not a per-source rate limit or a guarantee about the OS accept backlog.

## ADR-046: Bound TCP arrivals by observed source IP before TLS

Each listener applies a process-local token bucket to the accepted socket's
source address before creating a TLS handshake. The shared initial defaults
are 64 connection attempts per second, burst 128, and at most 256 tracked
addresses. A denied socket is closed without a protocol response; no trust
or application frame is involved. The map evicts the oldest address when
full and is cleared on listener shutdown. This complements the global
eight-pending-handshake cap. Multiple devices behind one NAT share a budget;
source rotation can avoid a bucket but cannot bypass the global cap. These
limits are not a firewall or network-wide denial-of-service guarantee.

## ADR-047: Opt-in maintained sessions resubscribe without replay

A caller may opt into background maintenance for one trusted peer and an
explicit list of exact topics. The supervisor connects or reconnects through
the existing mutual TLS and HELLO path, then subscribes each topic again
before reporting readiness. A single callback receives events from each
new subscription. Pending RPC, message and stream operations on the old
session fail with UNAVAILABLE and are never replayed. Event delivery remains
best effort with no retention across the outage. Authorization failures stop
the supervisor; temporary transport failures retry through the bounded
explicit reconnect routine. Closing the handle stops attempts and closes its
session. Existing one-shot subscriptions and explicit reconnect semantics
remain available. This introduces no new wire frame.

## ADR-048: Stop maintenance promptly during outages

The maintained-session supervisor uses capped exponential backoff with
jitter between failed connection cycles, resetting after a successful TLS
session. Python cancels its asyncio task and pending connect directly. Node
lets the handle stop waiting immediately, while the in-progress bounded
connection attempt retains its own deadline; any late successful session is
closed without subscribing or replaying application operations. The delayed
attempt is a documented residual resource cost. Closing an active handle
closes its owned session. This changes local lifecycle only, not the wire.

## ADR-049: Pin staged duplicate chunk reads to directory handles

On Linux, a duplicate FILE_CHUNK is verified through a no-follow file
descriptor opened relative to a no-follow staging-directory descriptor.
Node uses the corresponding open directory handle through its Linux
`/proc/self/fd` path and a bounded read. Both implementations reject a
symlinked final chunk and a replaced symlink staging directory, while
preserving identical verified duplicate handling. This closes the
check-then-reopen path in duplicate-chunk storage. Manifest scanning,
multi-entry commit and atomic no-overwrite publication need their own
directory-handle and collision-race work; this change does not claim full
same-user filesystem race resistance or add a wire extension.

## ADR-050: Pin and bound staged chunk reads during resume scanning

On Linux, both receivers open the staging directory without following links,
then open each chunk relative to that handle without following links. They
check regular-file type and exact expected size, read no more than one expected
chunk plus one byte, and unlink invalid entries through the pinned directory.
Nonblocking opens reject FIFOs without waiting for a writer; duplicate chunk
verification uses the same flag. A valid chunk still resumes without reupload.
This is a local storage hardening change and does not alter `files:1`. Final
commit still uses path-based reads and directory publication; atomic
no-overwrite under concurrent same-user mutation remains open.

## ADR-051: Revalidate chunks during final assembly

The resume scan is a planning step, not authority to reuse a chunk later.
During final commit, both Linux receivers reopen each chunk through a pinned
staging-directory handle with no-follow and nonblocking flags, check regular
type and exact size, read at most the expected length plus one byte, and
verify its manifest digest before writing the output. The full-file digest
remains a second check. This prevents a symlink or FIFO inserted after resume
scanning from being consumed during commit. Output construction, inbox root
pinning, and atomic no-overwrite directory publication remain separate work.

## ADR-052: Construct file output through pinned directory handles

On Linux, both receivers create the temporary output inside a pinned staging
directory and descend into each manifest directory through no-follow handles.
Files are created relative to those handles, with exclusive no-follow opens.
Before publication, the output directory's inode is compared with the opened
handle, and the source and destination paths for rename are anchored to open
staging and inbox handles. A deterministic output-directory symlink swap is
rejected without writing to the outside tree. Normal nested-directory commit
tests pass. The inode comparison and destination absence check precede rename;
they do not provide atomic no-overwrite against concurrent same-user mutation.
