# Sending to several peers

Both source SDKs can send one message to several explicitly paired peers. The
caller supplies the peer IDs and, for manual connections, each peer's endpoint.
Each outcome reports success and an acknowledgement or an error code. At most
32 distinct peers are accepted per call, with at most eight sends running at
once. A failed peer does not cancel sends to other peers. No cloud service or
new wire operation is involved.

## Python

```python
outcomes = await mesh.broadcast(
    {"notice": "Meeting starts soon"},
    peers=[alice_id, bob_id],
    endpoints={alice_id: ("127.0.0.1", alice_port),
               bob_id: ("127.0.0.1", bob_port)},
)
# {peer_id: {"success": True, "result": {"status": "accepted"}}, ...}
```

## Node

```js
const outcomes = await mesh.broadcast(
  { notice: "Meeting starts soon" },
  [aliceId, bobId],
  { endpoints: {
      [aliceId]: { host: "127.0.0.1", port: alicePort },
      [bobId]: { host: "127.0.0.1", port: bobPort },
  } },
);
// { [peerId]: { success: true, result: { status: "accepted" } }, ... }
```

Both sides must already be paired with verified full certificate fingerprints.
Each receiver must grant `message.receive` to the sender. The acknowledgement
means the receiver accepted the message into its bounded inbox. It does not
mean an application processed or saved it. The operation makes no automatic
retry and provides no all-or-nothing group delivery. Current tests cover
Python and Node peers on Linux loopback. Real-LAN behavior remains unverified.

## Consume incoming messages

Both SDKs also expose an async iterator over the existing bounded inbox.
Messages carry the authenticated sender peer ID. The iterator ends after the
peer closes and buffered messages are drained. Multiple consumers divide the
inbox; they do not each receive a copy.

```python
async for peer_id, value in mesh.messages():
    print(peer_id, value)
```

```ts
for await (const {peer, value} of mesh.messages()) {
  console.log(peer, value);
}
```

Keep the peer started while consuming. A receiver queues at most 128 messages;
the acknowledgement reflects successful admission to that queue.

## Remote errors

Both SDKs expose a stable error `code`, a `retryable` flag and the correlated
request ID (`request_id` in Python, `requestId` in Node) when a paired peer
returns a protocol ERROR frame. Retry only if the specific operation is safe
to repeat; a retryable transport error does not make a side effect idempotent.
Malformed remote error bodies are rejected as `INVALID_FRAME`. Remote error
messages are not exposed as application exceptions.
