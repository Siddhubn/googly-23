# Architecture
## Boundaries and repo
Monorepo: packages/python/{pyproject.toml,src/googly-23,tests}, packages/typescript/{package.json,src,tests}; protocol/{SPEC.md,schemas,test-vectors}; optional modules under language packages or separate packages; integrations/, examples/, tests/{interop,offline,security,chaos}, benchmarks/, scripts/, docs/, context/. Root LICENSE, NOTICE, SECURITY.md (disclosure policy), CONTRIBUTING.md, CODE_OF_CONDUCT.md, GOVERNANCE.md, CHANGELOG.md, ROADMAP.md and optional CI workflows to be implemented. Keep context/SECURITY.md technical.

Layers: SDK/CLI → module services → permission and request dispatcher → frame codec/session manager → TLS transport → OS sockets. Discovery is independent and untrusted. Native Python and Node each implement protocol; no mandatory companion for native. Browser optional bridge operates as native endpoint with explicitly delegated limited permissions.

## Core components
- IdentityStore: atomic certificate/key persistence in user directory; key not shared between unrelated applications by default (profile); TrustStore: peer exact DER cert, SPKI ID, grants, blocked/revoked state; load before listener. No shared central authority.
- Discovery: mDNS service _googly-23._tcp.local. TXT v=1 and peer hint (opt-in), limited name and capability category hints opt-in; TTL capped; UDP hints cannot update trust. Manual endpoints (host, port, expected peer ID) bypass multicast; no scanning.
- Transport: TCP/TLS 1.3, explicit binds (default loopback; LAN opt-in via CLI/config), OS-assigned port; mTLS, authenticated peer ID from certificate; IPv4 first with IPv6 support gated by tests. Maintain one active session per peer; simultaneous connections resolve after HELLO by smaller lexical peer ID being preferred initiator; if only non-preferred exists keep it; drain duplicate and retry safely.
- Session: bounded parser, state machine, handshake/deadline, correlation map, duplicate cache, heartbeat, reconnect jitter, fair per-stream scheduling, close and cancellation.
- Dispatcher: validates typed operation, checks peer grant, limits, then handler. Internal events separate from user topic names. RPC registration local only. Capability registry immutable snapshots; authenticated listing only.
- File service: receiver owns grant/destination/quotas; storage isolated; manifests and verified chunks. Optional persistent transfer journal.
- Optional services: AI providers, agent/task coordinator, sync, relay, bridge. No imports/network requests unless enabled. No default DB; SQLite optional persistence per module, serialized writes and explicit retention. No global server dependency.

## Flow
Start → validate config → load/generate identity → load trust → bind → register discovery if LAN allowed → discover hints → user verifies and imports both certificates → connect to expected peer → TLS verification + exact pin → HELLO → authorized request → bounded dispatch/response → graceful close. On reconnect renegotiate; no automatic retry of side-effect RPC unless idempotent.

## Dependency guidance
Python asyncio/ssl/socket/json/hashlib/pathlib/sqlite3; audited crypto dependency for X.509 creation and mDNS library if necessary. Node net/tls/crypto/fs/dns, TypeScript declarations; evaluate maintained open-source X.509/mDNS options; no shell openssl prerequisite, no native runtime binaries shipped by googly-23. JSON schema validator optional or small equivalent consistent validation. Audit footprint/license/interop, lock dependencies for build, document runtime ranges. P0 spike: CA trust semantics of self-signed leaf certificates and server/client pin APIs in both runtimes; if unsuitable use a per-peer self-signed CA with pinned issued leaf and update protocol/security via ADR before release. No self-designed cryptography.

## Failure, observability and lifecycle
All operations asynchronous and cancellable; request timeout local monotonic clock; do not depend on synchronized clocks. Public errors stable codes, sanitized logs. Use bounded queues and fail fast when overloaded. Graceful close stops accepting work, cancels requests, unregisters discovery, closes sockets, persists journals and clears secrets from logs. Context manager/close idempotent. Provide local counters/health; no external telemetry, no sensitive payload logging. Expose diagnostic reasons without secrets.
