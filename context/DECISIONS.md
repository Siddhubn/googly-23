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
