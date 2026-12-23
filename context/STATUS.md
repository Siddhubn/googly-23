# Persistent development status

Updated 2026-12-23 UTC. Branch master, initial design pack and implementation
were committed to main. Python and Node development alphas are publicly distributed.

## Current phase
P0 foundation and P1 messaging slice in progress.

## Implemented
- MD-01 partial: local P-256 identities, explicit fingerprint pairing, pins,
  grants and revocation, TLS 1.3 mutual authentication.
- MD-03 partial: JSON/binary messages, ACK, bounded inbox, in-memory dedup,
  request/reply with registered handler.
- MD-08 partial: Python async and TypeScript ESM SDKs, local profile CLI.
- MD-17 partial: local wheel, sdist and npm tarball builds.

## Verification
See [verification evidence](VERIFICATION_2026-12-23.md). Shared wire fixtures
and four language-direction loopback exchanges passed. P0/P1 exit gates remain
open. No release readiness claim.

## Remaining
- MD-02 discovery, peer lifecycle, network interface handling and real LAN tests.
- Complete P1 session lifecycle, bounded admission, configuration, CLI and
  security tests. See [limitations](LIMITATIONS.md) and ADR-010 in
  [decisions](DECISIONS.md).
- P2 messaging extensions, RPC, events, files and capabilities, then P3
  hardening. MD-04–07 and MD-09 remain pending.
- P4–P6 optional MD-10–16 and MD-18 remain pending. P7 release gates and P8
  stable release gates and subsequent release approvals remain pending.

## Next actions
1. Implement bounded session admission and persistent session lifecycle.
2. Add opt-in DNS-SD discovery in both SDKs with spoof/expiry tests.
3. Complete CLI/config contracts and expand adversarial and platform coverage.

## Public distribution

PyPI: 0.1.0a1 (wheel and sdist). npm: 0.1.0-alpha.2 (latest tag). Both were installed from their public registries in fresh environments. The npm alpha tag still points to 0.1.0-alpha.1. These are development prereleases.
