# File manifest API

The Python and TypeScript packages expose local manifest helpers for the
planned `files:1` extension. They inspect a directory tree, reject symbolic
links and special files, and produce deterministic SHA-256 digests for each
file and each 65,536-byte chunk.

Python

```python
from googly_23 import build_manifest, manifest_digest

manifest = build_manifest("./share")
print(manifest_digest(manifest))
```

TypeScript

```ts
import { buildManifest, manifestDigest } from "googly-23";

const manifest = await buildManifest("./share");
console.log(manifestDigest(manifest));
```

Paths are relative POSIX paths in NFC form. Absolute paths, traversal,
backslashes, control characters, reserved Windows device names, trailing dots
or spaces, and case-insensitive collisions are rejected. The bounded manifest
limit is 4096 entries and 512 KiB of canonical JSON. Empty files have no chunk
hashes and still have a whole-file SHA-256 digest.

These helpers do not send files or create a receiving destination. Remote
acceptance, per-peer file grants, resumable staging, quotas, cancellation,
progress, durable writes and atomic commit are pending. Do not treat a
successful manifest build as a completed or secure transfer.

See [the engineering status](../context/STATUS.md) and [known limitations](../context/LIMITATIONS.md).
