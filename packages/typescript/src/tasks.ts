/** Optional bounded registered task transport; no remote code execution. */
import { createHash, randomUUID } from "node:crypto";
import { closeSync, existsSync, fsyncSync, lstatSync, mkdirSync, openSync, readFileSync, renameSync, unlinkSync, writeSync } from "node:fs";
import { dirname, basename, join } from "node:path";
import { canonicalJson } from "./files.js";
import { Mesh, MeshError, type Json } from "./index.js";

export type Schema={type:"object"|"array"|"string"|"integer"|"boolean"|"null";
  properties?:Record<string,Schema>;required?:string[];additionalProperties?:boolean;
  items?:Schema;maxLength?:number;maxItems?:number;minimum?:number;maximum?:number};
export interface TaskContext {signal:AbortSignal;reportProgress:(value:number)=>void;leaseValid:()=>boolean}
type Worker={handler:(payload:Json,context:TaskContext)=>Promise<Json>;input:Schema;output:Schema;idempotent:boolean;agentId?:string};
type RecordState={task_id:string;attempt_id:string;generation:number;type:string;payload:Json;owner:string;digest:string;
  idempotency_key:string;state:string;progress:number;expires:number;leaseExpires:number;lease_ms:number;controller?:AbortController;
  runningDone?:boolean;agent_id?:string;result?:Json;error?:string};
type OwnerRecord={task_id:string;attempt_id:string;generation:number;peer:string;type:string;state:string;updated:number;
  progress?:number;result?:Json;error?:string;lease_ms?:number;deadline_at?:number;digest?:string;idempotency_key?:string;agent_id?:string};
const taskType=/^[a-z0-9_-]+(?:\.[a-z0-9_-]+)*$/;
const uuid=/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
const terminal=new Set(["COMPLETED","FAILED","CANCELLED","EXPIRED"]);
const validGeneration=(value:unknown)=>Number.isSafeInteger(value)&&(value as number)>=0&&(value as number)<=2;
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
    public ids:{task_id:string;attempt_id:string;generation:number}){}
  async status(){
    const owner=this.tasks.ownerStatus(this.ids.task_id);
    if(owner.attempt_id!==this.ids.attempt_id||owner.generation!==this.ids.generation)throw new MeshError("CONFLICT");
    const state=await this.tasks.mesh.invoke(this.peer,"googly-23.tasks.status",this.ids,this.endpoint) as {state:string;progress:number;result?:Json;error?:string};
    this.tasks.updateOwner(this.ids.task_id,state);
    return state;
  }
  async wait(timeoutMs=30000){
    const expires=Date.now()+timeoutMs;
    for(;;){
      const state=await this.status();if(terminal.has(state.state))return state;
      if(Date.now()>=expires)throw new MeshError("TIMEOUT");
      await new Promise(resolve=>setTimeout(resolve,200));
    }
  }
  async cancel(){
    const owner=this.tasks.ownerStatus(this.ids.task_id);
    if(owner.attempt_id!==this.ids.attempt_id||owner.generation!==this.ids.generation)throw new MeshError("CONFLICT");
    const result=await this.tasks.mesh.invoke(this.peer,"googly-23.tasks.cancel",{...this.ids,reason:"caller cancelled"},this.endpoint);
    if(result&&typeof result==="object"&&!Array.isArray(result)&&(result as {accepted?:boolean}).accepted===true){
      try{await this.status();}catch{} // acknowledgement does not establish terminal state
    }
    return result;
  }
}

export class Tasks {
  private workers=new Map<string,Worker>();
  private records=new Map<string,RecordState>();
  private idempotency=new Map<string,{taskId:string;digest:string}>();
  private ownerRecords=new Map<string,OwnerRecord>();
  private active=0;
  constructor(public mesh:Mesh,private journalPath?:string){
    if(journalPath)this.loadJournal();
    mesh.registerRpc("googly-23.tasks.offer",(peer,value)=>this.offer(peer,value));
    mesh.registerRpc("googly-23.tasks.start",(peer,value)=>this.start(peer,value));
    mesh.registerRpc("googly-23.tasks.status",(peer,value)=>this.status(peer,value));
    mesh.registerRpc("googly-23.tasks.snapshot",(peer,value)=>this.snapshot(peer,value));
    mesh.registerRpc("googly-23.tasks.cancel",(peer,value)=>this.cancel(peer,value));
    mesh.registerRpc("googly-23.tasks.complete",(peer,value)=>this.complete(peer,value));
    mesh.registerRpc("googly-23.tasks.heartbeat",(peer,value)=>this.heartbeat(peer,value));
  }
  private loadJournal(){
    if(!this.journalPath||!existsSync(this.journalPath))return;
    let data:unknown;
    try{if(!lstatSync(this.journalPath).isFile())throw Error();const raw=readFileSync(this.journalPath,{flag:"r"});if(raw.length>2_000_000)throw Error();data=JSON.parse(raw.toString());}
    catch{throw new MeshError("INVALID_ARGUMENT");}
    if(!data||typeof data!=="object"||Array.isArray(data))throw new MeshError("INVALID_ARGUMENT");
    const journal=data as {version?:number;records?:RecordState[];owners?:OwnerRecord[]};
    if(![1,2].includes(journal.version??0)||!Array.isArray(journal.records)||journal.records.length>128)throw new MeshError("INVALID_ARGUMENT");
    for(const entry of journal.records){
      if(!entry||typeof entry!=="object"||typeof entry.task_id!=="string"||!uuid.test(entry.task_id)||
        typeof entry.attempt_id!=="string"||!uuid.test(entry.attempt_id)||!validGeneration(entry.generation)||
        typeof entry.owner!=="string"||typeof entry.type!=="string"||typeof entry.digest!=="string"||
        typeof entry.idempotency_key!=="string"||typeof entry.state!=="string"||
        ![...terminal,"ACCEPTED","RUNNING"].includes(entry.state)||this.records.has(entry.task_id))throw new MeshError("INVALID_ARGUMENT");
      const key=entry.owner+":"+entry.type+":"+entry.idempotency_key;
      if(this.idempotency.has(key))throw new MeshError("INVALID_ARGUMENT");
      const recovered={...entry,expires:Date.now(),leaseExpires:Date.now()};
      if(!terminal.has(recovered.state)){recovered.state="FAILED";recovered.error="RECOVERY_UNCERTAIN";}
      this.records.set(entry.task_id,recovered);this.idempotency.set(key,{taskId:entry.task_id,digest:entry.digest});
    }
    const owners=journal.version===2?journal.owners:[];
    if(!Array.isArray(owners)||owners.length>128)throw new MeshError("INVALID_ARGUMENT");
    for(const entry of owners){
      if(!entry||typeof entry!=="object"||typeof entry.task_id!=="string"||!uuid.test(entry.task_id)||
        typeof entry.attempt_id!=="string"||!uuid.test(entry.attempt_id)||!validGeneration(entry.generation)||
        typeof entry.peer!=="string"||typeof entry.type!=="string"||!taskType.test(entry.type)||typeof entry.state!=="string"||
        !Number.isFinite(entry.updated)||entry.updated<0||entry.updated>=1e15||
        (entry.lease_ms!==undefined&&(!Number.isSafeInteger(entry.lease_ms)||entry.lease_ms<1||entry.lease_ms>30000))||
        (entry.deadline_at!==undefined&&(!Number.isSafeInteger(entry.deadline_at)||entry.deadline_at<0||entry.deadline_at>=1e15))||
        (entry.digest!==undefined&&(typeof entry.digest!=="string"||!/^[0-9a-f]{64}$/.test(entry.digest)))||
        (entry.idempotency_key!==undefined&&(typeof entry.idempotency_key!=="string"||entry.idempotency_key.length<1||entry.idempotency_key.length>128))||
        (entry.agent_id!==undefined&&entry.agent_id!==null&&typeof entry.agent_id!=="string")||
        ![...terminal,"CREATED","ACCEPTED","RUNNING"].includes(entry.state)||this.ownerRecords.has(entry.task_id))throw new MeshError("INVALID_ARGUMENT");
      const recovered={...entry};
      if(!terminal.has(recovered.state)){recovered.state="FAILED";recovered.error="RECOVERY_UNCERTAIN";}
      this.ownerRecords.set(entry.task_id,recovered);
    }
    this.persist();
  }
  private persist(){
    if(!this.journalPath)return;
    const records=[...this.records.values()].map(({controller:_,runningDone:____,expires:__,leaseExpires:___,...record})=>record);
    const raw=Buffer.from(JSON.stringify({version:2,records,owners:[...this.ownerRecords.values()]}));
    if(raw.length>2_000_000)throw new MeshError("RESOURCE_EXHAUSTED");
    const parent=dirname(this.journalPath);mkdirSync(parent,{recursive:true,mode:0o700});
    const temporary=join(parent,basename(this.journalPath)+"."+randomUUID()+".tmp");
    const fd=openSync(temporary,"wx",0o600);
    try{
      for(let offset=0;offset<raw.length;)offset+=writeSync(fd,raw,offset);
      fsyncSync(fd);closeSync(fd);
      renameSync(temporary,this.journalPath);
      const dir=openSync(parent,"r");try{fsyncSync(dir);}finally{closeSync(dir);}
    }finally{
      try{closeSync(fd);}catch{}
      if(existsSync(temporary))unlinkSync(temporary);
    }
  }
  registerWorker(type:string,handler:(payload:Json,context:TaskContext)=>Promise<Json>,input:Schema,output:Schema,
    options:{idempotent?:boolean;agentId?:string}={}){
    if(typeof type!=="string"||!taskType.test(type)||type.length>128||this.workers.has(type)||typeof handler!=="function"||
      !input||!output||typeof input!=="object"||typeof output!=="object")throw new MeshError("INVALID_ARGUMENT");
    this.workers.set(type,{handler,input,output,idempotent:options.idempotent??false,agentId:options.agentId});
    this.mesh.advertise({name:"tasks."+type,version:"1",streaming:false,available:true,metadata:{idempotent:options.idempotent??false}});
  }
  ownerStatus(taskId:string):OwnerRecord{
    const record=this.ownerRecords.get(taskId);
    if(!record)throw new MeshError("NOT_FOUND");
    return structuredClone(record);
  }
  async reconcile(taskId:string,endpoint?:{host:string;port:number}):Promise<OwnerRecord>{
    const record=this.ownerRecords.get(taskId);
    if(!record)throw new MeshError("NOT_FOUND");
    if(record.state!=="FAILED"||record.error!=="RECOVERY_UNCERTAIN")return structuredClone(record);
    const ids={task_id:record.task_id,attempt_id:record.attempt_id,generation:record.generation};
    const reply=await this.mesh.invoke(record.peer,"googly-23.tasks.snapshot",ids,endpoint);
    if(!reply||typeof reply!=="object"||Array.isArray(reply))throw new MeshError("INVALID_FRAME");
    const state=reply as Record<string,Json>;
    if(Object.keys(state).some(k=>!["state","progress","result","error"].includes(k))||
      typeof state.state!=="string"||![...terminal,"ACCEPTED","RUNNING"].includes(state.state)||
      (state.progress!==undefined&&(typeof state.progress!=="number"||!Number.isFinite(state.progress)||state.progress<0||state.progress>1))||
      (state.error!==undefined&&(typeof state.error!=="string"||state.error.length>128))||
      (state.result!==undefined&&state.error!==undefined))throw new MeshError("INVALID_FRAME");
    if(!terminal.has(state.state)||state.error==="RECOVERY_UNCERTAIN")return structuredClone(record);
    const confirmed={...record,state:state.state,updated:Date.now()};
    delete confirmed.result;delete confirmed.error;delete confirmed.progress;
    if(state.result!==undefined)confirmed.result=state.result;
    if(state.error!==undefined)confirmed.error=state.error;
    if(state.progress!==undefined)confirmed.progress=state.progress;
    this.ownerRecords.set(taskId,confirmed);
    try{this.persist();}catch(error){this.ownerRecords.set(taskId,record);throw error;}
    return structuredClone(confirmed);
  }
  updateOwner(taskId:string,state:{state:string;progress?:number;result?:Json;error?:string}){
    const record=this.ownerRecords.get(taskId);
    if(!record)return;
    if(!state||![...terminal,"ACCEPTED","RUNNING"].includes(state.state))throw new MeshError("INVALID_FRAME");
    if((state.progress!==undefined&&(!Number.isFinite(state.progress)||state.progress<0||state.progress>1))||
      (state.error!==undefined&&(typeof state.error!=="string"||state.error.length>128))||
      (state.result!==undefined&&state.error!==undefined))throw new MeshError("INVALID_FRAME");
    if(terminal.has(record.state))return;
    if(record.state==="RUNNING"&&state.state==="ACCEPTED")throw new MeshError("INVALID_FRAME");
    delete record.progress;delete record.result;delete record.error;
    if(state.progress!==undefined)record.progress=state.progress;
    if(state.result!==undefined)record.result=state.result;
    if(state.error!==undefined)record.error=state.error;
    record.state=state.state;record.updated=Date.now();this.persist();
  }
  private async complete(peer:string,value:Json):Promise<Json>{
    if(!value||typeof value!=="object"||Array.isArray(value))throw new MeshError("INVALID_ARGUMENT");
    const v=value as Record<string,Json>;
    if(Object.keys(v).some(k=>!["task_id","attempt_id","generation","state","progress","result","error"].includes(k))||
      !["task_id","attempt_id","generation","state"].every(k=>Object.hasOwn(v,k)))throw new MeshError("INVALID_ARGUMENT");
    const record=typeof v.task_id==="string"?this.ownerRecords.get(v.task_id):undefined;
    if(!record||record.peer!==peer||record.attempt_id!==v.attempt_id||record.generation!==v.generation)throw new MeshError("NOT_FOUND");
    if(!this.mesh.allowed(peer,"tasks.callback:"+record.type))throw new MeshError("FORBIDDEN");
    if(typeof v.state!=="string"||!terminal.has(v.state))throw new MeshError("INVALID_ARGUMENT");
    const sameResult=record.result===undefined&&v.result===undefined||
      record.result!==undefined&&v.result!==undefined&&canonicalJson(record.result).equals(canonicalJson(v.result));
    if(terminal.has(record.state))return {accepted:record.state===v.state&&sameResult&&record.error===v.error};
    if(!["ACCEPTED","RUNNING"].includes(record.state))throw new MeshError("CONFLICT");
    this.updateOwner(record.task_id,v as {state:string;progress?:number;result?:Json;error?:string});
    return {accepted:true};
  }
  private async heartbeat(peer:string,value:Json):Promise<Json>{
    if(!value||typeof value!=="object"||Array.isArray(value)||
      Object.keys(value).sort().join(",")!=="attempt_id,generation,progress,task_id")throw new MeshError("INVALID_ARGUMENT");
    const v=value as Record<string,Json>;
    const record=typeof v.task_id==="string"?this.ownerRecords.get(v.task_id):undefined;
    if(!record||record.peer!==peer||record.attempt_id!==v.attempt_id||record.generation!==v.generation)throw new MeshError("NOT_FOUND");
    if(!this.mesh.allowed(peer,"tasks.callback:"+record.type))throw new MeshError("FORBIDDEN");
    if(typeof v.progress!=="number"||!Number.isFinite(v.progress)||v.progress<0||v.progress>1)throw new MeshError("INVALID_ARGUMENT");
    if(!["ACCEPTED","RUNNING"].includes(record.state)||Date.now()>=(record.deadline_at??0))return {renewed:false};
    this.updateOwner(record.task_id,{state:"RUNNING",progress:v.progress});
    return {renewed:true,lease_ms:record.lease_ms!};
  }
  private getRecord(peer:string,value:Json,action:string){
    if(!value||typeof value!=="object"||Array.isArray(value))throw new MeshError("INVALID_ARGUMENT");
    const v=value as Record<string,Json>;
    if(typeof v.task_id!=="string"||!uuid.test(v.task_id)||typeof v.attempt_id!=="string"||!uuid.test(v.attempt_id)||!validGeneration(v.generation))throw new MeshError("INVALID_ARGUMENT");
    const record=this.records.get(v.task_id);
    if(!record||record.owner!==peer||record.attempt_id!==v.attempt_id||record.generation!==v.generation)throw new MeshError("NOT_FOUND");
    if(!this.mesh.allowed(peer,"tasks."+action+":"+record.type))throw new MeshError("FORBIDDEN");
    if(record.state==="ACCEPTED"&&Date.now()>record.expires){record.state="EXPIRED";this.persist();}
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
    this.persist();
  }
  private async offer(peer:string,value:Json):Promise<Json>{
    if(!value||typeof value!=="object"||Array.isArray(value))throw new MeshError("INVALID_ARGUMENT");
    const v=value as Record<string,Json>,keys=Object.keys(v).filter(k=>k!=="agent_id").sort().join(",");
    if(keys!=="attempt_id,deadline_ms,generation,idempotency_key,lease_ms,payload,task_id,type"||
      typeof v.task_id!=="string"||!uuid.test(v.task_id)||typeof v.attempt_id!=="string"||!uuid.test(v.attempt_id)||!validGeneration(v.generation)||
      !Number.isSafeInteger(v.deadline_ms)||(v.deadline_ms as number)<1||(v.deadline_ms as number)>300000||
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
    if(previous){
      if(previous.owner!==peer||previous.type!==type||previous.digest!==digest||previous.idempotency_key!==v.idempotency_key||
        previous.agent_id!==v.agent_id)throw new MeshError("CONFLICT");
      if(previous.generation===v.generation&&previous.attempt_id===v.attempt_id)
        return {accepted:!["FAILED","EXPIRED","CANCELLED"].includes(previous.state)};
      if(v.generation!==previous.generation+1||v.attempt_id===previous.attempt_id||
        !["FAILED","EXPIRED","CANCELLED"].includes(previous.state)||!worker.idempotent)throw new MeshError("CONFLICT");
      if(previous.runningDone===false)throw new MeshError("BUSY",true);
    }else if(v.generation!==0)throw new MeshError("NOT_FOUND");
    if((!previous&&this.records.size>=128)||[...this.records.values()].filter(r=>r.owner===peer&&!terminal.has(r.state)).length>=32)throw new MeshError("BUSY",true);
    this.records.set(v.task_id,{task_id:v.task_id,attempt_id:v.attempt_id,generation:Number(v.generation),type,payload:v.payload,owner:peer,digest,
      idempotency_key:v.idempotency_key,state:"ACCEPTED",progress:0,expires:Date.now()+Number(v.deadline_ms),
      leaseExpires:Date.now()+Number(v.lease_ms),lease_ms:Number(v.lease_ms),...(v.agent_id?{agent_id:String(v.agent_id)}:{})});
    this.idempotency.set(key,{taskId:v.task_id,digest});
    try{this.persist();}catch(error){if(previous)this.records.set(v.task_id,previous);else{this.records.delete(v.task_id);this.idempotency.delete(key);}throw error;}
    return {accepted:true};
  }
  private async run(record:RecordState,worker:Worker){
    const controller=record.controller!,remaining=Math.max(1,record.expires-Date.now());
    let sending=false;
    const heartbeat=setInterval(async()=>{
      if(sending||record.state!=="RUNNING"||Date.now()>=record.leaseExpires)return;
      sending=true;
      try{
        const response=await this.mesh.invoke(record.owner,"googly-23.tasks.heartbeat",
          {task_id:record.task_id,attempt_id:record.attempt_id,generation:record.generation,progress:record.progress},undefined,2000) as {renewed?:boolean;lease_ms?:number};
        if(response?.renewed===true&&Number.isSafeInteger(response.lease_ms)&&response.lease_ms!>=1&&response.lease_ms!<=30000&&
          record.state==="RUNNING"&&Date.now()<record.leaseExpires)
          record.leaseExpires=Math.min(record.expires,Date.now()+response.lease_ms!);
      }catch{}finally{sending=false;}
    },Math.max(100,Math.min(10000,record.lease_ms/3)));
    const timer=setInterval(()=>{
      if(record.state!=="RUNNING")return;
      if(Date.now()>=Math.min(record.expires,record.leaseExpires)){
        record.state="EXPIRED";record.error=Date.now()>=record.expires?"TIMEOUT":"LEASE_EXPIRED";
        this.persist();controller.abort();
      }
    },Math.min(250,remaining,Math.max(1,record.lease_ms)));
    try {
      if(!this.mesh.allowed(record.owner,"tasks.submit:"+record.type))throw new MeshError("FORBIDDEN");
      const result=await worker.handler(record.payload,{signal:controller.signal,leaseValid:()=>record.state==="RUNNING"&&Date.now()<record.leaseExpires,reportProgress:value=>{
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
    }finally{
      clearTimeout(timer);clearInterval(heartbeat);this.active--;this.persist();
      if(terminal.has(record.state)){
        const callback={task_id:record.task_id,attempt_id:record.attempt_id,generation:record.generation,state:record.state,
          progress:record.progress,...(record.result!==undefined?{result:record.result}:{}),...(record.error?{error:record.error}:{})};
        try{await this.mesh.invoke(record.owner,"googly-23.tasks.complete",callback,undefined,2000);}catch{}
      }
    }
  }
  private async start(peer:string,value:Json):Promise<Json>{
    if(!value||typeof value!=="object"||Array.isArray(value)||Object.keys(value).sort().join(",")!=="attempt_id,generation,task_id")throw new MeshError("INVALID_ARGUMENT");
    const record=this.getRecord(peer,value,"submit");
    if(record.state==="ACCEPTED"){
      if(Date.now()>record.expires){record.state="EXPIRED";this.persist();throw new MeshError("TIMEOUT");}
      if(this.active>=4)throw new MeshError("BUSY",true);
      record.state="RUNNING";this.persist();record.controller=new AbortController();this.active++;
      record.runningDone=false;
      void this.run(record,this.workers.get(record.type)!).then(()=>{record.runningDone=true;},()=>{record.runningDone=true;});
    }
    return {started:record.state==="RUNNING"||record.state==="COMPLETED"};
  }
  private async status(peer:string,value:Json):Promise<Json>{
    if(!value||typeof value!=="object"||Array.isArray(value)||Object.keys(value).sort().join(",")!=="attempt_id,generation,task_id")throw new MeshError("INVALID_ARGUMENT");
    const r=this.getRecord(peer,value,"status");
    if(r.state==="RUNNING"&&Date.now()<r.leaseExpires)r.leaseExpires=Math.min(r.expires,Date.now()+r.lease_ms);
    return {state:r.state,progress:r.progress,...(r.result!==undefined?{result:r.result}:{}),...(r.error?{error:r.error}:{})};
  }
  private async snapshot(peer:string,value:Json):Promise<Json>{
    if(!value||typeof value!=="object"||Array.isArray(value)||Object.keys(value).sort().join(",")!=="attempt_id,generation,task_id")throw new MeshError("INVALID_ARGUMENT");
    const r=this.getRecord(peer,value,"status");
    return {state:r.state,progress:r.progress,...(r.result!==undefined?{result:r.result}:{}),...(r.error?{error:r.error}:{})};
  }
  private async cancel(peer:string,value:Json):Promise<Json>{
    if(!value||typeof value!=="object"||Array.isArray(value)||Object.keys(value).sort().join(",")!=="attempt_id,generation,reason,task_id"||
      typeof (value as Record<string,Json>).reason!=="string"||((value as Record<string,Json>).reason as string).length>128)throw new MeshError("INVALID_ARGUMENT");
    const r=this.getRecord(peer,value,"cancel");
    if(!terminal.has(r.state)){r.state="CANCELLED";this.persist();r.controller?.abort();}
    return {accepted:true};
  }
  async submit(peer:string,type:string,payload:Json,options:{endpoint?:{host:string;port:number};deadlineMs?:number;leaseMs?:number;agentId?:string;idempotencyKey?:string}={}){
    if(typeof type!=="string"||!taskType.test(type))throw new MeshError("INVALID_ARGUMENT");
    const ids={task_id:randomUUID(),attempt_id:randomUUID(),generation:0 as const};
    const deadline=options.deadlineMs??10000;
    const lease=options.leaseMs??30000;
    if(!Number.isSafeInteger(deadline)||deadline<1||deadline>300000||!Number.isSafeInteger(lease)||lease<1||lease>30000)throw new MeshError("INVALID_ARGUMENT");
    const key=options.idempotencyKey??ids.task_id;
    if(typeof key!=="string"||key.length<1||key.length>128)throw new MeshError("INVALID_ARGUMENT");
    let digest:string;
    try{const encoded=canonicalJson(payload);if(encoded.length>65536)throw new MeshError("RESOURCE_EXHAUSTED");
      digest=createHash("sha256").update(encoded).digest("hex");}
    catch(error){if(error instanceof MeshError)throw error;throw new MeshError("INVALID_ARGUMENT");}
    const offer={...ids,type,payload,deadline_ms:deadline,lease_ms:Math.min(deadline,lease),idempotency_key:key,
      ...(options.agentId?{agent_id:options.agentId}:{})};
    if(this.ownerRecords.size>=128)for(const [key,record] of this.ownerRecords)
      if(terminal.has(record.state)&&Date.now()-record.updated>3600000)this.ownerRecords.delete(key);
    if(this.ownerRecords.size>=128)throw new MeshError("RESOURCE_EXHAUSTED");
    this.ownerRecords.set(ids.task_id,{...ids,peer,type,state:"CREATED",updated:Date.now(),lease_ms:offer.lease_ms,
      deadline_at:Date.now()+deadline,digest,idempotency_key:key,...(options.agentId?{agent_id:options.agentId}:{})});
    try{
      this.persist();
      const accepted=await this.mesh.invoke(peer,"googly-23.tasks.offer",offer as Json,options.endpoint);
      if(!accepted||typeof accepted!=="object"||Array.isArray(accepted)||(accepted as Record<string,Json>).accepted!==true)throw new MeshError("INVALID_FRAME");
      this.updateOwner(ids.task_id,{state:"ACCEPTED"});
      const started=await this.mesh.invoke(peer,"googly-23.tasks.start",ids,options.endpoint);
      if(!started||typeof started!=="object"||Array.isArray(started)||(started as Record<string,Json>).started!==true)throw new MeshError("INVALID_FRAME");
      this.updateOwner(ids.task_id,{state:"RUNNING"});
    }catch(error){this.updateOwner(ids.task_id,{state:"FAILED",error:"RECOVERY_UNCERTAIN"});throw error;}
    return new TaskHandle(this,peer,options.endpoint,ids);
  }
  async retry(taskId:string,payload:Json,options:{endpoint?:{host:string;port:number};deadlineMs?:number;leaseMs?:number;allowAmbiguous?:boolean}={}){
    const record=this.ownerRecords.get(taskId);
    if(!record)throw new MeshError("NOT_FOUND");
    if(!["FAILED","CANCELLED","EXPIRED"].includes(record.state)||record.generation>=2||
      (record.error==="RECOVERY_UNCERTAIN"&&options.allowAmbiguous!==true))throw new MeshError("CONFLICT");
    const deadline=options.deadlineMs??10000,lease=options.leaseMs??30000;
    if(!Number.isSafeInteger(deadline)||deadline<1||deadline>300000||!Number.isSafeInteger(lease)||lease<1||lease>30000)
      throw new MeshError("INVALID_ARGUMENT");
    let digest:string;
    try{const encoded=canonicalJson(payload);if(encoded.length>65536)throw new MeshError("RESOURCE_EXHAUSTED");
      digest=createHash("sha256").update(encoded).digest("hex");}
    catch(error){if(error instanceof MeshError)throw error;throw new MeshError("INVALID_ARGUMENT");}
    if(digest!==record.digest||!record.idempotency_key)throw new MeshError("CONFLICT");
    const ids={task_id:taskId,attempt_id:randomUUID(),generation:record.generation+1};
    const offer={...ids,type:record.type,payload,deadline_ms:deadline,lease_ms:Math.min(deadline,lease),
      idempotency_key:record.idempotency_key,...(record.agent_id?{agent_id:record.agent_id}:{})};
    const replacement:OwnerRecord={...record,...ids,state:"CREATED",updated:Date.now(),lease_ms:offer.lease_ms,
      deadline_at:Date.now()+deadline};
    delete replacement.result;delete replacement.error;delete replacement.progress;
    this.ownerRecords.set(taskId,replacement);
    try{this.persist();}catch(error){this.ownerRecords.set(taskId,record);throw error;}
    let accepted:Json;
    try{accepted=await this.mesh.invoke(record.peer,"googly-23.tasks.offer",offer as Json,options.endpoint);}
    catch(error){
      if(error instanceof MeshError&&["CONFLICT","FORBIDDEN","NOT_FOUND","INVALID_ARGUMENT","BUSY"].includes(error.code)){
        this.ownerRecords.set(taskId,record);this.persist();
      }else this.updateOwner(taskId,{state:"FAILED",error:"RECOVERY_UNCERTAIN"});
      throw error;
    }
    try{
      if(!accepted||typeof accepted!=="object"||Array.isArray(accepted)||(accepted as Record<string,Json>).accepted!==true)throw new MeshError("INVALID_FRAME");
      this.updateOwner(taskId,{state:"ACCEPTED"});
      const started=await this.mesh.invoke(record.peer,"googly-23.tasks.start",ids,options.endpoint);
      if(!started||typeof started!=="object"||Array.isArray(started)||(started as Record<string,Json>).started!==true)throw new MeshError("INVALID_FRAME");
      this.updateOwner(taskId,{state:"RUNNING"});
    }catch(error){this.updateOwner(taskId,{state:"FAILED",error:"RECOVERY_UNCERTAIN"});throw error;}
    return new TaskHandle(this,record.peer,options.endpoint,ids);
  }
}
