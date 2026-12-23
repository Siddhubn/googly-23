# Implementation sequence
Milestone completion means actual working code + tests + evidence + docs + updated STATUS. Dependencies ordered below. Parallel work only on isolated contracts after freeze.
| Phase | Work | Exit gate |
|---|---|---|
| P0 foundation | inspect repo, scaffolding, LICENSE/governance, dependency/license choices, TLS interop spike, strict JSON parser spike, freeze v1 schemas/API/config, local test runner | ADR for TLS cert trust and runtime compatibility; both decode fixtures; no unresolved security design |
| P1 v0.1 | identity/trust/import/revoke, discovery/manual, mTLS, HELLO, connection lifecycle, MESSAGE/REQUEST, CLI init/invite/pair/doctor/serve | 4 pairings incl wrong pin, WAN blocked loopback and real LAN when available, clean shutdown |
| P2 v0.2 | RPC, topics/events, capability list, streaming, file resume/directory, config, CLI | D01–03,D08,D10; cross-language feature matrix; limits enforced |
| P3 core hardening | hostile input, rate/queue/credits, failure recovery, offline artifacts, docs, benchmarks | MD-01–09 and 17 core gates; candidate release may ship after P7/P8 approval |
| P4 v0.3 | AI/local provider, agent contracts (agent tasks depend on initial task ownership/offer implementation), MCP | local mock interop, D04/D05/D07/D12; real providers separately verified |
| P5 v0.4 | full durable task coordinator, lease, approvals, sync | D06/D11, crash/fencing and conflict tests; agent module stable only after task gates |
| P6 v0.5 | browser companion, integrations, relay/mobile optional profiles | D09 origin tests, relay proof/E2E review, real platform matrix; unsupported features clearly planned |
| P7 release candidate | artifact validation, OSS/license/SBOM, docs, benchmarks, all gates by feature | release template signed off locally, no publication |
| P8 release | explicitly authorized registry publication, verify installs, release notes | actual registry receipt, no claims until verified |

All P4–P6 features part of ultimate roadmap; advanced experimental features can remain pending while secure core ships. No fake placeholders or premature v1.0 declarations. Re-evaluate version labels per semver. Implement vertical slices end-to-end before broad feature additions. Record tasks as NOT STARTED / IN PROGRESS / BLOCKED / IMPLEMENTED (untested) / VERIFIED / RELEASED (authorized), per platform and module.
