# Known limitations and open decisions
The original design baseline precedes the source SDKs and development package releases. Performance measurements and an independent security audit remain open. Verify current optional integration APIs and runtime support during implementation.
- P0 must verify both runtime X.509 self-signed leaf/ALPN/verification behavior and strict duplicate-key parsing; if unsuitable change via ADR, never weaken crypto.
- Default loopback requires explicit LAN configuration and bilateral pairing; multicast unavailable/client isolation may require manual endpoint or different network. Offline still needs physical/logical path.
- Native browser raw sockets unavailable; companion/local signaling and permissions required. Mobile/ARM/IPv6 not validated.
- Clear JSON/base64 overhead; paged manifests have a 16 MiB assembly cap and file quotas limit default total.
- Memory dedup not durable across restarts; no exactly-once effects, global consensus or universal database replication. Sync baseline direct writers only, not arbitrary DB or transitive signed histories.
- AI models separately provisioned, local provider resource limits; no automatic distributed GPU pooling or making cloud-only AI offline.
- Relay/store-forward requires separate secure profile; no anonymity or infinite range. Sensitive domains need deployment review/compliance; not safety-critical/emergency replacement.
- Core privacy defaults do not guarantee all third-party integrations have no network traffic until tested.

## Current implementation limitations (2026-12-23)

The alpha is an incomplete development build. Manual endpoints and explicit
pinning work on Linux loopback. mDNS discovery, full configuration precedence,
full multiplexed sessions, reconnect, robust connection/handshake admission limits,
complete error mapping, cancellation and full CLI conformance remain open.
Typed protocol ERROR frames carry code, retryability and request correlation
to both SDKs. Local socket, TLS and timeout failures still need consistent
MeshError mapping; callers may encounter runtime-specific exceptions there.
RPC handlers are limited to eight concurrent calls per receiver and observe a
receiver deadline. Node handlers must honor the supplied AbortSignal for prompt
resource release; a handler that never settles keeps its slot occupied.
JSON RPC streams share an established persistent session, or use a dedicated
TLS connection when no session exists. Each stream sends one DATA frame per
consumer credit with a 64 KiB encoded frame cap; a session allows four active
streams and one queued frame each. Cancellation is cooperative; handlers must
stop their own external work. Binary streams, schema validation and durable
progress are not implemented. A Node stream
handler that never resolves its iterator step can retain a handler slot after
the socket deadline until that step settles.
Current wheel, sdist and npm tarball passed local offline artifact builds and
install smoke checks on Linux x86_64. The offline pip checks relied on a
system-provisioned cryptography package, and npm used a prepopulated cache;
dependency-closed air-gapped installation and other platforms remain untested.
File transfers use a separate authenticated TLS connection even when a
persistent session exists. This isolates file acceptance and disk I/O; a
pending offer did not block session RPC, messaging or PING in a loopback
cross-language test. Each transfer still consumes a connection slot, and
physical LAN throughput/fairness remain unmeasured.
The same cap and deadline now apply to request/reply handlers. Neither API
currently supports wire cancellation or automatic safe retry.
Explicit session `reconnect` retries transport setup at most five times
within one deadline; it never replays an application operation. Background
reconnection, automatic resubscription and endpoint failover remain open.
Capabilities can be advertised and listed, with availability and metadata,
but there is no push update, signed discovery hint, or automatic provider
health checking. An advertised capability does not make an RPC callable.
Blocking persists in the local trust profile and closes active sockets.
Current socket tracking closes connections for all peers on a block or revoke;
per-peer connection ownership remains session-manager work.
Broadcast is a bounded set of individual sends. Delivery can succeed for some
peers and fail for others. It has no group transaction or durable queue.
The async message iterator reads the same volatile inbox as the polling API;
messages are lost on process exit and separate consumers divide the queue.
Exact-topic events are available in the current source SDKs. Subscriptions
use one connection each and have no heartbeat, automatic resubscribe,
retention or replay. A successful publish write does not prove application
consumption. Slow or disconnected subscribers can lose events.
Subscription close attempts a bounded UNSUBSCRIBE acknowledgement when idle;
concurrent reads and failed connections use socket closure for cleanup.
Explicit sessions carry acknowledged MESSAGE frames, request/reply,
capability listing, concurrent JSON RPC and exact-topic events over one TLS connection, and
exchange PING/PONG every 15 seconds. The receiver closes an idle session
after 45 seconds and admits one inbound session per peer. The current session
does not multiplex files or automatically
reconnect. Concurrent calls to connect for one peer now share an opening
attempt; explicit `disconnect` and `reconnect` do not replay messages.
The initial API takes a profile directory and explicit endpoint. Python and Node
profiles must not be modified concurrently by multiple processes. Stop a peer
before changing its profile with the CLI. Trust-store updates are atomic but
concurrent updates can be lost. Windows ACL handling and macOS/Windows behavior
are unverified. Do not deploy on untrusted networks yet.

P2–P7 features and release gates remain incomplete. PyPI and npm development
prereleases exist, while current source changes are newer than those packages.
No independent security audit or performance benchmark has been completed.
The current source wheel and npm tarball passed local offline installation
checks with preprovisioned Python system dependencies and a populated npm
cache. A clean dependency-closed offline bundle, fresh sdist installation and
all platform artifact gates remain unverified.

## File transfer slice

Both SDKs expose deterministic, bounded v1 file manifests and Linux-only
receiver-approved directory transfer. FILE_OFFER/ACCEPT/CHUNK/COMMIT/RESULT,
verified staging and same-owner restart resume passed four local language
pairings. Negotiated `file_pages:1` supports ordered 32 KiB pages for manifests
up to 16 MiB and 4096 entries, while legacy peers remain limited to a 512 KiB
single-frame manifest. The current 1 GiB transfer quota still prevents
multi-GiB claims. The 1 GiB aggregate scan covers configured inbox staging
reservations and committed transfer trees; unrelated files in those directories
are not included. Sender handles report verified bytes and send cooperative
CANCEL between chunks. Inbox setup removes UUID staging older than 24 hours,
but there is no background sweeper. A process running as the same
OS user must not modify the private staging or inbox directory concurrently;
race resistance against that adversary is unproven. Windows and macOS path
safety is unverified, so the Node receiver rejects file configuration there.
Duplicate, resume-scan and final-assembly chunk reads are now no-follow, bounded and pinned to
the staging directory handle in both SDKs, with symlink, FIFO, oversized-chunk
and stage-swap denial tests. A deterministic post-scan symlink swap is rejected
at commit. Temporary output tree construction now uses pinned no-follow
directory handles, and a swapped output directory is rejected before
publication. The final inode check and destination absence check are separate
from rename; atomic
no-overwrite behavior under a same-user collision is not proven.
Disk-full, collision races, high concurrency and transfer throughput remain
untested. Do not call this complete files:1 conformance yet.

## Optional local AI transport

`googly_23.ai` and the npm `googly-23/ai` subpath expose generic registered
local text and embedding providers. This does not run inference by itself.
Text listing, one-shot generation, JSON delta streaming and bounded embedding
vectors are implemented. There is no Ollama/llama.cpp adapter, speech,
multimodal input, automatic routing, model transfer or agent delegation. The Node provider callback must
cooperate with the transport deadline to stop external work. Provider metadata
is advisory and must not be used as a URL or authorization source.

## Optional agent task foundation

The task module accepts only registered safe handlers, an intentionally small
schema subset, a 64 KiB canonical payload and a maximum five-minute deadline.
It keeps at most 128 task records and four running handlers per worker process.
Offer, start, status and cancel are authenticated RPCs with task type grants.
Agent cards delegate to this task module and have no automatic model or shell
authority. An optional worker journal preserves terminal outcomes and
idempotency keys; accepted/running tasks recover as uncertain failures and are
never automatically replayed. Status polling renews a bounded worker lease.
The owner journal now preserves completed outcomes and marks in-flight
attempts uncertain after restart. The default memory mode loses state on
restart. Explicit same-worker retries are limited to a handler registered
as idempotent, an identical payload and two higher generations. There is no
automatic retry/reassignment, checkpoint or human approval token. Node handlers must
observe AbortSignal for prompt resource release; ignored cancellation can
hold a handler slot and external effects cannot be rolled back. This is not
complete distributed task or agent lifecycle conformance.
Terminal callbacks are optional and best effort. They require reverse
connectivity and explicit grants on the owner. Progress heartbeats can renew
short worker leases only while reverse connectivity and grants remain valid;
they do not replace owner polling when unavailable. There is no durable
callback retry queue or reconnect replay. An owner can explicitly reconcile a
confirmed terminal worker outcome after restart through a nonrenewing status
snapshot, but there is no automatic reconciliation or reassignment.
Cancel acknowledgement does not prove that work stopped; the owner makes a
best-effort status check after the acknowledgement. If that check fails, the
local snapshot remains at its prior state until a later callback or poll.

## DNS-SD discovery slice

IPv4 DNS-SD encode/decode, opt-in advertisement and lookup are implemented in
both SDKs. Shared packet vectors and expiry/trust-filter unit tests pass.
Node `Mesh` now starts and stops DNS-SD in LAN mode and exposes discovery to
its SDK and CLI; a unit test verifies trusted filtering and endpoint caching.
Discovery starts only when LAN mode and a private IPv4 bind are explicitly
configured. The earlier baseline had no non-loopback private-interface test.
On 2026-12-24 a non-loopback Linux container bridge at 10.0.1.1 became
available for a same-host test. Both SDKs exchanged messages and DNS-SD hints
over it. The physical Wi-Fi address was 22.0.0.109/22 and is intentionally
rejected by the private-interface guard. No second device on a physical LAN
or macOS/Windows system was available, so those gates remain open.
One loopback multicast observation confirmed Python received a Node
announcement. The reverse direction is intentionally filtered because loopback
is not a LAN interface. Windows/macOS multicast behavior, interface changes,
real subnet behavior, cache poisoning and spoofed mDNS flood handling need
further verification. Hints are never trust. A discovered endpoint is used
only after the peer ID is already trusted and mutual TLS validates the exact
certificate pin.
On 2026-12-25 the active Wi-Fi address was private (10.50.0.175/24), and a
same-host Python/Node test bound that interface and exchanged messages and
DNS-SD hints. This exercises the Wi-Fi interface path but not a second device,
physical multicast propagation, client isolation or firewall behavior.
Both SDK listeners request an eight-entry TCP backlog and cap pre-TLS
handshakes at eight. Node caps raw accepted TCP clients at 32; Python's
established-connection check runs after TLS. The kernel may queue additional
TCP connections. A Node handshake that fails before TLS can retain its
pending slot until the 5.5-second fallback timer; Python releases its slot
when the upgrade task ends. A bounded per-source TCP token bucket now runs
before TLS. It uses the observed source IP, so clients behind the same NAT
share a budget and rotating source addresses can evade one bucket; the
global pending-handshake cap remains. Neither local limit nor same-host
tests establishes physical LAN or alternate-OS behavior.

## Maintained session recovery

The new opt-in maintenance handle reconnects and resubscribes exact topics
after a connection loss. It does not retain events during an outage or
replay an in-flight operation. Callback errors stop maintenance. A handle
owns one peer session; applications that also call explicit `disconnect` or
`reconnect` on that peer should close the handle first. Long outages trigger
repeated bounded reconnect cycles with exponential jitter. Node handle close
now returns promptly during connection setup and closes a late successful
session; its underlying connection attempt can still run until its existing
deadline. The cross-language restart test ran on loopback only. Physical LAN interruptions,
interface changes and other OS event-loop behavior remain unvalidated.
