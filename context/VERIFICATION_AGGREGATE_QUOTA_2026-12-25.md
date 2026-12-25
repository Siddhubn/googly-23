# Aggregate file quota evidence — 2026-12-25

Source branch: `feature/aggregate-file-quota`.

- A live Python receiver with a sparse committed file of 1 GiB minus 1 KiB in one inbox denied a 2 KiB transfer into another inbox with `RESOURCE_EXHAUSTED`.
- A live TypeScript receiver with a staged reservation of the same size in one inbox denied the same transfer into another inbox. Both denials occurred over authenticated Python/Node transport.
- `python3 scripts/test_all.py` with local socket access: 33 Python tests passed, 2 environment skips. TypeScript compilation and test files passed in the runner.

The test uses sparse files to exercise logical quota without consuming 1 GiB of physical disk. Disk-full handling, concurrent modification by the same OS user, physical LAN and non-Linux receivers remain unverified.
