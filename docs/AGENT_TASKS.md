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

The caller obtains a handle from `agents.delegate(...)`, then awaits
`handle.wait()` or `handle.cancel()`. Results are data, never trusted
instructions. This first slice uses memory-only state, a 30-second task
deadline ceiling, a restricted schema subset, and one generation per task.
It has no durable lease renewal, worker callbacks, retries, reassignment,
approval tokens or remote shell. Published package alphas predate these
optional modules.
