# Testing and verification
Test runner proposed pytest + asyncio and Node native test runner or Vitest; property tests Hypothesis/fast-check optional development dependencies. Local commands to create: scripts/test_all.sh and portable Python orchestrator, test_interop, test_offline, test_security, test_artifacts. No hosted CI required; optional CI mirrors local workflow. Never treat simulated tests as real LAN verification.
## Matrix
| Suite | Minimum cases |
|---|---|
| Unit | config precedence, identity digest, grant matching, strict parser, frame split/coalesce, correlation, cancellation, retries, quotas, topic/schema validation, file manifest, scheduler, merge |
| Golden vectors | exact valid bytes decode, encode semantic roundtrip, invalid length/UTF8/duplicate keys; add type-specific examples and certificate fixtures (test-only keys) |
| Interop | Python→Python, Node→Node, Python→Node, Node→Python; mutual pairing/auth, HELLO, message JSON/binary, ACK, req/resp, CAP, RPC, stream credit/cancel, events, files resume |
| Security | every THREAT_MODEL row, wrong pin/expired cert, unknown peer and least privilege, revoke mid-stream, resource caps, malicious provider metadata, log redaction |
| Faults | split/coalesced reads, abrupt EOF, delayed response, slow consumer, Wi-Fi/interface change, peer restart, router interruption if real network available, disk full, duplicate retries, task lease failure, sync gaps |
| Offline | install cached artifacts, isolate WAN but preserve loopback/LAN, run both SDKs and CLI, instrument outbound sockets/DNS, assert only approved local endpoints, no telemetry or external hosts |
| Platforms | Linux x86-64 first, Windows/macOS, Linux ARM64, multiple proposed Python/Node versions; actual real LAN, hotspot, dual stack, multicast unavailable/manual, containers; record unavailable separately |
| Packaging | fresh venv install wheel/sdist, npm packed tarball install in empty project, import JS/TS, CLI help/basic demo, size/deps/licenses, offline bundle |
| Optional | mock local AI and real configured provider separately; MCP local tool; tasks lease retry/recovery; sync conflict; browser origin; relay E2E tests |
| Fuzz | length/frame/schema, nested JSON, Unicode, path names, random streams, state machine, rate limits; deterministic seed replay, CPU/mem bounds |

## Mandatory demonstrations (each setup, exact commands, expected output, actual log/status, troubleshooting/security)
D01 Python↔Node messaging; D02 offline file share; D03 resume interrupted file; D04 local AI phone/client; D05 independent coding/testing/review agents using registered deterministic handlers; D06 distributed document processing; D07 local MCP tool; D08 order event kitchen display; D09 browser bridge; D10 LAN game event/session; D11 offline concurrent notes sync; D12 inference routing multiple providers and cancellation. No demo implies a full domain app. Mock model tests explicitly labeled; real-model and mobile/browser tests separate.
## Evidence
Each run record UTC timestamp, commit, package versions, exact commands, host OS/runtime/architecture/network, fixtures, counts pass/fail/skip, output path and defect/next step. A test not run = NOT RUN; blocked != passed. Redact secrets. Preserve logs locally in artifacts/test-results ignored by Git or sanitized evidence folder. CI status alone not enough. Ensure clean shutdown: no leaked sockets/tasks/files; repeated 100 connect/close cycles with stable resource trend.
