# Registered agent tasks (current source)

An agent is a local card that names task types and binds each type to an
application-registered async handler. Delegation uses an authenticated task
offer, explicit start and a task handle for status, result and cancellation.
No remote code is downloaded or executed. The example handler only returns
validated input; replace it with a safe, locally configured function.

Python worker:

```python
from googly_23.tasks import Tasks
from googly_23.agents import Agents

tasks = Tasks(mesh)
agents = Agents(mesh, tasks)
schema = {"type": "object", "properties": {"text": {"type": "string", "maxLength": 1024}},
          "required": ["text"], "additionalProperties": False}

async def echo(payload, context):
    context.report_progress(0.5)
    return payload

agents.register_agent({"agent_id": "echo-agent", "name": "Echo Agent",
    "description": "Returns approved text", "version": "1",
    "task_types": [{"name": "demo.echo", "input_schema": schema,
                    "output_schema": schema, "streaming": False}],
    "available": True, "slots": 1}, {"demo.echo": echo})
```

TypeScript worker:

```ts
import { Tasks, type Schema } from "googly-23/tasks";
import { Agents } from "googly-23/agents";

const tasks = new Tasks(mesh);
const agents = new Agents(mesh, tasks);
const schema: Schema = { type: "object", properties: { text: { type: "string", maxLength: 1024 } },
  required: ["text"], additionalProperties: false };

agents.registerAgent({ agent_id: "echo-agent", name: "Echo Agent",
  description: "Returns approved text", version: "1",
  task_types: [{ name: "demo.echo", input_schema: schema, output_schema: schema,
                 streaming: false }], available: true, slots: 1 },
  { "demo.echo": async (payload, context) => {
      context.reportProgress(0.5);
      return payload;
    } });
```

The receiver must grant the calling peer the relevant `rpc.invoke:` methods
for `googly-23.agents.list` and `googly-23.tasks.offer/start/status/cancel`,
plus `agents.delegate:<type>`, `tasks.submit:<type>`,
`tasks.status:<type>` and `tasks.cancel:<type>`. Pairing and grants are local
decisions on each peer.

For optional worker callbacks, the owner must additionally grant
the worker `rpc.invoke:googly-23.tasks.complete`,
`rpc.invoke:googly-23.tasks.heartbeat` and
`tasks.callback:<type>`. The owner checks the authenticated worker identity,
task ID, attempt ID and generation before accepting a terminal result. A
duplicate callback for the same outcome is acknowledged; a conflicting or
stale outcome is rejected. Callback delivery is best effort and owner polling
remains the fallback. A running worker sends bounded progress heartbeats at
most ten times per second and renews its local lease only after the selected
owner accepts the heartbeat. `submit`/`delegate` accept a `lease_ms` (Python)
or `leaseMs` (TypeScript) option between 1 and 30000 milliseconds. The default
is 30000 milliseconds, capped by the task deadline. Leases shorter than 300
milliseconds may expire before a heartbeat; use a longer lease or poll status.

The caller obtains a handle from `agents.delegate(...)`, then awaits
`handle.wait()` or `handle.cancel()`. Results are data, never trusted
instructions. For a long running task, keep polling `status()` or `wait()`:
each authenticated status call renews its worker lease. The deadline may be
up to five minutes; the lease is at most 30 seconds. A handler should check
`context.lease_valid` (Python) or `context.leaseValid()` (TypeScript) before
an external side effect, and cooperate with cancellation.
`cancel()` acknowledges the request and then checks worker status when
available. A worker that already completed remains `COMPLETED`; the cancel
acknowledgement alone does not establish a terminal state.

For optional worker recovery, create `Tasks(mesh, journal_path=path)` in
Python or `new Tasks(mesh, path)` in TypeScript. The journal is a private,
atomically replaced JSON file; choose a path inside the peer's private
profile and run one worker process per journal. Accepted or running tasks
found after a restart become `FAILED` with `RECOVERY_UNCERTAIN`; completed
results and idempotency conflicts survive. No handler is replayed after an
uncertain restart. The journal also stores the submitting peer's completed
outcomes. `tasks.owner_status(task_id)` in Python or
`tasks.ownerStatus(taskId)` in TypeScript reads that local snapshot. An
in-flight owner attempt found after restart becomes
`FAILED/RECOVERY_UNCERTAIN` without automatic replay. The journal stores
worker payloads and results, so protect its directory as sensitive local data. The
default remains memory only. Version 1 worker journals migrate to version 2.
Python and Node can load each other's version 2 owner journal. Use only one
process per journal path. Status snapshots reject malformed progress and do
not move backward from a terminal state. A Python worker also preserves a
lease-expired state when its handler raises after cancellation.

After an owner restart, call `await tasks.reconcile(task_id, endpoint=...)`
in Python or `await tasks.reconcile(taskId, endpoint)` in TypeScript to check
an uncertain attempt. The worker must grant
`rpc.invoke:googly-23.tasks.snapshot` and `tasks.status:<type>` to that owner.
The snapshot query does not renew a running worker lease. A confirmed terminal
result replaces the local `RECOVERY_UNCERTAIN` record; running, missing or
still-uncertain work remains uncertain and is never replayed. Keep the exact
task ID from `owner_status` / `ownerStatus` or the journal for this operation.

An application can explicitly retry a failed, cancelled or expired task on
the **same worker** only when that worker registered its handler with
`idempotent=True` (Python) or `{ idempotent: true }` (TypeScript). The caller
must supply the original payload; its canonical digest and idempotency key
must match the first attempt. Python:
`new_handle = await tasks.retry(task_id, payload, endpoint=endpoint)`.
TypeScript: `const newHandle = await tasks.retry(taskId, payload, { endpoint })`.
A recovered
`RECOVERY_UNCERTAIN` owner must first reconcile or pass `allow_ambiguous=True`
in Python / `allowAmbiguous: true` in TypeScript as an explicit operator
decision. The worker never automatically replays the handler. A retry uses a
new attempt ID and one higher generation, up to generation 2. Old handles,
status requests and callbacks cannot update the current attempt. A worker
whose previous handler has not finished cleanup returns `BUSY`; retry after
that handler stops. A non-idempotent worker rejects the offer.

There is no durable callback replay, automatic reconciliation, reassignment,
automatic retry, approval token or remote shell.
It does not guarantee exactly once effects. Published package alphas predate
these optional modules.
