# JSON streaming RPC (current source)

Both SDKs can register a JSON async iterator and call it over authenticated
TLS. The receiving peer must grant `rpc.invoke:<method>`. Each pull by the
caller replenishes stream credit; a handler advances only after credit arrives.
Closing a stream sends cooperative `CANCEL`. The handler must separately stop
any external work it owns.

Python:

```python
async def numbers(peer, params):
    for number in range(params["count"]):
        yield {"number": number}

mesh.register_rpc_stream("demo.numbers", numbers)
async with await mesh.invoke_stream(peer_id, "demo.numbers", {"count": 3},
                                   endpoint=(host, port)) as stream:
    async for item in stream:
        print(item)
```

TypeScript:

```ts
mesh.registerRpcStream("demo.numbers", async function* (_peer, params) {
  const input = params as { count: number };
  for (let number = 0; number < input.count; number++) yield { number };
});

const stream = await mesh.invokeStream(peerId, "demo.numbers", { count: 3 }, { host, port });
try {
  for await (const item of stream) console.log(item);
} finally {
  await stream.close();
}
```

The current stream uses a separate connection, supports JSON values only, and
limits each encoded DATA frame to 64 KiB. Grant, deadline, handler admission
and frame credit checks apply. The published package alphas predate this API.
