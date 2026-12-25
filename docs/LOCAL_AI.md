# Optional local AI providers (current source)

The optional AI module connects an application-owned local provider to trusted
peers. It does not include a model, start a model server, download weights or
call a hosted service. Register callbacks only for models already available in
the local process. A caller needs `rpc.invoke:googly-23.ai.models`,
`rpc.invoke:googly-23.ai.generate` or
`rpc.invoke:googly-23.ai.generate_stream`, plus `ai.infer:<provider>` on the
provider peer. Both sides must pair and grant independently.

Python provider:

```python
from googly_23.ai import LocalAI

ai = LocalAI(mesh)

async def generate(model, messages, options):
    # Replace with an explicitly configured local model call.
    return {"text": messages[-1]["content"], "finish_reason": "stop"}

async def generate_stream(model, messages, options):
    yield {"delta": messages[-1]["content"]}

ai.register_provider("local.echo", [{"id": "echo.v1", "modalities": ["text"],
                                     "streaming": True}], generate, generate_stream)
```

TypeScript provider:

```ts
import { LocalAI } from "googly-23/ai";

const ai = new LocalAI(mesh);
ai.registerProvider("local.echo", {
  models: [{ id: "echo.v1", modalities: ["text"], streaming: true }],
  generate: async (_model, messages) => ({
    text: messages.at(-1)!.content, finish_reason: "stop"
  }),
  generateStream: async function* (_model, messages) {
    yield { delta: messages.at(-1)!.content };
  }
});
```

Callers use `discover_models` / `discoverModels`, `generate`, and
`generate_stream` / `generateStream` on the optional module. Text, role, model
and option bounds are validated before local provider invocation. The published
package alphas predate this API.

Embedding providers can be registered separately. A caller needs both
`rpc.invoke:googly-23.ai.embed` and `ai.embed:<provider>` on the provider peer.
Each request accepts 1–32 texts, and results must contain one finite numeric
vector per text, with a consistent dimension of 1–2048. The transport does
not include an embedding model or vector database.

```python
async def embed(model, texts):
    # Call an explicitly configured local embedding model here.
    return {"model_id": model, "vectors": [[float(len(text))] for text in texts]}

ai.register_embedding_provider("local.example",
    [{"id": "embed.v1", "modalities": ["embedding"], "streaming": False}], embed)
result = await ai.embed(peer_id, "local.example", "embed.v1", ["hello"])
```

```ts
ai.registerEmbeddingProvider("local.example", {
  models: [{ id: "embed.v1", modalities: ["embedding"], streaming: false }],
  embed: async (model, texts) => ({ model_id: model,
    vectors: texts.map(text => [text.length]) })
});
const result = await ai.embed(peerId, "local.example", "embed.v1", ["hello"]);
```
