# TypeScript / Node SDK contract
Intended npm googly-23, Node 22+ proposed; TypeScript-first, ESM, declarations, conditional exports; investigate CJS only if tested. Browser subpath separate, never bundle net/tls/fs in browser. Match Python functionality, not merely equivalent syntax.

```ts
import { Mesh } from "googly-23";
const mesh = await Mesh.create({ name: "workstation", lan: false });
try {
  const peers = await mesh.discover({ timeoutMs: 3000, trustedOnly: true });
  const invite = await mesh.exportInvitation();
  await mesh.pair(otherInvite, { verifiedFingerprint: fullSha256 });
  await mesh.grant(peerId, ["message.receive", "capability.list"]);
  await mesh.connect(peerId);
  const ack = await mesh.send(peerId, { hello: "world" }, { ack: true, timeoutMs: 10000 });
  const result = await mesh.request(peerId, { question: "ping" });
  await mesh.publish("orders.created", { id: 101 });
} finally { await mesh.close(); }
```
Mesh.create(config?):Promise<Mesh>; close/start/disconnect idempotent; discover(options)->Promise<Peer[]>; peers() snapshot; pair/revoke/block/untrust/grant/connect local or authenticated as Python; send(peerId,payload:Json|Uint8Array,options)->Promise<Ack|undefined>; request->Promise<Json|Uint8Array>; onRequest(handler); broadcast(payload, peers?)->Promise<Record<PeerId,Outcome>>; messages() AsyncIterable<Message>; subscribe(peerId,topic) returns Promise<Subscription> with AsyncIterator and close(); publish(topic,data); registerRpc(method,handler,options); invoke(peerId,method,params,options)->Promise<Json>; invokeStream->Promise<StreamHandle> with AsyncIterator and cancel/close; advertise(capability), capabilities(peerId,filter?), sendFile(peerId,path,inbox)->Promise<Transfer>; Transfer.progress(), wait(), cancel(). All cancellable operations take AbortSignal; timeoutMs integer; close on abort, no unsafe retries. Wire snake_case; typed JS camelCase conversion only at boundary. JSON type recursive, finite safe numbers/no undefined, bigint, functions, cyclic objects, prototype pollution keys handled safely; use Object.create(null) or equivalent safe maps. Binary Uint8Array. MeshError extends Error code,retryable,requestId. RequestContext peerId,requestId,deadline,signal; handlers can return promises/async iterables; enforce schemas and concurrency. Capability/Peer/Ack/Outcome/Transfer match Python semantics.

Packages: core public export and optional subpaths with zero import side effects, separate packages where dependency isolation requires it; no fake extras. CLI bin googly-23; detect install conflict with Python CLI on PATH and document npx or python -m googly_23. Validate ESM JS/TS consumers, TS declarations, npm tarball, clean install without dev deps. Node socket backpressure: await drain, bounded queues, abort listeners removed, no unhandled rejections.
