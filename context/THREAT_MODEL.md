# Threat model
Assets: private keys, peer grants, files, prompts/context, model access, task effects, service availability, local machine resources. Actors: unauthenticated LAN peer, malicious paired peer, compromised agent/provider, malicious file sender/relay, browser origin, dishonest metadata, dependency attacker, local account compromise. Trust boundaries: network→TLS→parser→authz→handler→storage/provider; browser→companion; optional relay; human approval. Local root compromise/physical capture and radio jamming are outside prevention scope; document residual risk.

| Threat | Mitigation | Evidence |
|---|---|---|
| Spoof discovery/MITM | treat hints untrusted, mTLS chain+exact pin, explicit OOB pair | wrong cert, same name/different cert, spoofed mDNS |
| Replay/duplicate | TLS no 0-RTT, bounded ID cache, durable idempotency where supported | duplicate IDs, reconnect/restart, key reuse conflict |
| Escalation | deny by default, scoped grants + schema, revocation closes active sessions | every method unauthorized; revocation mid-stream |
| Parser attack | strict UTF8/JSON, caps, depth, duplicate keys, fuzz | invalid length, truncation, duplicate member, number overflow |
| DoS | per-peer/global quotas, timeout, credits, bounded queue | flood, slowloris, slow consumer, connection cap |
| File traversal/overwrite | manifest strict, no symlink, safe exclusive staging, no overwrite default | absolute/drive/UNC, .., symlink swap, malicious Unicode |
| Disk exhaustion | quota reservation, staged chunks, stale cleanup | disk-full, forged size, concurrent reservations |
| Remote code/shell | registered handlers, input validation, no arbitrary exec | unsupported method, shell payload inert |
| Agent injection | untrusted payload, independent permission + approval | malicious tool output cannot grant access |
| SSRF | configured local provider endpoint only; restrict redirects/private address policies | spoof provider URL, redirect to metadata |
| Browser origin | exact allowlist, explicit pairing token bound to origin, CSRF and DNS rebinding protection | hostile Origin/Host, expired token, CSRF |
| Relay snooping | opt-in, E2E nested auth/encryption, route caps, no plaintext fallback | untrusted relay reads no payload, forged hop |
| Secret logging | redact metadata, no payloads/tokens, opt-in local audit | test logs for seeded secrets |
| Supply chain | OSS inventory, locked dev builds, review, SBOM, signed release where available | inspect artifact/deps, offline rebuild |
| Lost key | revoke, fresh bilateral invitation, no silent replacement | invalid/expired cert and rotated key |
| Malicious sync | scoped doc, bounded operations, conflict preservation | unauthorized writes, corrupt/version gap |
| Worker duplication | lease fencing + idempotency, no exactly-once promises | late results, deadline, crash after effect |

Residual risks: a trusted peer can see data explicitly sent to it; approved handler can have bugs; memory/disk resident plaintext may be accessible to local compromise; metadata traffic analysis; multicast leaks presence; no availability guarantee, no regulatory/safety certification. Security review before stable release and after auth/protocol changes; responsible disclosure via maintainer-configured private channel.
