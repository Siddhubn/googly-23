# Task worker recovery and lease evidence — 2026-12-24

Source branch: `feature/task-durable-leases`.

- `PYTHONPATH=packages/python/src python3 -m unittest tests.interop.test_task_journal -v`: 3 passed. Covered completed-result recovery, idempotency conflict, accepted-work uncertainty after restart, lease loss, and status renewal.
- `npm test` in `packages/typescript`: 4 test files passed, including the equivalent task journal and lease cases. TypeScript compilation passed.
- `python3 scripts/test_all.py` with local socket access: 27 Python tests passed, 2 environment-dependent skips. This includes live Python/Node task delegation in both directions and package smoke checks.
- Journal file mode was checked as 0600 in both language tests. Atomic replacement, file sync, directory sync and a 2 MiB cap are implemented; crash consistency under forced power loss was not measured.

The tests use loopback and local temporary profiles. They do not validate a physical two-device LAN, Windows/macOS journal behavior, owner crash recovery or exactly-once side effects. The public alpha packages predate this source change.
