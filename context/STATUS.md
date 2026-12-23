# Persistent development status

Updated 2026-12-23 UTC. Source changes are committed to main. Python and Node development alphas are publicly distributed.

## Current phase
P0 foundation and P1 messaging slice in progress.

Current local change: file-manifest primitives are committed on
`feature/file-manifest-primitives`. The GitHub integration denied branch
creation and the CLI could not resolve GitHub, so this milestone is not yet
available in the remote repository or merged into `main`.

## Implemented
- MD-01 partial: local P-256 identities, explicit fingerprint pairing, pins,
  grants and revocation, TLS 1.3 mutual authentication.
- MD-02 partial: opt-in IPv4 DNS-SD announcement/lookup, private-source validation, bounded peer cache, TTL and trusted-only filtering. Real LAN verification pending.
- MD-05 partial: registered non-streaming RPC and capability listing with per-method grants. Schema validation, cancellation and streaming remain pending.
- MD-06 partial: deterministic bounded manifest creation and validation in both SDKs, with a shared canonicalization fixture and unsafe path/link rejection. Transfer protocol, staging, acceptance, resume and commit are not implemented.
- MD-03 partial: JSON/binary messages, ACK, bounded inbox, in-memory dedup,
  request/reply with registered handler.
- MD-08 partial: Python async and TypeScript ESM SDKs, local profile CLI.
- MD-17 partial: local wheel, sdist and npm tarball builds.

## Verification
See [baseline evidence](VERIFICATION_2026-12-23.md), [DNS-SD evidence](VERIFICATION_DNS_SD_2026-12-23.md) and [file manifest evidence](VERIFICATION_FILES_2026-12-23.md). Shared wire fixtures
and four language-direction loopback exchanges passed. P0/P1 exit gates remain
open. No release readiness claim.

## Remaining
- MD-02 discovery, peer lifecycle, network interface handling and real LAN tests.
- Complete P1 session lifecycle, bounded admission, configuration, CLI and
  security tests. See [limitations](LIMITATIONS.md) and ADR-010 in
  [decisions](DECISIONS.md).
- P2 events and file transfer remain pending. RPC/capabilities and MD-06 manifests are partial. P3 hardening and MD-09 remain pending.
- P4–P6 optional MD-10–16 and MD-18 remain pending. P7 release gates and P8
  stable release gates and subsequent release approvals remain pending.

## Next actions
1. Test DNS-SD on a real private IPv4 LAN and across OS interfaces.
2. Implement persistent sessions, bounded handshake admission and reconnect lifecycle.
3. Implement events/pub-sub and complete file transfer after the session layer, with cross-language security tests.

## Public distribution

PyPI: 0.1.0a1 (wheel and sdist). npm: 0.1.0-alpha.2 (latest tag). Both were installed from their public registries in fresh environments. The npm alpha tag still points to 0.1.0-alpha.1. These are development prereleases.
