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
