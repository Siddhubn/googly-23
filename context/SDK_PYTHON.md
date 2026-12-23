# Python SDK contract
Package intended googly-23, Python 3.11+ proposed; async-first, typed, pyproject, src layout, py.typed, wheel/sdist, asyncio. Public methods below target API; implement matching TS semantics. No optional dependency imported on base import.

```python
async with Mesh(name="workstation", lan=False) as mesh:  # auto starts
    peers = await mesh.discover(timeout=3, trusted_only=True)
    invite = await mesh.export_invitation()
    await mesh.pair(invite_from_other, verified_fingerprint=full_sha256)
    await mesh.grant(peer_id, ["message.receive", "capability.list"])
    await mesh.connect(peer_id, endpoint=None)
    ack = await mesh.send(peer_id, {"hello": "world"}, ack=True, timeout=10)
    result = await mesh.request(peer_id, {"question": "ping"}, timeout=10)
    await mesh.publish("orders.created", {"id": 101})
    async for message in mesh.messages(): ...
```
pair is local import, requires external verification; grant is local permission. Mesh(config:MeshConfig|None=None, **overrides); start() async idempotent, close() async idempotent. discover returns list[Peer] (id,name,endpoints,trusted,expires_at; unverified hints distinguished); filters capability only verified cached authenticated metadata unless explicitly requesting hints. connect requires known trust; disconnect cancels pending; peers() snapshot. revoke(peer), block(peer), untrust(peer) local. send(peer:PeerId,payload:JSON|bytes,ack=True,timeout=10)->Ack|None; request(...)->JSON|bytes; on_request(handler) registered once. broadcast(payload,peers=None)->dict[PeerId,Outcome]; group is application-maintained peer list. messages()/events() async iterators; unsubscribe on iterator close; explicit subscribe(peer,topic) async context manager yielding event iterator, publish distributes only authorized subscriptions. register_rpc(method,handler,input_schema,output_schema,streaming=False,idempotent=False); invoke(peer,method,params,timeout=10,idempotency_key=None)->JSON; invoke_stream returns async context manager/iterator with cancellation and credit. advertise(Capability) local registry; capabilities(peer,filter=None)->list; send_file(peer,path,inbox)->Transfer handle with progress(), wait(), cancel(); receive via configured inbox accept callback. API errors MeshError(code,retryable,request_id), no raw remote stack. Config duration seconds, on wire milliseconds. Optional extras ai,mcp,tasks,sync,relay only when working; browser companion separate optional dependency. Optional namespaces mesh.ai, mesh.agents, mesh.tasks, mesh.sync, mesh.mcp; load only when enabled.
Type contracts: JSON recursive valid finite safe number/string/bool/null/list/dict; bytes canonical base64 on wire; PeerId str 64 hex; Ack status accepted/duplicate; Capability matches protocol; Outcome success/result/error; Transfer progress bytes verified/total/stage; MeshConfig typed validated, CLI_CONFIG authority. Handlers receive RequestContext(peer_id,request_id,deadline,cancel_event) and payload; no global ambient credentials. Async generator output validated and bounded. Thread use only for blocking OS/file/provider I/O with bounded executor; cancellation cooperative. Do not call asyncio.run inside library. Public API docstrings, clear exceptions, lifecycle examples, tests actual built artifacts.
