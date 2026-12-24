"""Optional local AI provider transport. No model or provider runtime is included."""
from __future__ import annotations

import re
from .mesh import MeshError, frame
from .wire import encode

_ID = re.compile(r"[a-zA-Z0-9_.-]{1,128}\Z")
_ROLES = {"system", "user", "assistant", "tool"}


def _request(value):
    if not isinstance(value, dict) or set(value) != {"provider_id", "model_id", "messages", "options"}:
        raise MeshError("INVALID_ARGUMENT")
    provider, model, messages, options = (value[k] for k in ("provider_id", "model_id", "messages", "options"))
    if not isinstance(provider, str) or not _ID.fullmatch(provider) or not isinstance(model, str) or not _ID.fullmatch(model):
        raise MeshError("INVALID_ARGUMENT")
    if not isinstance(messages, list) or not 1 <= len(messages) <= 32 or not isinstance(options, dict) or set(options) - {"max_tokens", "temperature"}:
        raise MeshError("INVALID_ARGUMENT")
    if any(not isinstance(m, dict) or set(m) != {"role", "content"} or not isinstance(m["role"],str) or m["role"] not in _ROLES or not isinstance(m["content"], str) or len(m["content"].encode()) > 16384 for m in messages):
        raise MeshError("INVALID_ARGUMENT")
    if sum(len(m["content"].encode()) for m in messages) > 65536:
        raise MeshError("RESOURCE_EXHAUSTED")
    if "max_tokens" in options and (type(options["max_tokens"]) is not int or not 1 <= options["max_tokens"] <= 8192):
        raise MeshError("INVALID_ARGUMENT")
    if "temperature" in options and (type(options["temperature"]) not in (int, float) or not 0 <= options["temperature"] <= 2):
        raise MeshError("INVALID_ARGUMENT")
    return provider, model, messages, options


class LocalAI:
    """Expose explicitly registered local provider callbacks over authenticated RPC."""
    def __init__(self, mesh):
        self.mesh = mesh
        self.providers = {}
        mesh.register_rpc("googly-23.ai.models", self._models)
        mesh.register_rpc("googly-23.ai.generate", self._generate)
        mesh.register_rpc_stream("googly-23.ai.generate_stream", self._stream)

    def register_provider(self, provider_id, models, generate, generate_stream):
        if not isinstance(provider_id, str) or not _ID.fullmatch(provider_id) or provider_id in self.providers:
            raise MeshError("INVALID_ARGUMENT")
        if not isinstance(models, list) or not 1 <= len(models) <= 32 or not callable(generate) or not callable(generate_stream):
            raise MeshError("INVALID_ARGUMENT")
        clean = []
        for model in models:
            if not isinstance(model, dict) or set(model) != {"id", "modalities", "streaming"} or not isinstance(model["id"], str) or not _ID.fullmatch(model["id"]) or not isinstance(model["modalities"], list) or model["modalities"] != ["text"] or model["streaming"] is not True:
                raise MeshError("INVALID_ARGUMENT")
            clean.append({"id":model["id"],"modalities":["text"],"streaming":True})
        if len({model["id"] for model in clean}) != len(clean) or sum(len(entry[0]) for entry in self.providers.values())+len(clean) > 128:
            raise MeshError("INVALID_ARGUMENT")
        self.providers[provider_id] = (clean, generate, generate_stream)
        self.mesh.advertise({"name":"ai.inference", "version":"1", "streaming":True,
                             "available":True, "metadata":{"providers":list(self.providers)}})

    async def _models(self, peer, params):
        if params != {}:
            raise MeshError("INVALID_ARGUMENT")
        return {"models":[{"provider_id":provider,"id":model["id"],"modalities":["text"],"streaming":True}
                          for provider,(models,_,_) in self.providers.items()
                          if self.mesh._allowed(peer,"ai.infer:"+provider) for model in models]}

    def _eligible(self, peer, params):
        provider, model, messages, options = _request(params)
        if not self.mesh._allowed(peer,"ai.infer:"+provider):
            raise MeshError("FORBIDDEN")
        entry = self.providers.get(provider)
        if not entry or model not in {item["id"] for item in entry[0]}:
            raise MeshError("NOT_FOUND")
        return entry, model, messages, options

    async def _generate(self, peer, params):
        entry, model, messages, options = self._eligible(peer,params)
        try:
            result = await entry[1](model,messages,options)
        except MeshError:
            raise
        except Exception as exc:
            raise MeshError("INTERNAL") from exc
        if not isinstance(result,dict) or set(result) != {"text","finish_reason"} or not isinstance(result["text"],str) or len(result["text"].encode()) > 65536 or result["finish_reason"] not in ("stop","length"):
            raise MeshError("INTERNAL")
        encode(frame("RPC_RESULT",{"value":result}))
        return result

    async def _stream(self, peer, params):
        entry, model, messages, options = self._eligible(peer,params)
        async for part in entry[2](model,messages,options):
            if not self.mesh._allowed(peer,"ai.infer:"+params["provider_id"]):
                raise MeshError("FORBIDDEN")
            if not isinstance(part,dict) or set(part) != {"delta"} or not isinstance(part["delta"],str) or len(part["delta"].encode()) > 16384:
                raise MeshError("INTERNAL")
            yield part

    async def discover_models(self, peer, *, endpoint=None, timeout=10):
        result = await self.mesh.invoke(peer,"googly-23.ai.models",{},endpoint=endpoint,timeout=timeout)
        if not isinstance(result,dict) or set(result) != {"models"} or not isinstance(result["models"],list) or len(result["models"]) > 128:
            raise MeshError("INVALID_FRAME")
        return result["models"]

    async def generate(self, peer, provider_id, model_id, messages, options=None, *, endpoint=None, timeout=10):
        params={"provider_id":provider_id,"model_id":model_id,"messages":messages,"options":options or {}}
        _request(params)
        return await self.mesh.invoke(peer,"googly-23.ai.generate",params,endpoint=endpoint,timeout=timeout)

    async def generate_stream(self, peer, provider_id, model_id, messages, options=None, *, endpoint=None, timeout=10):
        params={"provider_id":provider_id,"model_id":model_id,"messages":messages,"options":options or {}}
        _request(params)
        return await self.mesh.invoke_stream(peer,"googly-23.ai.generate_stream",params,endpoint=endpoint,timeout=timeout)
