# Selective context load map
Always load root AGENTS.md, PRD.md, this file and STATUS.md; then the task row. Do not read all specs by default. SECURITY.md applies to every externally reachable handler. Protocol changes require both SDKs and fixtures.

| Task | Required additional context |
|---|---|
| Foundation/design | ARCHITECTURE, ROADMAP, DECISIONS, ACCEPTANCE |
| Discovery/identity/transport | ARCHITECTURE, protocol/SPEC, SECURITY, THREAT_MODEL, CLI_CONFIG |
| Python SDK | SDK_PYTHON, protocol/SPEC, CLI_CONFIG, SECURITY |
| Node SDK | SDK_TYPESCRIPT, protocol/SPEC, CLI_CONFIG, SECURITY |
| Messaging/RPC/events | protocol/SPEC, both SDKs, SECURITY, TESTING |
| Files | FILES, protocol/SPEC, SECURITY, TESTING |
| AI and agents | AI_AGENTS, TASKS, protocol/SPEC, SECURITY |
| MCP | MCP, AI_AGENTS, SECURITY, protocol/SPEC |
| Tasks | TASKS, AI_AGENTS, SECURITY, TESTING |
| Sync | SYNC, protocol/SPEC, SECURITY, TESTING |
| Browser/relay/mobile/adapters | EXTENSIONS, SECURITY, THREAT_MODEL, protocol/SPEC |
| CLI/autoconfig | CLI_CONFIG, both SDKs, SECURITY |
| Testing/performance | TESTING, PERFORMANCE, ACCEPTANCE, relevant feature spec |
| Release | PUBLISHING, ACCEPTANCE, STATUS, LIMITATIONS, templates/RELEASE |
| Resume work | STATUS, ROADMAP, relevant ADRs, next feature spec |

Unqualified document names are in context/ and end in .md; protocol/SPEC is protocol/SPEC.md. Actual feature code and tests are to be created in packages/, tests/, examples/ and docs/. The pack has no runtime implementation.
