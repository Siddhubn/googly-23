# CLI and config (default authority)
Core command googly-23; Python equivalent python -m googly_23, npm use npx --no-install googly-23 after local install. No automatic registry fetching. JSON output option --json (stable fields), human output default, --profile, --config, --timeout, --help, --version. Exit 0 success, 2 usage/config, 3 auth/permission, 4 unavailable/timeout, 5 conflict/integrity, 1 other; no secrets in errors. Native core only commands backed by actual modules; hide unavailable optional commands or explicit unsupported status.

## Commands
- init [--name] [--lan]: create profile, print identity/fingerprint; no overwrite; state remains local. Doctor reports interface/bind, port, discovery availability, trust count, package/protocol version, optional providers, permission issues, firewall/isolation symptoms (not definitive diagnosis). status, peers, discover [--capability] [--trusted-only].
- invite [--out file] [--endpoint host:port]: export public certificate invitation; pair --from file --fingerprint fullhex (interactive confirm; noninteractive explicit flag); trust/grant peer action[:scope], untrust/revoke peer, block peer; config show (redacted), config validate, identity reset (explicit destructive confirmation).
- serve [--lan --bind address --port n] enables listener, advertises only selected interfaces; receive/chat/send peer text or send peer --file path --inbox label; event publish/subscribe with topic; capabilities peer; invoke peer method --params JSON; no arbitrary function execution.
- ai discover/chat, agents list/delegate/status, tasks submit/status/cancel, sync status, relay status only when installed; help describes config and approval.
- CLI runs peer foreground unless documented local daemon separately. Discovery/serve require active process; CLI invocations create short-lived peer sessions; no mandatory daemon. For long-lived subscriptions, receive/serve process stays running. Multiple simultaneous processes sharing profile need lock or separate profiles; never silently corrupt trust.

## Configuration
Precedence: explicit CLI flags or constructor overrides > environment > profile config file > safe defaults. Python/TS use same config JSON; optional TOML support separately (no required TOML parser in Node). Env GOOGLY_23_PROFILE, GOOGLY_23_LAN, GOOGLY_23_BIND, GOOGLY_23_PORT, GOOGLY_23_LOG_LEVEL; strict typed parsing, unknown config keys reject. Default profile app-specific with explicit named CLI default; dirs XDG/LOCALAPPDATA/macOS Application Support; secrets separate from config. Validate paths/permissions, port 0 auto, no root. Constructor name override as SDKs. With LAN false bind only 127.0.0.1/::1; with LAN true require selected private interface or explicit address, do not auto bind public interface; diagnose multiple choices, never open firewall. LAN discovery enabled with LAN true; manual endpoint supported when disabled.

| Key | Default |
|---|---|
| name/profile | app name / isolated profile |
| lan/bind/port | false / 127.0.0.1 / 0 |
| discovery | true when LAN opted in; loopback manual otherwise |
| discovery_interval/ttl | 5s / 30s cap |
| max_discovered_peers | 256 |
| max_frame / control_frame | 1 MiB / 64 KiB |
| max_depth / binary_chunk | 32 / 64 KiB |
| max_connections / pending_handshakes | 32 / 8 |
| source_connections_per_second / source_connection_burst / max_tracked_sources | 64 / 128 / 256 |
| max_pending_requests_per_peer / concurrent_handlers | 32 / 8 |
| per_peer_queue_bytes / global_queue_bytes | 1 MiB / 16 MiB |
| max_streams_per_peer / stream_window | 4 / 256 KiB |
| handshake / request / max_request | 5s / 10s / 120s |
| heartbeat / dead_after | 15s / 45s |
| reconnect | exponential 250ms–10s, jitter, max 5 attempts per operation |
| dedup | 4096 IDs/peer, 300s, global cap 32768 |
| message_rate | 100 frames/s per peer, burst 200; tune data credits separately without removing caps |
| max_files_in_manifest / max_transfers_per_peer | 4096 / 2 |
| file_quota / stale_staging | 1 GiB aggregate reserved per profile / 24h |
| task_queue / worker_concurrency | 128 / 2 |
| task_lease / heartbeat / safe_retries | 30s / 10s / 2 |
| sync_doc_quota / writers | 16 MiB / 128 |
| log_level / telemetry | info metadata / off (no external telemetry core) |
| require_pairing / auto_accept_files | true immutable / false |

Values are initial defaults, measured during development; local config may tighten or explicitly raise non-hard limits; hard parser max 1 MiB in v1, never negotiate upward. Config validation and both language defaults must share fixtures. Bounded buffers account for actual encoded bytes, fair scheduling. File quota is receiver policy, not protocol maximum; raise deliberately if disk permits. No hidden external calls.

The machine-readable baseline is protocol/test-vectors/config-defaults.json; use its snake_case keys and milliseconds as canonical config-file units, convert SDK-specific option units at boundary. When LAN is explicitly enabled and discovery is omitted, derive discovery=true; when LAN=false, force network discovery off. Name/profile are dynamically selected rather than in the numeric fixture.
