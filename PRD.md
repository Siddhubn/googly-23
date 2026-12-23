# googly-23 — Product Requirements Document
Version 1.0 (engineering design baseline) | 2026-12-23 | status: proposed, not implemented

## 1. Mission
**Connect anything. Collaborate anywhere. Cloud optional.** googly-23 is an embeddable decentralized local communication layer for humans, applications, devices, local AI models and agents. It is not a chat application, an AI model, a VPN, or a distributed GPU runtime. The same interoperable protocol powers an async Python SDK, TypeScript/Node SDK, CLI and optional adapters. A developer installs a package, starts a peer, discovers endpoints, explicitly establishes trust, and exchanges information without writing networking infrastructure.

## 2. Non-negotiables
- Apache-2.0 recommended for original source; compatible open-source dependencies only. Commercial and personal use, redistribution and self-hosting permitted by license. No mandatory fees, paid APIs, proprietary runtimes, hosted services, free-tier dependencies, billing, accounts, keys from external vendors, telemetry or external calls.
- Once software and optional local models/resources are provisioned, operate without WAN/DNS. Installation from public registries may need internet; provide offline artifacts and local build/test workflow. Hardware, electricity, connectivity and future registry policies are not guaranteed free.
- No mandatory databases, containers, daemons, AI frameworks or model downloads in the minimal SDK. Use bounded memory, streaming and async processing. Optional modules separately load/install; no external runtime for core.
- Secure by default; discovery is not trust. Explicit bilateral pairing/preprovisioned trust, scoped authorization, revocation, no arbitrary code execution, no blanket filesystem/network access, no silently altered firewall or public binding.
- Native target: Linux, macOS, Windows; x86-64/ARM64; Python 3.11+ and Node 22+ as initial proposed baselines (validate maintained versions before release). Raspberry Pi, containers, hotspot, Ethernet, Wi-Fi, loopback, compatible VPN/manual endpoints. Browser/native mobile use supported adapters only, not nonexistent raw socket APIs.
- No fake features, invented tests, benchmarks, compatibility, audit or registry availability claims. Incomplete features visibly experimental/planned. No publishing or public account changes without explicit approval.

## 3. Personas and outcomes
| Persona | Job | Outcome |
|---|---|---|
| App developer | Put offline networking in existing app | No manual sockets, IP management or broker |
| AI developer/agent | Locate a trusted capability and delegate | Typed tasks, streaming, results and explicit approvals |
| Local AI user | Phone uses laptop inference | Private AI on LAN, no per-token provider fees |
| Student/researcher | Share notes/models and split work | Local collaboration with modest hardware |
| Business/operator | Maintain local workflows during WAN outages | Event exchange and controlled reconciliation |
| Home/IoT user | Share files and device events | Local-only interoperable communication |
| Maintainer | Integrate, audit, fork, distribute | Reproducible build and protocol compatibility |

## 4. Scope and feature requirements
IDs below are stable traceability keys. C = core/initial stable candidate, O = optional advanced module (complete vision; separate release gates), E = experimental/platform-dependent. No optional feature may weaken C.

| ID | Class | Requirement |
|---|---|---|
| MD-01 | C | Persistent cryptographic identity, local trust, pairing/import, permission grants, revoke/block, encrypted mutual authentication, rotation and reset |
| MD-02 | C | mDNS/DNS-SD, manual endpoints, peer arrival/expiry, interface changes, dedup, connection management, version checks |
| MD-03 | C | Structured/binary direct messaging, acks, deadlines, duplicate suppression, request/reply, group/broadcast fanout |
| MD-04 | C | Local topic publish/subscribe, authorization, filters, bounded subscriber queues; explicit delivery semantics |
| MD-05 | C | Registered typed RPC, input/output validation, per-method permissions, cancellation, streaming and backpressure |
| MD-06 | C | File/directory streaming with explicit acceptance, manifests, integrity, resumable verified chunks, progress and quotas |
| MD-07 | C | Authenticated capability advertisement, discovery/filter, availability, versions and metadata, revocation |
| MD-08 | C | Python/Node interoperable async SDKs, common wire contract, CLI, config, diagnostics, lifecycle, errors |
| MD-09 | C | Offline, privacy, reliability, resource limits, security tests, telemetry off, benchmark/release evidence |
| MD-10 | O | Local AI inference/embedding/voice/multimodal adapters, discovery, routing, model transfer/cache by explicit consent |
| MD-11 | O | Agent cards, task delegation/lifecycle, approval, artifacts, checkpoint/context handoff, interoperability adapters |
| MD-12 | O | MCP discovery and authorized tools/resources/prompts through standard local adapters |
| MD-13 | O | Distributed independent tasks, scheduling, workers, leases, idempotency, failure handling and persistence |
| MD-14 | O | Offline document/KV/state sync, version vectors, conflict resolution, reconnection, optional CRDT adapters |
| MD-15 | E | Browser companion or local WebRTC signaling, secure origin allowlist; mobile/native transport adapters |
| MD-16 | E | Authorized multi-hop/store-and-forward relays, end-to-end encryption, quotas and route expiration |
| MD-17 | C | Public buildable wheel/sdist/npm tarball, license, docs, offline bundles, package-name verification, controlled publication |
| MD-18 | O | Integration adapters, realistic runnable examples, framework hooks and local monitoring |

## 5. Use-case catalog
These are capabilities enabled by infrastructure, not domain apps promised in the package. Every scenario requires compatible peers, a reachable network, explicit authorization and, where relevant, local models or application logic.

| Domain | Concrete scenarios | Enablers |
|---|---|---|
| Human ↔ human | One-to-one/group offline chat; photos/videos/documents/folders; file dedup/resume; local announcements; classroom/family/team exchange; opt-in clipboard; offline editing; store-and-forward | 01–06,14,16 |
| Human ↔ AI | Phone → laptop local LLM; streamed chat; private tutor; document analysis; shared local RAG; voice input/STT/TTS; offline translation; accessibility; approved conversation sync; progress, file results, user approvals | 03,05–07,10–14 |
| AI ↔ AI | Agent identity and discovery; typed task offers; delegation; coding/review/testing; collaborative research; shared memory/context with consent; tool sharing; distributed RAG/indexing; multimodal pipelines; progress, cancellation, checkpoint, retry, reassignment; MCP/A2A bridge | 01,05–07,10–13 |
| Local AI infrastructure | Discover Ollama/llama.cpp/self-hosted endpoints, embeddings, vector DB, CPU/GPU/RAM/model metadata; route independent inference; transfer model once; content-addressed artifacts; local load balancing, STT/TTS, multimodal; no implicit GPU pooling | 06,07,10,13 |
| Software development | Local service discovery; event bus/webhooks; cross-language APIs; test/build workers; build/package caches; config/artifact distribution; local logs and health; collaborative editors; development server/database discovery; debugging coordination; peer-assisted deployment (registered authorized handlers only) | 02–09,13,14,18 |
| Education | Offline exams (app-specific integrity), materials, tutors, assignments, accessibility, campus tools | 03–07,10,14 |
| Healthcare/legal/accounting | Authorized private records and document processing; no compliance claims | 01,05,06,10 |
| Agriculture/rural | Local farm sensors, irrigation status, alerts, regional information, offline knowledge/AI | 04,07,10,18 |
| Retail/restaurants | Orders to kitchen displays, POS/inventory updates, offline reconciliation (app owns financial transactions) | 04,05,14 |
| Manufacturing/construction | Telemetry, equipment status, worksite docs; not safety-critical control | 03,04,06,07 |
| Events/transportation | Local announcements, ticket validation and operational device exchange (not safety-critical) | 03–07 |
| Research | Independent dataset processing and computational jobs | 05,06,13 |
| Entertainment/gaming | LAN session discovery, state events, media transfer, collaboration | 02–06,14 |
| Smart homes/IoT/robotics | Local device discovery, telemetry, permissioned commands and coordination; hardware adapters optional | 02,04,05,07,18 |
| Emergency coordination | Local messaging and resource information where network remains available; not an emergency-service replacement | 03,04,16 |
| Existing projects | SynkGrid networking; PortaLLM/Asuras local AI and agents; Talking Database authorized MCP tools; namooru-RCB local multiplayer; Legal Case Compass local retrieval | 01–18 as applicable |

## 6. UX and products
Illustrative *target* imports (package names not verified):
```python
from googly_23 import Mesh
async with Mesh(name="laptop") as mesh:
    peers = await mesh.discover(timeout=3, trusted_only=True)
    if peers:
        await mesh.send(peers[0].id, {"text": "Hello"})
```
```ts
import { Mesh } from "googly-23";
const mesh = await Mesh.create({ name: "laptop" });
try {
  const peers = await mesh.discover({ timeoutMs: 3000, trustedOnly: true });
  if (peers.length) await mesh.send(peers[0].id, { text: "Hello" });
} finally { await mesh.close(); }
```
First-run CLI creates identity, reports a pairing invitation, explicit matching fingerprints and grants; next run reconnects automatically. Manual address fallback when multicast is blocked. All sensitive modules opt in, config unnecessary for safe basic start. Diagnostic command explains problems without modifying OS security.

## 7. Product requirements by phase
- P0: design freeze, shared schemas and test vectors; repository/context/CI.
- P1: identities, pairing/TLS, framed transport, discovery, messaging; Python ↔ Node round trip.
- P2: pub/sub/RPC/streaming/files/capabilities/CLI with cross-language examples.
- P3: resilience/security/offline/package/performance hardening, core release candidate.
- P4: local AI, agents, MCP; independent modules with local-only test doubles and real optional provider demos.
- P5: distributed tasks and sync; precise failure and consistency contracts.
- P6: bridge/browser, relay/mobile/platform adapters; no false compatibility.
- P7: complete docs, package builds, license/SBOM checks, release readiness for each module.
- P8: authorized registry publishing and independent installation verification. Core may ship earlier when its gates pass; complete roadmap persists until all modules validated.

## 8. Acceptance and measurable success
- One fresh Python peer and Node peer pair, discover, exchange messages, RPC, events, stream and resume transfer with WAN disabled. All four language pairings tested.
- Discovery blocked → manual fallback; revoked/untrusted/unauthorized peer fails before side effects; malformed and oversized frames rejected; interrupted/restarted peer recovers without unbounded queues or duplicate unsafe execution.
- Every supported platform/runtime explicitly recorded with execution evidence. Clean install wheel, sdist and npm tarball, offline installation bundle and examples.
- Proposed performance budgets on reference hardware: core installed dependencies <= 20 MiB per SDK excluding runtime; idle incremental RSS <= 50 MiB; idle CPU <1% one core; startup <= 1 s excluding pairing, discovery p95 <= 5 s on uncongested LAN, warm 1 KiB RTT p95 <= 20 ms on wired LAN, transfers >= 50% baseline TCP throughput. Report actual measured results, tune or explicitly justify deviations; not product claims.
- Zero mandatory WAN traffic; no secrets in logs; no external API/account/runtime fees. Threat model and adversarial tests included. No claim of independent audit.
- All feature IDs map to acceptance tests and documented status. Optional modules cannot be called stable until their respective gates pass.

## 9. Constraints and risks
No networking path = no communication; multicast blocked or client isolation may require network change/manual endpoint. Browser permissions/mixed content and mobile background limits vary. Zero-config never bypasses authorization. Offline does not mean zero hardware cost or offline cloud models. Independent tasks are not distributed model parallelism. Distributed effects cannot be guaranteed exactly once. Sensitive domains require application-specific controls and applicable compliance review. Relay is not anonymous networking. Name availability, registry identity and current third-party APIs are unverified.

## 10. Deliverables
Source monorepo, two SDKs, CLI, common protocol schemas/golden fixtures, core/optional modules, security and threat model, tests/benchmarks, examples, docs, OSS governance, reproducible artifacts and release instructions, persistent context and report of actual implementation/verification. This standalone PRD is identical to the one in the ZIP; companion specs define lower-level contracts and test gates. No implementation or registry publishing is represented by this design pack.
