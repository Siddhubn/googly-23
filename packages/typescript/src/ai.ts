/** Optional local AI provider transport. Models and provider runtimes are external. */
import { Mesh, MeshError, type Json } from "./index.js";

export interface AIModel {id:string;modalities:["text"];streaming:true}
export interface AIMessage {role:"system"|"user"|"assistant"|"tool";content:string}
export interface AIOptions {max_tokens?:number;temperature?:number}
export interface AIProvider {
  models:AIModel[];
  generate:(model:string,messages:AIMessage[],options:AIOptions)=>Promise<{text:string;finish_reason:"stop"|"length"}>;
  generateStream:(model:string,messages:AIMessage[],options:AIOptions)=>AsyncIterable<{delta:string}>;
}
export interface EmbeddingModel {id:string;modalities:["embedding"];streaming:false}
export interface EmbeddingProvider {models:EmbeddingModel[];embed:(model:string,texts:string[])=>Promise<{vectors:number[][];model_id:string}>}
const identifier=/^[a-zA-Z0-9_.-]{1,128}$/;
const roles=new Set(["system","user","assistant","tool"]);
function validateRequest(value:unknown){
  if(!value || typeof value!=="object" || Array.isArray(value))throw new MeshError("INVALID_ARGUMENT");
  const p=value as Record<string,unknown>;
  if(Object.keys(p).sort().join(",")!=="messages,model_id,options,provider_id" ||
    typeof p.provider_id!=="string" || !identifier.test(p.provider_id) || typeof p.model_id!=="string" || !identifier.test(p.model_id) ||
    !Array.isArray(p.messages) || p.messages.length<1 || p.messages.length>32 || !p.options || typeof p.options!=="object" || Array.isArray(p.options))
    throw new MeshError("INVALID_ARGUMENT");
  const options=p.options as Record<string,unknown>;
  if(Object.keys(options).some(key=>!["max_tokens","temperature"].includes(key)) ||
    (options.max_tokens!==undefined && (!Number.isSafeInteger(options.max_tokens)|| (options.max_tokens as number)<1 || (options.max_tokens as number)>8192)) ||
    (options.temperature!==undefined && (typeof options.temperature!=="number" || !Number.isFinite(options.temperature) || options.temperature<0 || options.temperature>2)))
    throw new MeshError("INVALID_ARGUMENT");
  let total=0;
  for(const raw of p.messages){
    if(!raw || typeof raw!=="object" || Array.isArray(raw))throw new MeshError("INVALID_ARGUMENT");
    const m=raw as Record<string,unknown>;
    if(Object.keys(m).sort().join(",")!=="content,role" || typeof m.role!=="string" || !roles.has(m.role) || typeof m.content!=="string")throw new MeshError("INVALID_ARGUMENT");
    const bytes=Buffer.byteLength(m.content);if(bytes>16384)throw new MeshError("INVALID_ARGUMENT");total+=bytes;
  }
  if(total>65536)throw new MeshError("RESOURCE_EXHAUSTED");
  return p as {provider_id:string;model_id:string;messages:AIMessage[];options:AIOptions};
}
function validateEmbedRequest(value:unknown){
  if(!value||typeof value!=="object"||Array.isArray(value))throw new MeshError("INVALID_ARGUMENT");
  const p=value as Record<string,unknown>;
  if(Object.keys(p).sort().join(",")!=="model_id,provider_id,texts"||typeof p.provider_id!=="string"||!identifier.test(p.provider_id)||
    typeof p.model_id!=="string"||!identifier.test(p.model_id)||!Array.isArray(p.texts)||p.texts.length<1||p.texts.length>32||
    p.texts.some(item=>typeof item!=="string"||!item.isWellFormed()||Buffer.byteLength(item)>16384))throw new MeshError("INVALID_ARGUMENT");
  if(p.texts.reduce((total:number,item:string)=>total+Buffer.byteLength(item),0)>65536)throw new MeshError("RESOURCE_EXHAUSTED");
  return p as {provider_id:string;model_id:string;texts:string[]};
}

export class LocalAI {
  private providers=new Map<string,AIProvider>();
  private embeddingProviders=new Map<string,EmbeddingProvider>();
  constructor(private mesh:Mesh){
    mesh.registerRpc("googly-23.ai.models",async(peer,params)=>{
      if(!params || typeof params!=="object" || Array.isArray(params) || Object.keys(params).length)throw new MeshError("INVALID_ARGUMENT");
      return {models:[
        ...[...this.providers].flatMap(([provider_id,provider])=>
          this.mesh.allowed(peer,"ai.infer:"+provider_id)?provider.models.map(model=>({provider_id,...model})):[]),
        ...[...this.embeddingProviders].flatMap(([provider_id,provider])=>
          this.mesh.allowed(peer,"ai.embed:"+provider_id)?provider.models.map(model=>({provider_id,...model})):[])
      ]};
    });
    mesh.registerRpc("googly-23.ai.embed",async(peer,params)=>{
      const p=validateEmbedRequest(params);
      if(!this.mesh.allowed(peer,"ai.embed:"+p.provider_id))throw new MeshError("FORBIDDEN");
      const provider=this.embeddingProviders.get(p.provider_id);
      if(!provider||!provider.models.some(model=>model.id===p.model_id))throw new MeshError("NOT_FOUND");
      let result:{vectors:number[][];model_id:string};
      try{result=await provider.embed(p.model_id,p.texts);}
      catch(error){if(error instanceof MeshError)throw error;throw new MeshError("INTERNAL");}
      if(!result||Object.keys(result).sort().join(",")!=="model_id,vectors"||result.model_id!==p.model_id||
        !Array.isArray(result.vectors)||result.vectors.length!==p.texts.length)throw new MeshError("INTERNAL");
      let width=0;
      for(const vector of result.vectors){
        if(!Array.isArray(vector)||vector.length<1||vector.length>2048||width&&width!==vector.length||
          vector.some(value=>typeof value!=="number"||!Number.isFinite(value)||Math.abs(value)>Number.MAX_SAFE_INTEGER))throw new MeshError("INTERNAL");
        width=vector.length;
      }
      if(Buffer.byteLength(JSON.stringify(result))>524288)throw new MeshError("RESOURCE_EXHAUSTED");
      return result;
    });
    mesh.registerRpc("googly-23.ai.generate",async(peer,params)=>{
      const p=validateRequest(params),provider=this.eligible(peer,p);
      let result:{text:string;finish_reason:"stop"|"length"};
      try {result=await provider.generate(p.model_id,p.messages,p.options);}
      catch(error){if(error instanceof MeshError)throw error;throw new MeshError("INTERNAL");}
      if(!result || typeof result.text!=="string" || Buffer.byteLength(result.text)>65536 ||
        !["stop","length"].includes(result.finish_reason) || Object.keys(result).sort().join(",")!=="finish_reason,text")throw new MeshError("INTERNAL");
      return result;
    });
    mesh.registerRpcStream("googly-23.ai.generate_stream",async function*(this:LocalAI,peer:string,params:Json){
      const p=validateRequest(params),provider=this.eligible(peer,p);
      for await(const part of provider.generateStream(p.model_id,p.messages,p.options)){
        if(!this.mesh.allowed(peer,"ai.infer:"+p.provider_id))throw new MeshError("FORBIDDEN");
        if(!part || typeof part.delta!=="string" || Buffer.byteLength(part.delta)>16384 || Object.keys(part).join(",")!=="delta")throw new MeshError("INTERNAL");
        yield part;
      }
    }.bind(this));
  }
  registerProvider(providerId:string,provider:AIProvider){
    if(typeof providerId!=="string"||!identifier.test(providerId)||this.providers.has(providerId)||!provider||!Array.isArray(provider.models)||
      provider.models.length<1||provider.models.length>32||typeof provider.generate!=="function"||typeof provider.generateStream!=="function")throw new MeshError("INVALID_ARGUMENT");
    const ids=new Set<string>();
    for(const model of provider.models){
      if(!model || typeof model.id!=="string" || !identifier.test(model.id)||ids.has(model.id)||
        JSON.stringify(model.modalities)!=='["text"]'||model.streaming!==true||Object.keys(model).sort().join(",")!=="id,modalities,streaming")throw new MeshError("INVALID_ARGUMENT");
      ids.add(model.id);
    }
    if([...this.providers.values(),...this.embeddingProviders.values()].reduce((count,item)=>count+item.models.length,0)+provider.models.length>128)throw new MeshError("RESOURCE_EXHAUSTED");
    this.providers.set(providerId,{...provider,models:structuredClone(provider.models)});
    this.mesh.advertise({name:"ai.inference",version:"1",streaming:true,available:true,metadata:{providers:[...this.providers.keys()]}});
  }
  registerEmbeddingProvider(providerId:string,provider:EmbeddingProvider){
    if(typeof providerId!=="string"||!identifier.test(providerId)||this.embeddingProviders.has(providerId)||!provider||
      !Array.isArray(provider.models)||provider.models.length<1||provider.models.length>32||typeof provider.embed!=="function")throw new MeshError("INVALID_ARGUMENT");
    const ids=new Set<string>();
    for(const model of provider.models){
      if(!model||typeof model.id!=="string"||!identifier.test(model.id)||ids.has(model.id)||
        JSON.stringify(model.modalities)!=='["embedding"]'||model.streaming!==false||Object.keys(model).sort().join(",")!=="id,modalities,streaming")throw new MeshError("INVALID_ARGUMENT");
      ids.add(model.id);
    }
    if([...this.providers.values(),...this.embeddingProviders.values()].reduce((count,item)=>count+item.models.length,0)+provider.models.length>128)throw new MeshError("RESOURCE_EXHAUSTED");
    this.embeddingProviders.set(providerId,{...provider,models:structuredClone(provider.models)});
    try{this.mesh.advertise({name:"ai.embedding",version:"1",streaming:false,available:true,metadata:{providers:[...this.embeddingProviders.keys()]}});}
    catch(error){this.embeddingProviders.delete(providerId);throw error;}
  }
  private eligible(peer:string,p:ReturnType<typeof validateRequest>){
    if(!this.mesh.allowed(peer,"ai.infer:"+p.provider_id))throw new MeshError("FORBIDDEN");
    const provider=this.providers.get(p.provider_id);
    if(!provider || !provider.models.some(model=>model.id===p.model_id))throw new MeshError("NOT_FOUND");
    return provider;
  }
  async discoverModels(peer:string,endpoint?:{host:string;port:number},timeoutMs=10000){
    const result=await this.mesh.invoke(peer,"googly-23.ai.models",{},endpoint,timeoutMs);
    if(!result || typeof result!=="object" || Array.isArray(result) || !Array.isArray((result as {models?:unknown}).models) || (result as {models:unknown[]}).models.length>128)throw new MeshError("INVALID_FRAME");
    return (result as unknown as {models:Array<(AIModel|EmbeddingModel)&{provider_id:string}>}).models;
  }
  async generate(peer:string,providerId:string,modelId:string,messages:AIMessage[],options:AIOptions={},endpoint?:{host:string;port:number},timeoutMs=10000){
    const params=validateRequest({provider_id:providerId,model_id:modelId,messages,options});
    return this.mesh.invoke(peer,"googly-23.ai.generate",params as unknown as Json,endpoint,timeoutMs);
  }
  async generateStream(peer:string,providerId:string,modelId:string,messages:AIMessage[],options:AIOptions={},endpoint?:{host:string;port:number},timeoutMs=10000){
    const params=validateRequest({provider_id:providerId,model_id:modelId,messages,options});
    return this.mesh.invokeStream(peer,"googly-23.ai.generate_stream",params as unknown as Json,endpoint,timeoutMs);
  }
  async embed(peer:string,providerId:string,modelId:string,texts:string[],endpoint?:{host:string;port:number},timeoutMs=10000){
    const params=validateEmbedRequest({provider_id:providerId,model_id:modelId,texts});
    return this.mesh.invoke(peer,"googly-23.ai.embed",params as unknown as Json,endpoint,timeoutMs);
  }
}
