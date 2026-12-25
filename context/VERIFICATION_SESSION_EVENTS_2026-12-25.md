# Persistent session events — 2026-12-25

Source branch: `feature/session-events`.

- A live Python-to-Node persistent session subscribed, received an event, executed an RPC on the same channel, and unsubscribed. The receiver had one inbound session and no lingering subscription afterward.
- A live Node-to-Python persistent session subscribed, received an event and unsubscribed; the Python publisher's subscription map was empty afterward.
- Removing the publisher's topic grant then denied a new subscription while leaving the authenticated session available.
- `python3 scripts/test_all.py` with local socket access: 32 Python tests passed, 2 environment skips. TypeScript compilation and test files passed in the runner.

Events remain best effort with no retention or automatic replay. Streaming RPC and files remain on dedicated authenticated connections.
