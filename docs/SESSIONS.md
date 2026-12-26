# Persistent sessions (current source)

Use `connect` when an application will make repeated calls to one trusted
peer. Both SDKs reuse a single authenticated TLS connection for acknowledged
messages, request/reply, capability listing, JSON RPC, JSON streaming RPC and exact-topic events. Concurrent RPC
requests have correlated replies and a bounded in-flight limit. Concurrent
calls to `connect` for the same peer share the same
opening attempt. Each side sends a PING every 15 seconds and closes a channel
after 45 seconds without a valid inbound frame.

Python:

```python
session = await mesh.connect(peer_id, endpoint=(host, port))
await session.send({"hello": "world"})
await mesh.send(peer_id, {"again": True})
await mesh.invoke(peer_id, "demo.echo", {"text": "hello"})
subscription = await mesh.subscribe(peer_id, "orders.created")
await subscription.close()
await mesh.disconnect(peer_id)
session = await mesh.reconnect(peer_id, endpoint=(host, port))
```

TypeScript:

```ts
const session = await mesh.connect(peerId, { host, port });
await session.send({ hello: "world" });
await mesh.send(peerId, { again: true });
await mesh.invoke(peerId, "demo.echo", { text: "hello" });
const subscription = await mesh.subscribe(peerId, "orders.created");
await subscription.close();
await mesh.disconnect(peerId);
const reopened = await mesh.reconnect(peerId, { host, port });
```

Reconnect is explicit. It makes at most five connection attempts within the
supplied timeout, with bounded backoff for transient transport failure.
Authentication and protocol errors stop immediately. The SDK does not replay an operation whose reply was
lost; the caller must decide whether retry is safe. PING/PONG continues during
long RPC calls. Session disconnect fails pending requests and ends subscriptions.
Event queues hold at most 32 items; an overloaded or malformed stream closes
the session. Up to four JSON streams share a session, with one pending DATA
frame per stream and pull-driven credit. Files use dedicated authenticated
connections, so receiver approval and bulk file I/O do not occupy the
session reader. They use the same pairing, pinning and file grants. A
cross-language test held an offer pending while session RPC, messaging and
PING continued. Published
package alphas predate this API.
