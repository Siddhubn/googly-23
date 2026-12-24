# Negotiated file manifest pages — 2026-12-24

Source branch: `feature/file-manifest-pages`.

- A directory of 4096 long-named entries produced a canonical manifest larger than 512 KiB. A live Python-to-Node transfer and Node-to-Python transfer both completed through ordered pages; each receiver committed all 4096 directories.
- A live malformed paged offer with a wrong full digest returned `INTEGRITY_FAILED` before inbox approval or staging.
- `python3 scripts/test_all.py` with local socket access: 29 Python tests passed, 2 environment skips. TypeScript compilation and test files passed in the runner.
- Frame schema and shared vectors include `FILE_PAGE`.

The page assembly bound is 16 MiB and each page carries at most 32768 raw bytes. The present receiver quota is 1 GiB; physical LAN, alternate operating systems, aggregate quota and forced disk failure remain unverified.
