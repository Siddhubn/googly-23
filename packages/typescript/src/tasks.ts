/** Optional bounded registered task transport; no remote code execution. */
import { createHash, randomUUID } from "node:crypto";
import { canonicalJson } from "./files.js";
import { Mesh, MeshError, type Json } from "./index.js";

export type Schema={type:"object"|"array"|"string"|"integer"|"boolean"|"null";
  properties?:Record<string,Schema>;required?:string[];additionalProperties?:boolean;
  items?:Schema;maxLength?:number;maxItems?:number;minimum?:number;maximum?:number};
export interface TaskContext {signal:AbortSignal;reportProgress:(value:number)=>void}
type Worker={handler:(payload:Json,context:TaskContext)=>Promise<Json>;input:Schema;output:Schema;idempotent:boolean;agentId?:string};
type RecordState={task_id:string;attempt_id:string;generation:0;type:string;payload:Json;owner:string;digest:string;
  idempotency_key:string;state:string;progress:number;expires:number;controller?:AbortController;result?:Json;error?:string};
const taskType=/^[a-z0-9_-]+(?:\.[a-z0-9_-]+)*$/;
const uuid=/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
const terminal=new Set(["COMPLETED","FAILED","CANCELLED","EXPIRED"]);
function validate(value:unknown,schema:Schema,depth=0):void{
  if(depth>16||!schema||typeof schema!=="object"||Object.keys(schema).some(k=>!["type","properties","required","additionalProperties","items","maxLength","maxItems","minimum","maximum"].includes(k)))throw new MeshError("INVALID_ARGUMENT");
  if(schema.type==="object"){
    if(!value||typeof value!=="object"||Array.isArray(value)||!schema.properties||typeof schema.properties!=="object"||
      !Array.isArray(schema.required))throw new MeshError("INVALID_ARGUMENT");
    const object=value as Record<string,unknown>;
    if(schema.required.some(k=>typeof k!=="string"||!Object.hasOwn(object,k))||
      (schema.additionalProperties!==true&&Object.keys(object).some(k=>!Object.hasOwn(schema.properties!,k))))throw new MeshError("INVALID_ARGUMENT");
    for(const [key,item] of Object.entries(object))if(schema.properties[key])validate(item,schema.properties[key],depth+1);
  }else if(schema.type==="array"){
    if(!Array.isArray(value)||value.length>(schema.maxItems??128)||!schema.items)throw new MeshError("INVALID_ARGUMENT");
    for(const item of value)validate(item,schema.items,depth+1);
  }else if(schema.type==="string"){
    if(typeof value!=="string"||value.length>(schema.maxLength??16384))throw new MeshError("INVALID_ARGUMENT");
  }else if(schema.type==="integer"){
    if(!Number.isSafeInteger(value)||(value as number)<(schema.minimum??-Number.MAX_SAFE_INTEGER)||(value as number)>(schema.maximum??Number.MAX_SAFE_INTEGER))throw new MeshError("INVALID_ARGUMENT");
  }else if(schema.type==="boolean"){
    if(typeof value!=="boolean")throw new MeshError("INVALID_ARGUMENT");
  }else if(schema.type==="null"){
    if(value!==null)throw new MeshError("INVALID_ARGUMENT");
  }else throw new MeshError("INVALID_ARGUMENT");
}

export class TaskHandle {
  constructor(private tasks:Tasks,private peer:string,private endpoint:{host:string;port:number}|undefined,
    public ids:{task_id:string;attempt_id:string;generation:0}){}
  status(){return this.tasks.mesh.invoke(this.peer,"googly-23.tasks.status",this.ids,this.endpoint) as Promise<{state:string;progress:number;result?:Json;error?:string}>;}
  async wait(timeoutMs=30000){
    const expires=Date.now()+timeoutMs;
    for(;;){
      const state=await this.status();if(terminal.has(state.state))return state;
      if(Date.now()>=expires)throw new MeshError("TIMEOUT");
      await new Promise(resolve=>setTimeout(resolve,200));
    }
  }
  cancel(){return this.tasks.mesh.invoke(this.peer,"googly-23.tasks.cancel",{...this.ids,reason:"caller cancelled"},this.endpoint);}
}

export class Tasks {
  private workers=new Map<string,Worker>();
  private records=new Map<string,RecordState>();
  private idempotency=new Map<string,{taskId:string;digest:string}>();
  private active=0;
  constructor(public mesh:Mesh){
    mesh.registerRpc("googly-23.tasks.offer",(peer,value)=>this.offer(peer,value));
    mesh.registerRpc("googly-23.tasks.start",(peer,value)=>this.start(peer,value));
    mesh.registerRpc("googly-23.tasks.status",(peer,value)=>this.status(peer,value));
    mesh.registerRpc("googly-23.tasks.cancel",(peer,value)=>this.cancel(peer,value));
  }
  registerWorker(type:string,handler:(payload:Json,context:TaskContext)=>Promise<Json>,input:Schema,output:Schema,
    options:{idempotent?:boolean;agentId?:string}={}){
    if(typeof type!=="string"||!taskType.test(type)||type.length>128||this.workers.has(type)||typeof handler!=="function"||
      !input||!output||typeof input!=="object"||typeof output!=="object")throw new MeshError("INVALID_ARGUMENT");
    this.workers.set(type,{handler,input,output,idempotent:options.idempotent??false,agentId:options.agentId});
    this.mesh.advertise({name:"tasks."+type,version:"1",streaming:false,available:true,metadata:{idempotent:options.idempotent??false}});
  }
  private getRecord(peer:string,value:Json,action:string){
    if(!value||typeof value!=="object"||Array.isArray(value))throw new MeshError("INVALID_ARGUMENT");
    const v=value as Record<string,Json>;
    if(typeof v.task_id!=="string"||!uuid.test(v.task_id)||typeof v.attempt_id!=="string"||!uuid.test(v.attempt_id)||v.generation!==0)throw new MeshError("INVALID_ARGUMENT");
    const record=this.records.get(v.task_id);
    if(!record||record.owner!==peer||record.attempt_id!==v.attempt_id||record.generation!==v.generation)throw new MeshError("NOT_FOUND");
    if(!this.mesh.allowed(peer,"tasks."+action+":"+record.type))throw new MeshError("FORBIDDEN");
    if(record.state==="ACCEPTED"&&Date.now()>record.expires)record.state="EXPIRED";
    return record;
  }
  private prune(){
    const now=Date.now();
    for(const [id,record] of this.records){
      if(record.state==="ACCEPTED"&&now>record.expires)record.state="EXPIRED";
      if(terminal.has(record.state)&&now-record.expires>3600000){
        this.records.delete(id);
        const key=record.owner+":"+record.type+":"+record.idempotency_key;
        if(this.idempotency.get(key)?.taskId===id)this.idempotency.delete(key);
      }
    }
  }
  private async offer(peer:string,value:Json):Promise<Json>{
    if(!value||typeof value!=="object"||Array.isArray(value))throw new MeshError("INVALID_ARGUMENT");
    const v=value as Record<string,Json>,keys=Object.keys(v).filter(k=>k!=="agent_id").sort().join(",");
    if(keys!=="attempt_id,deadline_ms,generation,idempotency_key,lease_ms,payload,task_id,type"||
      typeof v.task_id!=="string"||!uuid.test(v.task_id)||typeof v.attempt_id!=="string"||!uuid.test(v.attempt_id)||v.generation!==0||
      !Number.isSafeInteger(v.deadline_ms)||(v.deadline_ms as number)<1||(v.deadline_ms as number)>30000||
      !Number.isSafeInteger(v.lease_ms)||(v.lease_ms as number)<1||(v.lease_ms as number)>30000||
      typeof v.idempotency_key!=="string"||v.idempotency_key.length<1||v.idempotency_key.length>128)throw new MeshError("INVALID_ARGUMENT");
    const type=v.type;if(typeof type!=="string")throw new MeshError("INVALID_ARGUMENT");
    const worker=this.workers.get(type);if(!worker)throw new MeshError("NOT_FOUND");
    if(!this.mesh.allowed(peer,"tasks.submit:"+type))throw new MeshError("FORBIDDEN");
    if((v.agent_id??undefined)!==worker.agentId||(worker.agentId&&!this.mesh.allowed(peer,"agents.delegate:"+type)))throw new MeshError("FORBIDDEN");
    validate(v.payload,worker.input);
    let digest:string;
    try {const encoded=canonicalJson(v.payload);if(encoded.length>65536)throw new MeshError("RESOURCE_EXHAUSTED");
      digest=createHash("sha256").update(encoded).digest("hex");}
    catch(error){if(error instanceof MeshError)throw error;throw new MeshError("INVALID_ARGUMENT");}
    this.prune();
    const key=peer+":"+type+":"+v.idempotency_key;
    const existing=this.idempotency.get(key);
    if(existing&&(existing.taskId!==v.task_id||existing.digest!==digest))throw new MeshError("CONFLICT");
    const previous=this.records.get(v.task_id);
    if(previous){if(previous.owner!==peer||previous.digest!==digest||previous.attempt_id!==v.attempt_id)throw new MeshError("CONFLICT");return {accepted:true};}
    if(this.records.size>=128||[...this.records.values()].filter(r=>r.owner===peer&&!terminal.has(r.state)).length>=32)throw new MeshError("BUSY",true);
    this.records.set(v.task_id,{task_id:v.task_id,attempt_id:v.attempt_id,generation:0,type,payload:v.payload,owner:peer,digest,
      idempotency_key:v.idempotency_key,state:"ACCEPTED",progress:0,expires:Date.now()+Number(v.deadline_ms)});
    this.idempotency.set(key,{taskId:v.task_id,digest});
    return {accepted:true};
  }
  private async run(record:RecordState,worker:Worker){
    const controller=record.controller!,remaining=Math.max(1,record.expires-Date.now());
    const timer=setTimeout(()=>{if(record.state==="RUNNING"){record.state="EXPIRED";record.error="TIMEOUT";}controller.abort();},remaining);
    try {
      if(!this.mesh.allowed(record.owner,"tasks.submit:"+record.type))throw new MeshError("FORBIDDEN");
      const result=await worker.handler(record.payload,{signal:controller.signal,reportProgress:value=>{
        if(typeof value!=="number"||!Number.isFinite(value)||value<0||value>1||terminal.has(record.state))throw new MeshError("INVALID_ARGUMENT");
        record.progress=value;
      }});
      if(Date.now()>record.expires)throw new MeshError("TIMEOUT");
      validate(result,worker.output);
      if(record.state==="RUNNING"){record.result=result;record.state="COMPLETED";record.progress=1;}
    }catch(error){
      if(record.state==="RUNNING"){
        record.state=controller.signal.aborted?"EXPIRED":"FAILED";
        record.error=controller.signal.aborted?"TIMEOUT":error instanceof MeshError?error.code:"INTERNAL";
      }
    }finally{clearTimeout(timer);this.active--;}
  }
  private async start(peer:string,value:Json):Promise<Json>{
    if(!value||typeof value!=="object"||Array.isArray(value)||Object.keys(value).sort().join(",")!=="attempt_id,generation,task_id")throw new MeshError("INVALID_ARGUMENT");
    const record=this.getRecord(peer,value,"submit");
    if(record.state==="ACCEPTED"){
      if(Date.now()>record.expires){record.state="EXPIRED";throw new MeshError("TIMEOUT");}
      if(this.active>=4)throw new MeshError("BUSY",true);
      record.state="RUNNING";record.controller=new AbortController();this.active++;
      void this.run(record,this.workers.get(record.type)!);
    }
    return {started:record.state==="RUNNING"||record.state==="COMPLETED"};
  }
  private async status(peer:string,value:Json):Promise<Json>{
    if(!value||typeof value!=="object"||Array.isArray(value)||Object.keys(value).sort().join(",")!=="attempt_id,generation,task_id")throw new MeshError("INVALID_ARGUMENT");
    const r=this.getRecord(peer,value,"status");
    return {state:r.state,progress:r.progress,...(r.result!==undefined?{result:r.result}:{}),...(r.error?{error:r.error}:{})};
  }
  private async cancel(peer:string,value:Json):Promise<Json>{
    if(!value||typeof value!=="object"||Array.isArray(value)||Object.keys(value).sort().join(",")!=="attempt_id,generation,reason,task_id"||
      typeof (value as Record<string,Json>).reason!=="string"||((value as Record<string,Json>).reason as string).length>128)throw new MeshError("INVALID_ARGUMENT");
    const r=this.getRecord(peer,value,"cancel");
    if(!terminal.has(r.state)){r.state="CANCELLED";r.controller?.abort();}
    return {accepted:true};
  }
  async submit(peer:string,type:string,payload:Json,options:{endpoint?:{host:string;port:number};deadlineMs?:number;agentId?:string;idempotencyKey?:string}={}){
    if(typeof type!=="string"||!taskType.test(type))throw new MeshError("INVALID_ARGUMENT");
    const ids={task_id:randomUUID(),attempt_id:randomUUID(),generation:0 as const};
    const deadline=options.deadlineMs??10000;
    const offer={...ids,type,payload,deadline_ms:deadline,lease_ms:Math.min(deadline,30000),idempotency_key:options.idempotencyKey??ids.task_id,
      ...(options.agentId?{agent_id:options.agentId}:{})};
    const accepted=await this.mesh.invoke(peer,"googly-23.tasks.offer",offer as Json,options.endpoint);
    if(!accepted||typeof accepted!=="object"||Array.isArray(accepted)||(accepted as Record<string,Json>).accepted!==true)throw new MeshError("INVALID_FRAME");
    const started=await this.mesh.invoke(peer,"googly-23.tasks.start",ids,options.endpoint);
    if(!started||typeof started!=="object"||Array.isArray(started)||(started as Record<string,Json>).started!==true)throw new MeshError("INVALID_FRAME");
    return new TaskHandle(this,peer,options.endpoint,ids);
  }
}
