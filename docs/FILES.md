# File manifests and resumable transfer (current source)

The Python and TypeScript packages expose local manifest helpers for the
`files:1` extension. They inspect a directory tree, reject symbolic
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
limit is 4096 entries and 16 MiB of canonical JSON. Manifests above 512 KiB
use ordered pages when both peers advertise `file_pages:1`; a peer without
that extension rejects a larger transfer. Empty files have no chunk
hashes and still have a whole-file SHA-256 digest.

The current source SDKs can transfer a directory to a receiver-configured
inbox. The receiver explicitly configures an acceptance callback and grants
the sender both `file.offer` and `file.receive:<inbox>`. A sender cannot choose
an absolute destination. The receiver stores a verified transfer under
`<inbox root>/<transfer UUID>/`. Chunks are hashed before durable staging;
reusing the same UUID, owner and manifest after interruption requests only
missing verified chunks. The final tree is verified and renamed into place.
Transfers use a dedicated mutual-TLS connection even when peers have an
established message session. File approval can pause without blocking session
RPC, acknowledged messages or PING.

Python receiver and sender:

```python
receiver.configure_inbox("shared", "./private-inbox",
                         lambda peer, manifest: peer == approved_peer_id)
result = await sender.send_file(receiver_id, "./share", "shared",
                                endpoint=(host, port))
```

TypeScript receiver and sender:

```ts
await receiver.configureInbox("shared", "./private-inbox",
  (peer, _manifest) => peer === approvedPeerId);
const result = await sender.sendFile(receiverId, "./share", "shared",
  { host, port });
```

To monitor or cancel, start a transfer handle:

```python
transfer = sender.start_file_transfer(receiver_id, "./share", "shared",
                                      endpoint=(host, port))
print(transfer.progress())  # verified_bytes and total_bytes
result = await transfer.wait()
# await transfer.cancel()  # sends cooperative CANCEL before the next chunk
```

```ts
const transfer = sender.startFileTransfer(receiverId, "./share", "shared", { host, port });
console.log(transfer.progress()); // verifiedBytes and totalBytes
const result = await transfer.wait();
// await transfer.cancel();
```

To resume, pass the same `transfer_id` (Python) or `id` (TypeScript) to
`send_file` / `sendFile` or the start method. Retain that ID locally after a
failed call. Receiver staging survives a process restart. A new ID starts a
new transfer. Inbox configuration removes UUID staging directories older than
24 hours when no transfer is active.

This first transfer slice is limited to Linux validation. Node rejects file
inbox configuration on other operating systems until path safety is proven.
Transfer storage across all configured inboxes is capped at 1 GiB, counting
committed files and staged reservations. At most two incomplete transfers per
owner are accepted in one inbox. Cancellation is cooperative between chunks; a full directory may
finish before a late cancel request. Stale cleanup runs when an inbox is
configured, not on a background timer. Quota scanning is bounded and rejects
malformed staging metadata. Do not use a shared inbox directory
with other processes running as the same OS user. Published package alphas
predate this API.

See [the engineering status](../context/STATUS.md) and [known limitations](../context/LIMITATIONS.md).
