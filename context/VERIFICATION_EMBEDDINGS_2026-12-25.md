# Optional local embeddings — 2026-12-25

Source branch: `feature/local-ai-embeddings`.

- A deterministic locally registered embedding callback completed Python-to-Node and Node-to-Python authenticated RPC calls.
- Model discovery returned the embedding modality only with provider grant. Removing `ai.embed:<provider>` denied the call; oversized input was rejected locally.
- `python3 scripts/test_all.py` with local socket access: 31 Python tests passed, 2 environment skips. TypeScript compilation and test files passed in the runner.

No model runtime, weight download, hosted service, vector database, physical LAN or alternate-platform test is included.
