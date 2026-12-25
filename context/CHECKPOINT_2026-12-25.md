# Development checkpoint — 2026-12-25

The last merged main commit before this checkpoint is `63f5b6b` (PR #29).
The working branch is `feature/task-owner-journal`. It adds optional durable
owner snapshots to the task journal and migration from journal version 1 to 2.
The branch is intentionally left unmerged at the user's request to stop at a
checkpoint. The unrelated untracked `docs/.Rhistory` belongs to the user and
must remain untouched.

Resume update: the branch was subsequently hardened with status transition
validation, a Python lease-expiry correction and two-way Python/Node journal
exchange tests. See [owner journal verification](VERIFICATION_TASK_OWNER_2026-12-25.md).

## Completed and merged in this work period

- PR #24: durable worker journal and renewable task leases.
- PR #25: negotiated paginated file manifests.
- PR #26: concurrent RPC, request/reply and capabilities on persistent sessions.
- PR #27: optional local embedding transport.
- PR #28: event subscriptions on persistent sessions.
- PR #29: aggregate file quota across configured inboxes.

## Resume from here

1. Read `AGENTS.md`, `PRD.md`, `context/INDEX.md`, `context/STATUS.md`, this checkpoint, and the specific next feature spec.
2. Inspect and validate `feature/task-owner-journal`; finish owner-side recovery semantics and cross-language journal migration tests before a PR or merge.
3. Continue full session integration for streaming RPC and file transfer. Complete task callback reconciliation, attempt generations and approval policy. Then work through the remaining optional modules and release gates in `context/STATUS.md`.
4. Run `python3 scripts/test_all.py` with loopback socket permission and `npm test` after significant changes. Preserve the current Linux-only and physical-LAN limitations.

Do not publish PyPI or npm packages until explicit release authorization. Do not claim the PRD or context pack is complete.

## Continuation baseline (later on 2026-12-25)

The checkpoint branch was completed and merged as PR #30. Additional task
lifecycle slices were merged as PR #31 (authenticated terminal callbacks),
PR #32 (owner-approved progress heartbeats and renewable leases) and PR #33
(cancel/completion race correction). Current `main` is `c8230d2` at this
checkpoint. The unrelated untracked `docs/.Rhistory` remains untouched.

The latest full command was `python3 scripts/test_all.py` with loopback socket
access. It passed Node 14/14 and Python 39 tests, with 2 environment skips;
see [cancel race evidence](VERIFICATION_TASK_CANCEL_RACE_2026-12-25.md) and
the preceding owner/callback/heartbeat verification files. The current source
is newer than the published development alphas.

Next core slice: design and implement streaming RPC over persistent sessions
in both SDKs. The existing single-request stream uses a dedicated TLS socket;
the session reader currently routes one reply per request and rejects stream
frames. Add per-stream correlation, bounded credit queues, cancellation and
grant rechecks without blocking messages, RPC or events on the same session.
Test all four language pairings, concurrent streams and cancellation under
mutual TLS. Then integrate file transfer with sessions, or record an ADR if
the current file frame contract needs a separate connection. Continue with
physical LAN/platform validation and the remaining P3–P7 gates.

Task work still open: attempt generation fencing above zero, safe
retry/reassignment, durable callback replay/reconciliation, approval tokens,
checkpoint artifacts and the wider optional modules. Do not infer complete
task or agent conformance from the current callback/lease tests.

## Later continuation — session streams, reconciliation and artifacts

PR #35 merged persistent-session JSON RPC streaming across all four language
pairings. PR #36 merged explicit nonrenewing worker snapshots and owner
reconciliation. The host's private Wi-Fi interface passed same-host Python/Node
TLS and DNS-SD validation; no second device was available. See the linked
evidence in `STATUS.md`.

The next local change fixes Python mesh shutdown with a live inbound session
and adds a regression test. The final local wheel, sdist and npm tarball were
built from current source, installed offline with cached dependencies, and
the installed wheel/tarball passed bidirectional session stream exchanges.
See [artifact evidence](VERIFICATION_CURRENT_ARTIFACTS_2026-12-25.md).

Continue from `main` after this change merges. Physical two-device LAN,
macOS/Windows/ARM64 validation, session file multiplexing and task generation,
approval and callback replay remain open. The untracked `docs/.Rhistory` is
user-owned and was not modified.
