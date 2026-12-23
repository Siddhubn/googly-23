# Acceptance and traceability matrix
All status initially NOT RUN / NOT IMPLEMENTED. Implement exact tests using IDs below. Core stable requires all C rows verified on advertised platforms; optional stability separately; platform coverage honest.
| ID | Test gate / evidence |
|---|---|
| MD-01 | T01 bilateral pair, valid TLS both ways, wrong/expired cert denied, grant absent denied, revoke mid-session closes, reset/rotation; threat tests |
| MD-02 | T02 real LAN mDNS and expiration, spoof hint safe, manual fallback, IPv4/IPv6 verified separately, interface change |
| MD-03 | T03 4 language pairings JSON/binary ACK/request, timeout/duplicate/reconnect, group per-peer outcome |
| MD-04 | T04 authorized subscriber receives event, unrelated/denied peer not, wildcard only if supported, slow queue bounded, resubscribe |
| MD-05 | T05 registered RPC schema, denied method no effect, deadline/cancel, stream credit, bad seq closes stream, safe retry only |
| MD-06 | T06 bidirectional 100 MiB or documented supported cap, directory, SHA verification, interrupt/resume restart as configured, path symlink quota rejection |
| MD-07 | T07 list authenticated capabilities, version/filter/availability, untrusted hints never trusted, revoke |
| MD-08 | T08 typed imports, identical core APIs, CLI/config precedence/doctor, no mandatory config, clean shutdown |
| MD-09 | T09 WAN isolated test + socket evidence, threat model tests, benchmark targets measured, no telemetry, resource caps |
| MD-10 | T10 local mock/real separately, model discovery/routing, stream/cancel/embedding, STT/TTS/multimodal only if supported; explicit model provisioning |
| MD-11 | T11 agent card/registered task, approval and context privacy, no model permission override, D05, task gates |
| MD-12 | T12 actual local MCP adapter tool/resource/prompt where supported, denied/approval, current upstream version verified |
| MD-13 | T13 worker lease/crash/reassign safe only, generation fence, duplicate/idempotency, bounded queue, D06 |
| MD-14 | T14 two peer offline concurrent edits, conflict resolution, gap/replay, restart and unauthorized document, D11 |
| MD-15 | T15 browser origin/host/token tests and real browser, mobile/transport separately verified, no hidden external signaling |
| MD-16 | T16 explicit relay grants, nested E2E proof, route limits, quota, revocation, store-forward only after separate audit/design |
| MD-17 | T17 clean wheel/sdist/npm tarball installs, offline bundle, license/SBOM, no secrets; actual published install only after approval |
| MD-18 | T18 12 demos listed TESTING with evidence, framework examples and accurate docs, no optional import bloat |

## Release checklist
- [ ] Actual artifacts and clean installs, Python/Node protocol match
- [ ] All core tests passed on each advertised target (mark others unverified)
- [ ] Threat model mitigations exercised, no unresolved critical/high defects
- [ ] Offline, dependency and privacy requirements passed
- [ ] Performance measured against targets, deviations documented
- [ ] Public API examples run and docs accurate
- [ ] Optional module status and protocol support honest
- [ ] Reproducible build instructions, licenses, SBOM
- [ ] Name availability and registry policy verified; approval before public actions
