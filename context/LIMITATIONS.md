# Known limitations and open decisions
Design only: no package code, tested runtime, performance measurements, actual registry lookup/name ownership, publication or security audit. Public package names and dependency versions unverified. Verify current API versions and runtime support during implementation.
- P0 must verify both runtime X.509 self-signed leaf/ALPN/verification behavior and strict duplicate-key parsing; if unsuitable change via ADR, never weaken crypto.
- Default loopback requires explicit LAN configuration and bilateral pairing; multicast unavailable/client isolation may require manual endpoint or different network. Offline still needs physical/logical path.
- Native browser raw sockets unavailable; companion/local signaling and permissions required. Mobile/ARM/IPv6 not validated.
- Clear JSON/base64 overhead; manifest single-frame size limits file size until pagination implemented; file quotas limit default total.
- Memory dedup not durable across restarts; no exactly-once effects, global consensus or universal database replication. Sync baseline direct writers only, not arbitrary DB or transitive signed histories.
- AI models separately provisioned, local provider resource limits; no automatic distributed GPU pooling or making cloud-only AI offline.
- Relay/store-forward requires separate secure profile; no anonymity or infinite range. Sensitive domains need deployment review/compliance; not safety-critical/emergency replacement.
- Core privacy defaults do not guarantee all third-party integrations have no network traffic until tested.

## Current implementation limitations (2026-12-23)

The alpha is an incomplete development build. Manual endpoints and explicit
pinning work on Linux loopback. mDNS discovery, full configuration precedence,
persistent sessions, heartbeat, robust connection/handshake admission limits,
complete error mapping, cancellation and full CLI conformance remain open.
The initial API takes a profile directory and explicit endpoint. Python and Node
profiles must not be modified concurrently by multiple processes. Stop a peer
before changing its profile with the CLI. Trust-store updates are atomic but
concurrent updates can be lost. Windows ACL handling and macOS/Windows behavior
are unverified. Do not deploy on untrusted networks yet.

P2–P7 features and release gates remain unimplemented. The package names are
provisional and registry ownership/availability has not been checked. No
independent security audit or performance benchmark has been completed.
