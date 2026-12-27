import * as tls from "node:tls";
import { constants as cryptoConstants, randomInt } from "node:crypto";
import { isIP } from "node:net";
import { Discovery } from "./discovery.js";
import { SourceRateLimiter } from "./admission.js";
import { buildManifest, canonicalJson, MAX_MANIFEST_BYTES, manifestDigest, validateManifest, type FileManifest } from "./files.js";
import { configureInbox as prepareInbox, prepare as prepareFile, storeChunk, commit as commitFile, sourceChunk, inboxName, transferId } from "./file_transfer.js";
import { createHash, randomUUID, X509Certificate } from "node:crypto";
import { Identity, digest, type Invitation } from "./identity.js";
import { decode, encode, MAX, type Frame } from "./wire.js";
export { buildManifest, canonicalJson, manifestDigest, validateManifest, validatePath, CHUNK_SIZE } from "./files.js";
export type { FileManifest, FileEntry, DirectoryEntry } from "./files.js";
export type { Invitation } from "./identity.js";
export type Json = null|boolean|number|string|Json[]|{[key:string]:Json};
export interface RequestContext {requestId:string;signal:AbortSignal}
export interface Capability {name:string;version:string;description?:string;input_schema?:Record<string,Json>;output_schema?:Record<string,Json>;streaming:boolean;metadata?:Record<string,Json>;available:boolean}
export class MeshError extends Error {constructor(public code:string,public retryable=false,public requestId?:string){super(code);}}
const errorCodes=new Set("INVALID_ARGUMENT INVALID_FRAME UNSUPPORTED_VERSION UNSUPPORTED_OPERATION UNAUTHENTICATED FORBIDDEN NOT_FOUND TIMEOUT CANCELLED BUSY RESOURCE_EXHAUSTED CONFLICT INTEGRITY_FAILED UNAVAILABLE INTERNAL".split(" "));
function remoteError(reply:Frame):MeshError {
  const b=reply.body;
  if(Object.keys(b).sort().join(",")!=="code,message,retryable" || !errorCodes.has(b.code) ||
     typeof b.message!=="string" || b.message.length>512 || typeof b.retryable!=="boolean")throw new MeshError("INVALID_FRAME");
  return new MeshError(b.code,b.retryable,reply.reply_to);
}
const topicName=/^[a-z0-9_-]+(?:\.[a-z0-9_-]+)*$/;
const eventId=/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
function validateCapability(value:Capability):Capability {
  if(!value || typeof value!=="object" || Array.isArray(value) ||
    Object.keys(value).some(k=>!["name","version","description","input_schema","output_schema","streaming","metadata","available"].includes(k)) ||
    typeof value.name!=="string" || value.name.length<1 || value.name.length>128 || !topicName.test(value.name) ||
    typeof value.version!=="string" || value.version.length<1 || value.version.length>64 || !/^[\x00-\x7f]+$/.test(value.version) ||
    typeof value.streaming!=="boolean" || typeof value.available!=="boolean" ||
    (value.description!==undefined && (typeof value.description!=="string" || value.description.length>512)))throw new MeshError("INVALID_ARGUMENT");
  for(const key of ["input_schema","output_schema","metadata"] as const){
    const item=value[key];
    if(item!==undefined && (!item || typeof item!=="object" || Array.isArray(item)))throw new MeshError("INVALID_ARGUMENT");
  }
  try {
    if(value.metadata && Buffer.byteLength(JSON.stringify(value.metadata))>16384)throw new MeshError("INVALID_ARGUMENT");
    encode(frame("CAP_RESULT",{items:[value]}));
  } catch {throw new MeshError("INVALID_ARGUMENT");}
  return value;
}
function frame(type:string,body:Record<string,any>,extra:Partial<Frame>={}):Frame {
  return {v:1,id:randomUUID(),type,body,...extra};
}
function payload(v:Json|Uint8Array) {
  return v instanceof Uint8Array ? {kind:"binary",data:Buffer.from(v).toString("base64")} : {kind:"json",data:v};
}
const digestBytes=(data:Uint8Array)=>createHash("sha256").update(data).digest("hex");
function unpack(b:Record<string,any>):Json|Uint8Array {
  if(b.kind==="binary" && typeof b.data==="string") {
    const v=Buffer.from(b.data,"base64"); if(v.length>65536 || v.toString("base64")!==b.data) throw Error("base64"); return v;
  }
  if(b.kind!=="json" || !Object.hasOwn(b,"data")) throw Error("payload");
  return b.data;
}
class Reader {
  private it:AsyncIterator<Buffer>;
  private buf=Buffer.alloc(0);
  lastSize=0;
  constructor(socket:tls.TLSSocket){this.it=socket[Symbol.asyncIterator]();}
  async read():Promise<Frame>{
    while(this.buf.length<4 || this.buf.length<4+this.buf.readUInt32BE(0)) {
      if(this.buf.length>=4 && (this.buf.readUInt32BE(0)<1 || this.buf.readUInt32BE(0)>MAX)) throw Error("length");
      const n=await this.it.next(); if(n.done) throw Error("EOF");
      this.buf=Buffer.concat([this.buf,n.value]);
      if(this.buf.length>MAX+4+65536) throw Error("buffer");
    }
    const n=this.buf.readUInt32BE(0)+4;
    this.lastSize=n-4;
    const out=decode(this.buf.subarray(0,n)); this.buf=this.buf.subarray(n); return out;
  }
}
function write(s:tls.TLSSocket,f:Frame):Promise<void>{
  return new Promise((resolve,reject)=>s.write(encode(f),e=>e?reject(e):resolve()));
}
export class EventSubscription implements AsyncIterableIterator<{peer:string;topic:string;event_id:string;data:Json}> {
  private reading=false;
  private closed=false;
  constructor(private mesh:Mesh,private peer:string,private topic:string,private socket:tls.TLSSocket,private reader:Reader){}
  [Symbol.asyncIterator](){return this;}
  async next():Promise<IteratorResult<{peer:string;topic:string;event_id:string;data:Json}>>{
    if(this.socket.destroyed) return {done:true,value:undefined};
    let event:Frame;
    this.reading=true;
    try {event=await this.reader.read();} catch(error) {
      await this.close();
      if(error instanceof Error && error.message==="EOF")return {done:true,value:undefined};
      throw new MeshError("INVALID_FRAME");
    } finally {this.reading=false;}
    if(event.type!=="EVENT" || Object.keys(event.body).sort().join(",")!=="data,event_id,topic" ||
       event.body.topic!==this.topic || typeof event.body.event_id!=="string" || !eventId.test(event.body.event_id)) {
      await this.close();throw new MeshError("INVALID_FRAME");
    }
    if(!this.mesh.allowed(this.peer,"event.receive:"+this.topic)){
      await this.close();throw new MeshError("FORBIDDEN");
    }
    return {done:false,value:{peer:this.peer,...event.body} as {peer:string;topic:string;event_id:string;data:Json}};
  }
  async close(){
    if(this.closed)return;
    this.closed=true;
    try {
      if(!this.socket.destroyed && !this.reading){
        const request=frame("UNSUBSCRIBE",{topic:this.topic});
        await new Promise<void>((resolve,reject)=>{
          const timer=setTimeout(()=>reject(Error("timeout")),2000);
          (async()=>{
            await write(this.socket,request);
            for(;;){
              const reply=await this.reader.read();
              if(reply.reply_to===request.id || reply.type!=="EVENT")break;
            }
          })().then(()=>{clearTimeout(timer);resolve();},error=>{clearTimeout(timer);reject(error);});
        });
      }
    } catch {} finally {this.socket.destroy();}
  }
  async return():Promise<IteratorResult<{peer:string;topic:string;event_id:string;data:Json}>>{
    await this.close();return {done:true,value:undefined};
  }
}
export class SessionEventSubscription implements AsyncIterableIterator<{peer:string;topic:string;event_id:string;data:Json}> {
  private queue:Array<{peer:string;topic:string;event_id:string;data:Json}>=[];
  private waiter?:{resolve:(value:IteratorResult<{peer:string;topic:string;event_id:string;data:Json}>)=>void};
  private closed=false;
  constructor(private mesh:Mesh,private session:MessageSession,private peer:string,public topic:string){}
  [Symbol.asyncIterator](){return this;}
  feed(event:Frame){
    const body=event.body;
    if(Object.keys(body).sort().join(",")!=="data,event_id,topic"||body.topic!==this.topic||typeof body.event_id!=="string"||!eventId.test(body.event_id))throw new MeshError("INVALID_FRAME");
    if(!this.mesh.allowed(this.peer,"event.receive:"+this.topic))throw new MeshError("FORBIDDEN");
    if(this.closed)return;
    const value={peer:this.peer,topic:this.topic,event_id:body.event_id,data:body.data as Json};
    if(this.waiter){const waiter=this.waiter;this.waiter=undefined;waiter.resolve({done:false,value});}
    else{if(this.queue.length>=32)throw new MeshError("RESOURCE_EXHAUSTED");this.queue.push(value);}
  }
  stop(){
    if(this.closed)return;
    this.closed=true;
    if(this.waiter){this.waiter.resolve({done:true,value:undefined});this.waiter=undefined;}
  }
  next():Promise<IteratorResult<{peer:string;topic:string;event_id:string;data:Json}>>{
    if(this.queue.length)return Promise.resolve({done:false,value:this.queue.shift()!});
    if(this.closed)return Promise.resolve({done:true,value:undefined});
    if(this.waiter)throw new MeshError("CONFLICT");
    return new Promise(resolve=>{this.waiter={resolve};});
  }
  async close(){
    if(this.closed)return;
    try{if(!this.session.isClosed)await this.session.unsubscribe(this.topic);}
    finally{this.session.forgetSubscription(this.topic,this);this.stop();}
  }
  async return(){await this.close();return {done:true,value:undefined} as IteratorResult<{peer:string;topic:string;event_id:string;data:Json}>;}
}
export class MessageSession {
  private closedResolve!:()=>void;
  readonly whenClosed=new Promise<void>(resolve=>{this.closedResolve=resolve;});
  private tail:Promise<void>=Promise.resolve();
  private pending=new Map<string,{resolve:(reply:Frame)=>void;reject:(error:Error)=>void}>();
  private streams=new Map<string,SessionRpcStream>();
  private subscriptions=new Map<string,SessionEventSubscription>();
  private queued=0;
  private closed=false;
  private heartbeat:ReturnType<typeof setInterval>;
  constructor(private mesh:Mesh,public peer:string,private socket:tls.TLSSocket,private reader:Reader){
    this.heartbeat=setInterval(()=>{void this.ping().catch(()=>this.abort());},15000);
    this.heartbeat.unref();
    socket.once("close",()=>this.abort());
    void this.readReplies();
  }
  get isClosed(){return this.closed;}
  private async readReplies(){
    try{
      while(!this.closed){
        const reply=await this.reader.read();
        if(reply.type==="EVENT"&&!reply.reply_to){
          const subscription=this.subscriptions.get(reply.body.topic);
          if(!subscription)throw new MeshError("INVALID_FRAME");
          subscription.feed(reply);continue;
        }
        if(reply.type==="STREAM_DATA"||reply.type==="STREAM_END"){
          const stream=reply.stream?this.streams.get(reply.stream):undefined;
          if(!stream)throw new MeshError("INVALID_FRAME");
          stream.feed(reply,this.reader.lastSize);continue;
        }
        const pending=reply.reply_to?this.pending.get(reply.reply_to):undefined;
        if(!pending)throw new MeshError("INVALID_FRAME");
        this.pending.delete(reply.reply_to!);pending.resolve(reply);
      }
    }catch{this.abort();}
  }
  private async roundtrip(request:Frame,expected:string,timeoutMs:number):Promise<Frame>{
    if(this.closed||this.socket.destroyed||!this.mesh.allowedPeer(this.peer))throw new MeshError("UNAVAILABLE");
    if(this.queued>=32)throw new MeshError("BUSY",true);
    this.queued++;
    const started=Date.now();
    let release!:()=>void;
    const previous=this.tail;
    this.tail=new Promise<void>(resolve=>{release=resolve;});
    let timer:ReturnType<typeof setTimeout>|undefined;
    let response:Promise<Frame>;
    try {
      await previous;
      if(this.closed)throw new MeshError("UNAVAILABLE");
      if(Date.now()-started>=timeoutMs)throw new MeshError("TIMEOUT");
      response=new Promise<Frame>((resolve,reject)=>this.pending.set(request.id,{resolve,reject}));
      void response.catch(()=>{});
      await write(this.socket,request);
      release();
      const reply=await Promise.race([
        response,
        new Promise<never>((_resolve,reject)=>{timer=setTimeout(()=>reject(new MeshError("TIMEOUT")),Math.max(1,timeoutMs-(Date.now()-started)));})
      ]);
      if(reply.type==="ERROR")throw remoteError(reply);
      if(reply.type!==expected)throw new MeshError("INVALID_FRAME");
      return reply;
    } catch(error){
      if(!(error instanceof MeshError && ["FORBIDDEN","BUSY"].includes(error.code)))this.abort();
      throw error;
    } finally {if(timer)clearTimeout(timer);this.pending.delete(request.id);this.queued--;release();}
  }
  async ping(timeoutMs=10000){
    const nonce=randomUUID();
    const response=await this.roundtrip(frame("PING",{nonce}),"PONG",timeoutMs);
    if(response.body.nonce!==nonce || Object.keys(response.body).join(",")!=="nonce"){
      this.abort();throw new MeshError("INVALID_FRAME");
    }
  }
  async send(value:Json|Uint8Array,opts:{ack?:boolean;timeoutMs?:number}={}){
    if(opts.ack===false)throw new MeshError("INVALID_ARGUMENT");
    const response=await this.roundtrip(frame("MESSAGE",{...payload(value),ack:true}),"ACK",opts.timeoutMs??10000);
    if(!["accepted","duplicate"].includes(response.body.status)){
      this.abort();throw new MeshError("INVALID_FRAME");
    }
    return response.body as {status:"accepted"|"duplicate"};
  }
  async invoke(method:string,params:Json,timeoutMs=10000):Promise<Json>{
    const reply=await this.roundtrip(frame("RPC_REQUEST",{method,params,timeout_ms:timeoutMs,streaming:false}),"RPC_RESULT",timeoutMs);
    if(Object.keys(reply.body).join(",")!=="value"){this.abort();throw new MeshError("INVALID_FRAME");}
    return reply.body.value;
  }
  async invokeStream(method:string,params:Json,timeoutMs=10000):Promise<SessionRpcStream>{
    if(this.streams.size>=4)throw new MeshError("BUSY",true);
    const request=frame("RPC_REQUEST",{method,params,timeout_ms:timeoutMs,streaming:true});
    const reply=await this.roundtrip(request,"STREAM_OPEN",timeoutMs);
    if(Object.keys(reply.body).join(",")!=="kind"||reply.body.kind!=="json"||!reply.stream||reply.seq!==undefined||this.streams.has(reply.stream)){
      this.abort();throw new MeshError("INVALID_FRAME");
    }
    const stream=new SessionRpcStream(this,request.id,reply.stream,timeoutMs);
    this.streams.set(reply.stream,stream);
    try{await this.sendStreamCredit(reply.stream,262144);return stream;}
    catch(error){this.streams.delete(reply.stream);this.abort();throw error;}
  }
  sendStreamCredit(streamId:string,bytes:number){return write(this.socket,frame("STREAM_CREDIT",{bytes},{stream:streamId}));}
  async cancelStream(requestId:string){
    const reply=await this.roundtrip(frame("CANCEL",{target:requestId}),"ACK",2000);
    if(Object.keys(reply.body).join(",")!=="status"||reply.body.status!=="accepted")this.abort();
  }
  forgetStream(streamId:string){this.streams.delete(streamId);}
  async request(value:Json|Uint8Array,timeoutMs=10000){
    const reply=await this.roundtrip(frame("REQUEST",{...payload(value),timeout_ms:timeoutMs}),"RESPONSE",timeoutMs);
    return unpack(reply.body);
  }
  capabilities(filter?:string,timeoutMs=10000){
    return this.roundtrip(frame("CAP_LIST",filter===undefined?{}:{filter}),"CAP_RESULT",timeoutMs);
  }
  async subscribe(topic:string,timeoutMs=10000){
    if(this.subscriptions.has(topic)||this.subscriptions.size>=32)throw new MeshError("BUSY",true);
    const subscription=new SessionEventSubscription(this.mesh,this,this.peer,topic);
    this.subscriptions.set(topic,subscription);
    try{
      const reply=await this.roundtrip(frame("SUBSCRIBE",{topic}),"ACK",timeoutMs);
      if(Object.keys(reply.body).join(",")!=="status"||reply.body.status!=="accepted")throw new MeshError("INVALID_FRAME");
      return subscription;
    }catch(error){this.subscriptions.delete(topic);subscription.stop();throw error;}
  }
  async unsubscribe(topic:string){
    const reply=await this.roundtrip(frame("UNSUBSCRIBE",{topic}),"ACK",2000);
    if(Object.keys(reply.body).join(",")!=="status"||reply.body.status!=="accepted")throw new MeshError("INVALID_FRAME");
  }
  forgetSubscription(topic:string,subscription:SessionEventSubscription){
    if(this.subscriptions.get(topic)===subscription)this.subscriptions.delete(topic);
  }
  abort(){
    if(this.closed)return;
    this.closed=true;clearInterval(this.heartbeat);
    this.closedResolve();
    this.mesh.forgetSession(this.peer,this);
    for(const pending of this.pending.values())pending.reject(new MeshError("UNAVAILABLE"));
    this.pending.clear();
    for(const subscription of this.subscriptions.values())subscription.stop();
    this.subscriptions.clear();
    for(const stream of this.streams.values())stream.fail(new MeshError("UNAVAILABLE"));
    this.streams.clear();
    this.socket.destroy();
  }
  async close(){
    if(this.closed)return;
    try {
      let timer:ReturnType<typeof setTimeout>|undefined;
      try {await Promise.race([
        (async()=>{await this.tail;await write(this.socket,frame("CLOSE",{reason:"local close"}));})(),
        new Promise<never>((_resolve,reject)=>{timer=setTimeout(()=>reject(Error("timeout")),2000);})
      ]);} finally {if(timer)clearTimeout(timer);}
    } catch {} finally {this.abort();}
  }
}
export class MaintainedSession {
  private stopped=false;
  private stopping=new AbortController();
  private ready=false;
  private failure?:Error;
  private waiters=new Set<{resolve:(session:MessageSession)=>void;reject:(error:Error)=>void}>();
  private task:Promise<void>;
  constructor(private mesh:Mesh,private peer:string,private topics:string[],
    private onEvent:((event:{peer:string;topic:string;event_id:string;data:Json})=>void|Promise<void>)|undefined,
    private endpoint?:{host:string;port:number}){
    this.task=this.run();
  }
  waitReady(timeoutMs=10000):Promise<MessageSession>{
    const session=this.mesh.currentSession(this.peer);
    if(this.ready&&session)return Promise.resolve(session);
    if(this.stopped)return Promise.reject(this.failure??new MeshError("UNAVAILABLE"));
    return new Promise((resolve,reject)=>{
      const waiter={resolve:(session:MessageSession)=>{clearTimeout(timer);this.waiters.delete(waiter);resolve(session);},
        reject:(error:Error)=>{clearTimeout(timer);this.waiters.delete(waiter);reject(error);}};
      const timer=setTimeout(()=>waiter.reject(new MeshError("TIMEOUT")),timeoutMs);
      this.waiters.add(waiter);
    });
  }
  async close(){
    this.stopped=true;
    this.stopping.abort();
    for(const waiter of this.waiters)waiter.reject(new MeshError("UNAVAILABLE"));
    this.waiters.clear();
    await this.mesh.currentSession(this.peer)?.close();
    await this.task;
  }
  private attempt(reconnect:boolean):Promise<MessageSession|undefined>{
    const pending=reconnect?this.mesh.reconnect(this.peer,this.endpoint,10000):
      this.mesh.connect(this.peer,this.endpoint);
    return new Promise((resolve,reject)=>{
      const onStop=()=>{void pending.then(session=>session.close(),()=>{});resolve(undefined);};
      if(this.stopping.signal.aborted){onStop();return;}
      this.stopping.signal.addEventListener("abort",onStop,{once:true});
      void pending.then(session=>{
        this.stopping.signal.removeEventListener("abort",onStop);resolve(session);
      },error=>{
        this.stopping.signal.removeEventListener("abort",onStop);reject(error);
      });
    });
  }
  private pause(ms:number):Promise<void>{
    return new Promise(resolve=>{
      if(this.stopping.signal.aborted){resolve();return;}
      const onStop=()=>{clearTimeout(timer);resolve();};
      const timer=setTimeout(()=>{
        this.stopping.signal.removeEventListener("abort",onStop);resolve();
      },ms);
      this.stopping.signal.addEventListener("abort",onStop,{once:true});
    });
  }
  private async pump(subscription:SessionEventSubscription){
    for await(const event of subscription){await this.onEvent?.(event);}
  }
  private async run(){
    let reconnect=false;
    let failures=0;
    try{
      while(!this.stopped&&!this.mesh.isClosed()){
        const subscriptions:SessionEventSubscription[]=[];
        let failed=false;
        try{
          const session=await this.attempt(reconnect);
          if(!session)break;
          reconnect=true;
          failures=0;
          if(this.stopped){await session.close();break;}
          for(const topic of this.topics)subscriptions.push(await session.subscribe(topic));
          for(const sub of subscriptions)void this.pump(sub).catch(error=>{
            this.failure=error;this.stopped=true;session.abort();
          });
          this.ready=true;
          for(const waiter of this.waiters)waiter.resolve(session);
          this.waiters.clear();
          await session.whenClosed;
          this.ready=false;
        }catch(error){
          this.ready=false;
          const code=(error as MeshError)?.code;
          if(!["UNAVAILABLE","TIMEOUT","ECONNREFUSED","ECONNRESET","ETIMEDOUT","EHOSTUNREACH","ENETUNREACH"].includes(code??"")){
            this.failure=error as Error;break;
          }
          failed=true;
        }finally{
          await Promise.all(subscriptions.map(sub=>sub.close().catch(()=>{})));
        }
        if(!this.stopped&&!this.mesh.isClosed()){
          if(failed)failures++;
          const base=failed?Math.min(10000,250*2**Math.min(Math.max(0,failures-1),6)):250;
          await this.pause(base*(.75+randomInt(501)/1000));
        }
      }
    }finally{
      this.stopped=true;
      if(this.failure)await this.mesh.currentSession(this.peer)?.close();
      for(const waiter of this.waiters)waiter.reject(this.failure??new MeshError("UNAVAILABLE"));
      this.waiters.clear();
      this.mesh.forgetMaintenance(this.peer,this);
    }
  }
}
export class SessionRpcStream implements AsyncIterableIterator<Json> {
  private seq=0;
  private lastSize=0;
  private closed=false;
  private reading=false;
  private failure?:Error;
  private queued?:{frame:Frame;size:number};
  private wake?:{resolve:(item:{frame:Frame;size:number})=>void;reject:(error:Error)=>void};
  constructor(private session:MessageSession,private requestId:string,private streamId:string,private timeoutMs:number){}
  [Symbol.asyncIterator](){return this;}
  feed(frame:Frame,size:number){
    if(this.closed||frame.seq!==this.seq||frame.reply_to!==undefined||this.queued)throw new MeshError("INVALID_FRAME");
    if(frame.type==="STREAM_DATA"){
      if(Object.keys(frame.body).join(",")!=="data"||size>65536)throw new MeshError("INVALID_FRAME");
      this.seq++;
    }else if(frame.type==="STREAM_END"){
      if(!(Object.keys(frame.body).join(",")==="status"&&frame.body.status==="ok")&&
         !(Object.keys(frame.body).sort().join(",")==="error,status"&&frame.body.status==="error"))throw new MeshError("INVALID_FRAME");
      if(frame.body.status==="error")remoteError({body:frame.body.error} as Frame);
    }else throw new MeshError("INVALID_FRAME");
    const item={frame,size};
    if(this.wake){const wake=this.wake;this.wake=undefined;wake.resolve(item);}else this.queued=item;
  }
  fail(error:Error){
    this.failure=error;this.closed=true;this.queued=undefined;
    if(this.wake){this.wake.reject(error);this.wake=undefined;}
  }
  async next():Promise<IteratorResult<Json>>{
    if(this.failure)throw this.failure;
    if(this.session.isClosed)throw new MeshError("UNAVAILABLE");
    if(this.closed)return {done:true,value:undefined};
    if(this.reading)throw new MeshError("CONFLICT");
    this.reading=true;
    let timer:ReturnType<typeof setTimeout>|undefined;
    try{
      if(this.lastSize){await this.session.sendStreamCredit(this.streamId,this.lastSize);this.lastSize=0;}
      const item=this.queued??await Promise.race([
        new Promise<{frame:Frame;size:number}>((resolve,reject)=>{this.wake={resolve,reject};}),
        new Promise<never>((_resolve,reject)=>{timer=setTimeout(()=>reject(new MeshError("TIMEOUT")),this.timeoutMs);})
      ]);
      this.queued=undefined;
      if(item.frame.type==="STREAM_END"){
        await this.close(false);
        if(item.frame.body.status==="ok")return {done:true,value:undefined};
        throw remoteError({body:item.frame.body.error,reply_to:this.requestId} as Frame);
      }
      this.lastSize=item.size;
      return {done:false,value:item.frame.body.data as Json};
    }catch(error){await this.close();if(this.session.isClosed)throw new MeshError("UNAVAILABLE");throw error;}
    finally{if(timer)clearTimeout(timer);this.reading=false;this.wake=undefined;}
  }
  async close(cancel=true){
    if(this.closed)return;
    this.closed=true;
    if(cancel&&!this.session.isClosed)try{await this.session.cancelStream(this.requestId);}catch{}
    this.session.forgetStream(this.streamId);
    if(this.wake){this.wake.reject(new MeshError("CANCELLED"));this.wake=undefined;}
  }
  async return(){await this.close();return {done:true,value:undefined} as IteratorResult<Json>;}
}

export class RpcStream implements AsyncIterableIterator<Json> {
  private seq=0;
  private lastSize=0;
  private closed=false;
  private reading=false;
  constructor(private mesh:Mesh,private peer:string,private requestId:string,private streamId:string,
    private socket:tls.TLSSocket,private reader:Reader,private timeoutMs:number){}
  [Symbol.asyncIterator](){return this;}
  async next():Promise<IteratorResult<Json>>{
    if(this.closed)return {done:true,value:undefined};
    if(this.reading)throw new MeshError("CONFLICT");
    this.reading=true;
    let timer:ReturnType<typeof setTimeout>|undefined;
    try {
      if(this.lastSize){await write(this.socket,frame("STREAM_CREDIT",{bytes:this.lastSize},{stream:this.streamId}));this.lastSize=0;}
      const incoming=await Promise.race([
        this.reader.read(),
        new Promise<never>((_resolve,reject)=>{timer=setTimeout(()=>reject(new MeshError("TIMEOUT")),this.timeoutMs);})
      ]);
      if(incoming.stream!==this.streamId || incoming.seq!==this.seq || incoming.reply_to!==undefined)throw new MeshError("INVALID_FRAME");
      if(incoming.type==="STREAM_END"){
        if(incoming.body.status==="ok" && Object.keys(incoming.body).length===1){await this.close(false);return {done:true,value:undefined};}
        if(incoming.body.status==="error" && Object.keys(incoming.body).sort().join(",")==="error,status"){
          const error=remoteError({body:incoming.body.error,reply_to:this.requestId} as Frame);
          await this.close(false);throw error;
        }
        throw new MeshError("INVALID_FRAME");
      }
      if(incoming.type!=="STREAM_DATA" || Object.keys(incoming.body).join(",")!=="data" || this.reader.lastSize>262144)throw new MeshError("INVALID_FRAME");
      this.seq++;this.lastSize=this.reader.lastSize;
      return {done:false,value:incoming.body.data as Json};
    } catch(error){await this.close(false);throw error;}
    finally {if(timer)clearTimeout(timer);this.reading=false;}
  }
  async close(cancel=true){
    if(this.closed)return;
    this.closed=true;
    if(cancel && !this.reading && !this.socket.destroyed){
      let timer:ReturnType<typeof setTimeout>|undefined;
      try {await Promise.race([
        (async()=>{await write(this.socket,frame("CANCEL",{target:this.requestId}));await this.reader.read();})(),
        new Promise<never>((_resolve,reject)=>{timer=setTimeout(()=>reject(Error("timeout")),2000);})
      ]);} catch {} finally {if(timer)clearTimeout(timer);}
    }
    this.socket.destroy();this.mesh.forgetSocket(this.socket);
  }
  async return(){await this.close();return {done:true,value:undefined} as IteratorResult<Json>;}
}
export interface FileProgress {transferId:string;stage:"manifest"|"offering"|"transferring"|"committing"|"completed"|"cancelled";verifiedBytes:number;totalBytes:number}
export class FileTransfer {
  private state:FileProgress;
  private cancellation={requested:false};
  private task:Promise<{transfer_id:string;status:"completed";manifest_sha256:string}>;
  constructor(mesh:Mesh,peer:string,root:string,inbox:string,endpoint?:{host:string;port:number},id:string=randomUUID(),timeoutMs=30000){
    this.state={transferId:id,stage:"manifest",verifiedBytes:0,totalBytes:0};
    this.task=mesh.sendFile(peer,root,inbox,endpoint,id,timeoutMs,this.state,this.cancellation);
  }
  progress(){return {...this.state};}
  wait(){return this.task;}
  async cancel(){this.cancellation.requested=true;try{await this.task;}catch(error){if(!(error instanceof MeshError&&error.code==="CANCELLED"))throw error;}}
}
export class Mesh {
  private server?:tls.Server;
  private pendingHandshakes=new Map<string,{raw:import("node:stream").Duplex;timer:NodeJS.Timeout}>();
  private sourceLimiter=new SourceRateLimiter();
  private discovery?:Discovery;
  private endpoints=new Map<string,{host:string;port:number}>();
  private readonly lan:boolean;
  private sockets=new Set<tls.TLSSocket>();
  private inbox:Array<{peer:string;value:Json|Uint8Array}>=[];
  private messageWaiters=new Set<()=>void>();
  private closed=true;
  private seen=new Map<string,number>();
  private handler?: (peer:string,value:Json|Uint8Array,context:RequestContext)=>Promise<Json|Uint8Array>;
  private rpcHandlers=new Map<string,(peer:string,params:Json,context:RequestContext)=>Promise<Json>>();
  private rpcStreamHandlers=new Map<string,(peer:string,params:Json,context:RequestContext)=>AsyncIterable<Json>>();
  private activeHandlers=0;
  private capabilityMap=new Map<string,Capability>();
  private subscriptions=new Map<string,Map<tls.TLSSocket,string>>();
  private sessions=new Map<string,MessageSession>();
  private maintained=new Map<string,MaintainedSession>();
  private connecting=new Map<string,Promise<MessageSession>>();
  private inboundSessions=new Map<string,tls.TLSSocket>();
  private fileInboxes=new Map<string,{root:string;accept:(peer:string,manifest:FileManifest)=>boolean|Promise<boolean>}>();
  private fileActive=new Set<string>();
  private filePrepTail:Promise<void>=Promise.resolve();
  private constructor(private identity:Identity,public host:string,public port:number,lan:boolean){this.lan=lan;}
  static async create(opts:{directory:string;host?:string;port?:number;lan?:boolean}):Promise<Mesh>{
    const host=opts.host??"127.0.0.1";
    if(!opts.lan && !["127.0.0.1","::1"].includes(host)) throw Error("LAN requires opt-in");
    if(opts.lan && (isIP(host)!==4 || !/^(10\.|192\.168\.|172\.(1[6-9]|2[0-9]|3[01])\.|169\.254\.)/.test(host))) throw Error("private IPv4 interface required");
    return new Mesh(await new Identity(opts.directory).init(),host,opts.port??0,opts.lan??false);
  }
  get id(){return this.identity.id;}
  exportInvitation(){return this.identity.invite();}
  async pair(inv:Invitation,opts:{verifiedFingerprint:string;grants?:string[]}){
    const id=await this.identity.pair(inv,opts.verifiedFingerprint,opts.grants);
    this.refresh(); return id;
  }
  async grant(peer:string,grants:string[]){
    this.identity.trust[peer].grants=[...grants]; await this.identity.save();
  }
  async revoke(peer:string){
    delete this.identity.trust[peer]; await this.identity.save();
    for(const s of this.sockets) s.destroy();
    this.refresh();
  }
  async block(peer:string){
    const entry=this.identity.trust[peer];
    if(!entry)throw new MeshError("NOT_FOUND");
    entry.blocked=true;await this.identity.save();
    for(const s of this.sockets)s.destroy();
    this.refresh();
  }
  async untrust(peer:string){await this.revoke(peer);}
  private options() {
    return {key:this.identity.pem,cert:this.identity.cert,ca:Object.values(this.identity.trust).filter(x=>!x.blocked).map(x=>x.certificate_pem),
      secureOptions:cryptoConstants.SSL_OP_NO_TICKET,minVersion:"TLSv1.3" as const,maxVersion:"TLSv1.3" as const,ALPNProtocols:["googly-23/1"],rejectUnauthorized:true};
  }
  private refresh(){this.server?.setSecureContext(this.options());}
  async start(){
    if(this.server) return this;
    const pending=this.pendingHandshakes;
    const socketKey=(socket:{remoteAddress?:string;remotePort?:number;localAddress?:string;localPort?:number})=>
      JSON.stringify([socket.remoteAddress,socket.remotePort,socket.localAddress,socket.localPort]);
    const releasePending=(socket:{remoteAddress?:string;remotePort?:number;localAddress?:string;localPort?:number})=>{
      const key=socketKey(socket),entry=pending.get(key);
      if(entry){clearTimeout(entry.timer);pending.delete(key);}
    };
    const s=tls.createServer({...this.options(),requestCert:true,handshakeTimeout:5000},socket=>{
      releasePending(socket);
      if(this.sockets.size>=32){socket.destroy();return;}
      this.sockets.add(socket); socket.on("error",()=>{}); socket.once("close",()=>this.sockets.delete(socket));
      socket.setTimeout(15000,()=>socket.destroy());
      void this.accept(socket).catch(()=>{}).finally(()=>socket.destroy());
    });
    // Count TCP clients before TLS authentication, including slow handshakes.
    s.maxConnections=32;
    s.on("connection",raw=>{
      const key=socketKey(raw);
      if(!this.sourceLimiter.allow(raw.remoteAddress??"unknown")||pending.size>=8||pending.has(key)){
        raw.destroy();return;
      }
      const timer=setTimeout(()=>{
        if(pending.get(key)?.raw===raw){pending.delete(key);raw.destroy();}
      },5500);
      pending.set(key,{raw,timer});
    });
    s.on("tlsClientError",(_error,socket)=>releasePending(socket));
    await new Promise<void>((resolve,reject)=>{s.once("error",reject);s.listen({port:this.port,host:this.host,backlog:8},()=>{s.removeListener("error",reject);resolve();});});
    this.server=s; this.port=(s.address() as import("node:net").AddressInfo).port;
    this.closed=false;
    if(this.lan){
      try {const discovery=new Discovery(this.id,this.host,this.port);await discovery.start();this.discovery=discovery;}
      catch(error){await this.close();throw error;}
    }
    return this;
  }
  async discover(options:{timeoutMs?:number;trustedOnly?:boolean}={}){
    if(!this.discovery)return [];
    const trusted=options.trustedOnly?new Set(Object.entries(this.identity.trust)
      .filter(([,entry])=>!entry.blocked).map(([id])=>id)):undefined;
    const hints=await this.discovery.discover(options.timeoutMs??1000,trusted);
    return hints.map(hint=>{
      this.endpoints.set(hint.id,{host:hint.host,port:hint.port});
      const entry=this.identity.trust[hint.id];
      return {id:hint.id,host:hint.host,port:hint.port,expires_at:hint.expiresAt,
        trusted:!!entry&&!entry.blocked};
    });
  }
  async close(){
    this.closed=true;
    await Promise.all([...this.maintained.values()].map(handle=>handle.close()));
    this.sourceLimiter.clear();
    for(const entry of this.pendingHandshakes.values()){
      clearTimeout(entry.timer);
      entry.raw.destroy();
    }
    this.pendingHandshakes.clear();
    for(const pending of this.connecting.values())void pending.then(session=>session.abort(),()=>{});
    for(const wake of this.messageWaiters)wake();
    this.messageWaiters.clear();
    this.discovery?.close();this.discovery=undefined;
    await Promise.all([...this.sessions.values()].map(session=>session.close()));
    for(const s of this.sockets) s.destroy();
    const server=this.server; this.server=undefined;
    if(server) await new Promise<void>(resolve=>server.close(()=>resolve()));
    this.subscriptions.clear();
  }
  allowed(peer:string,action:string){const trust=this.identity.trust[peer];return !!trust && !trust.blocked && trust.grants.includes(action);}
  allowedPeer(peer:string){const trust=this.identity.trust[peer];return !!trust && !trust.blocked;}
  forgetSession(peer:string,session:MessageSession){if(this.sessions.get(peer)===session)this.sessions.delete(peer);}
  forgetSocket(socket:tls.TLSSocket){this.sockets.delete(socket);}
  async configureInbox(name:string,root:string,accept:(peer:string,manifest:FileManifest)=>boolean|Promise<boolean>){
    if(typeof accept!=="function")throw new MeshError("INVALID_ARGUMENT");
    this.fileInboxes.set(name,{root:await prepareInbox(name,root,this.fileActive.size===0),accept});
  }
  private peer(s:tls.TLSSocket,expected?:string){
    if(!s.authorized || s.alpnProtocol!=="googly-23/1") throw new MeshError("UNAUTHENTICATED");
    const raw=s.getPeerCertificate().raw;
    if(!raw) throw new MeshError("UNAUTHENTICATED");
    const cert=new X509Certificate(raw);
    const id=digest(cert.publicKey.export({type:"spki",format:"der"}));
    const t=this.identity.trust[id];
    if(!t || t.blocked || digest(raw)!==t.cert_sha256 || expected && expected!==id) throw new MeshError("UNAUTHENTICATED");
    return id;
  }
  private async hello(r:Reader,s:tls.TLSSocket,peer:string){
    const supported={files:1,file_pages:1};
    const h=frame("HELLO",{peer_id:this.id,min_version:1,max_version:1,extensions:supported,max_frame:MAX});
    await write(s,h); const other=await r.read(); const b=other.body;
    if(other.type!=="HELLO" || b.peer_id!==peer || b.min_version!==1 || b.max_version!==1 ||
      !b.extensions || typeof b.extensions!=="object" || Array.isArray(b.extensions) || Object.keys(b.extensions).length>32 ||
      Object.entries(b.extensions).some(([k,v])=>k.length<1||k.length>128||!Number.isSafeInteger(v)||Number(v)<1||Number(v)>255) ||
      !Number.isInteger(b.max_frame) || b.max_frame<65536 || b.max_frame>MAX) throw Error("hello");
    const common=Object.fromEntries(Object.entries(supported).filter(([key,value])=>b.extensions[key]===value));
    await write(s,frame("HELLO_ACK",{version:1,extensions:common,max_frame:b.max_frame},{reply_to:other.id}));
    const ack=await r.read();
    if(ack.type!=="HELLO_ACK" || ack.reply_to!==h.id || ack.body.version!==1 || ack.body.max_frame!==MAX ||
      !ack.body.extensions || JSON.stringify(ack.body.extensions)!==JSON.stringify(common)) throw Error("ack");
    return common;
  }
  async connect(peer:string,endpoint?:{host:string;port:number},timeoutMs=10000):Promise<MessageSession>{
    const existing=this.sessions.get(peer);
    if(existing && !existing.isClosed)return existing;
    if(this.closed||!this.server)throw new MeshError("UNAVAILABLE");
    const pending=this.connecting.get(peer);
    if(pending)return pending;
    const created=this.openSession(peer,endpoint,timeoutMs);
    this.connecting.set(peer,created);
    void created.then(()=>{if(this.connecting.get(peer)===created)this.connecting.delete(peer);},
      ()=>{if(this.connecting.get(peer)===created)this.connecting.delete(peer);});
    return created;
  }
  maintain(peer:string,options:{topics?:string[];onEvent?:(event:{peer:string;topic:string;event_id:string;data:Json})=>void|Promise<void>;endpoint?:{host:string;port:number}}={}):MaintainedSession{
    if(this.closed||!this.allowedPeer(peer))throw new MeshError("UNAUTHENTICATED");
    if(this.maintained.has(peer))throw new MeshError("CONFLICT");
    const topics=options.topics??[];
    if(topics.length>32||new Set(topics).size!==topics.length||topics.some(topic=>typeof topic!=="string"||topic.length>128||!topicName.test(topic)||!this.allowed(peer,"event.receive:"+topic)))throw new MeshError("FORBIDDEN");
    if(topics.length&&typeof options.onEvent!=="function")throw new MeshError("INVALID_ARGUMENT");
    const handle=new MaintainedSession(this,peer,topics,options.onEvent,options.endpoint);
    this.maintained.set(peer,handle);
    return handle;
  }
  isClosed(){return this.closed;}
  currentSession(peer:string){return this.sessions.get(peer);}
  forgetMaintenance(peer:string,handle:MaintainedSession){if(this.maintained.get(peer)===handle)this.maintained.delete(peer);}
  async disconnect(peer:string){
    const pending=this.connecting.get(peer);
    if(pending){try{await pending;}catch{}}
    await this.sessions.get(peer)?.close();
  }
  async reconnect(peer:string,endpoint?:{host:string;port:number},timeoutMs=10000){
    if(!Number.isSafeInteger(timeoutMs)||timeoutMs<1||timeoutMs>120000)throw new MeshError("INVALID_ARGUMENT");
    await this.disconnect(peer);
    const deadline=Date.now()+timeoutMs;
    for(let attempt=0;attempt<5;attempt++){
      const remaining=deadline-Date.now();
      if(remaining<=0)throw new MeshError("TIMEOUT",true);
      try{return await this.connect(peer,endpoint,remaining);}
      catch(error){
        const code=(error as NodeJS.ErrnoException)?.code;
        if(!["ECONNREFUSED","ECONNRESET","ETIMEDOUT","EHOSTUNREACH","ENETUNREACH"].includes(code??"")&&
          !(error instanceof Error&&error.message==="timeout"))throw error;
        if(attempt===4)throw new MeshError("UNAVAILABLE",true);
        const delay=Math.min(10000,250*2**attempt)*(.75+randomInt(501)/1000);
        if(Date.now()+delay>=deadline)throw new MeshError("TIMEOUT",true);
        await new Promise(resolve=>setTimeout(resolve,delay));
      }
    }
    throw new MeshError("UNAVAILABLE",true);
  }
  private async openSession(peer:string,endpoint?:{host:string;port:number},timeoutMs=10000):Promise<MessageSession>{
    if(!this.allowedPeer(peer))throw new MeshError("UNAUTHENTICATED");
    const target=endpoint??this.endpoints.get(peer);if(!target)throw new MeshError("UNAVAILABLE");
    const socket=tls.connect({...this.options(),...target,servername:undefined,checkServerIdentity:()=>undefined});
    this.sockets.add(socket);
    socket.on("error",()=>{});
    socket.once("close",()=>this.sockets.delete(socket));
    const timer=setTimeout(()=>socket.destroy(Error("timeout")),timeoutMs);
    try {
      await new Promise<void>((resolve,reject)=>{socket.once("secureConnect",resolve);socket.once("error",reject);});
      this.peer(socket,peer);const reader=new Reader(socket);await this.hello(reader,socket,peer);
      const nonce=randomUUID(),request=frame("PING",{nonce});
      await write(socket,request);
      const response=await reader.read();
      if(response.reply_to!==request.id || response.type!=="PONG" || response.body.nonce!==nonce)throw new MeshError("INVALID_FRAME");
      const session=new MessageSession(this,peer,socket,reader);
      this.sessions.set(peer,session);
      return session;
    } catch(error){socket.destroy();throw error;} finally {clearTimeout(timer);}
  }
  private async receiveMessage(peer:string,f:Frame,s:tls.TLSSocket):Promise<boolean>{
    if(!this.allowed(peer,"message.receive")){
      await write(s,frame("ERROR",{code:"FORBIDDEN",message:"Operation denied",retryable:false},{reply_to:f.id}));return true;
    }
    const b=f.body;
    if(Object.keys(b).sort().join(",")!=="ack,data,kind" || typeof b.ack!=="boolean" || f.reply_to || f.stream || f.seq!==undefined)throw new MeshError("INVALID_FRAME");
    const value=unpack(b),now=Date.now();
    while(this.seen.size && now-this.seen.values().next().value!>300000)this.seen.delete(this.seen.keys().next().value!);
    const key=peer+f.id,duplicate=this.seen.has(key);
    if(!duplicate){
      if(this.inbox.length>=128){await write(s,frame("ERROR",{code:"BUSY",message:"Inbox full",retryable:true},{reply_to:f.id}));return true;}
      this.inbox.push({peer,value});this.seen.set(key,now);
      for(const wake of this.messageWaiters)wake();this.messageWaiters.clear();
      if([...this.seen.keys()].filter(k=>k.startsWith(peer)).length>4096){
        const oldest=[...this.seen.keys()].find(k=>k.startsWith(peer));if(oldest)this.seen.delete(oldest);
      }
      if(this.seen.size>32768)this.seen.delete(this.seen.keys().next().value!);
    }
    if(b.ack)await write(s,frame("ACK",{status:duplicate?"duplicate":"accepted"},{reply_to:f.id}));
    return true;
  }
  private async serveSession(peer:string,r:Reader,s:tls.TLSSocket,first:Frame){
    if(this.inboundSessions.has(peer)){
      await write(s,frame("ERROR",{code:"BUSY",message:"Session exists",retryable:true},{reply_to:first.id}));return;
    }
    this.inboundSessions.set(peer,s);
    s.setTimeout(45000,()=>s.destroy());
    let current=first;
    const seen=new Set<string>();
    type SessionStream={requestId:string;controls:Frame[];wake?:{resolve:(frame:Frame)=>void;reject:(error:Error)=>void};controller:AbortController};
    const streams=new Map<string,SessionStream>();
    const streamRequests=new Map<string,string>();
    const nextControl=(state:SessionStream):Promise<Frame>=>{
      if(state.controller.signal.aborted)return Promise.reject(new MeshError("CANCELLED"));
      const item=state.controls.shift();
      if(item)return Promise.resolve(item);
      return new Promise<Frame>((resolve,reject)=>{state.wake={resolve,reject};});
    };
    const runStream=async(request:Frame,handler:(peer:string,params:Json,context:RequestContext)=>AsyncIterable<Json>,
      streamId:string,state:SessionStream,deadlineMs:number)=>{
      let seq=0,credit=0;
      const timeout=setTimeout(()=>{state.controller.abort();state.wake?.reject(new MeshError("TIMEOUT"));state.wake=undefined;},deadlineMs);
      let iterator:AsyncIterator<Json>|undefined;
      try{
        iterator=handler(peer,request.body.params,{requestId:request.id,signal:state.controller.signal})[Symbol.asyncIterator]();
        for(;;){
          const control=await nextControl(state);
          credit+=control.body.bytes;
          if(credit>262144)throw new MeshError("INVALID_FRAME");
          if(!this.allowed(peer,"rpc.invoke:"+request.body.method))throw new MeshError("FORBIDDEN");
          if(state.controller.signal.aborted)throw new MeshError("TIMEOUT");
          const item=await iterator.next();
          if(item.done){await write(s,frame("STREAM_END",{status:"ok"},{stream:streamId,seq}));return;}
          const data=frame("STREAM_DATA",{data:item.value},{stream:streamId,seq});
          const size=encode(data).length-4;
          if(size>credit||size>65536)throw new MeshError("RESOURCE_EXHAUSTED");
          await write(s,data);credit-=size;seq++;
        }
      }catch(error){
        if(!s.destroyed&&!(error instanceof MeshError&&error.code==="CANCELLED")){
          const code=error instanceof MeshError?error.code:"INTERNAL";
          await write(s,frame("STREAM_END",{status:"error",error:{code,message:"Stream failed",retryable:false}},{stream:streamId,seq}));
        }
      }finally{
        clearTimeout(timeout);streams.delete(streamId);streamRequests.delete(request.id);
        if(iterator?.return)await iterator.return();
        this.activeHandlers--;
      }
    };
    try {
      for(;;){
        if(!this.allowedPeer(peer))return;
        const b=current.body;
        if(current.type==="PING"){
          if(Object.keys(b).join(",")!=="nonce" || typeof b.nonce!=="string" || b.nonce.length<1 || b.nonce.length>128)throw new MeshError("INVALID_FRAME");
          await write(s,frame("PONG",{nonce:b.nonce},{reply_to:current.id}));
        } else if(current.type==="MESSAGE"){
          if(!await this.receiveMessage(peer,current,s))return;
        } else if(current.type==="RPC_REQUEST"){
          if(seen.has(current.id))throw new MeshError("INVALID_FRAME");
          seen.add(current.id);
          if(seen.size>4096)seen.delete(seen.values().next().value!);
          const body=current.body,request=current;
          if(Object.keys(body).sort().join(",")!=="method,params,streaming,timeout_ms"||
            typeof body.method!=="string"||typeof body.streaming!=="boolean"||!Number.isSafeInteger(body.timeout_ms)||body.timeout_ms<1||body.timeout_ms>120000||
            current.reply_to||current.stream||current.seq!==undefined)throw new MeshError("INVALID_FRAME");
          if(!this.allowed(peer,"rpc.invoke:"+body.method)){
            await write(s,frame("ERROR",{code:"FORBIDDEN",message:"Operation denied",retryable:false},{reply_to:request.id}));
          }else{
            const handler=body.streaming?this.rpcStreamHandlers.get(body.method):this.rpcHandlers.get(body.method);
            if(!handler)await write(s,frame("ERROR",{code:"NOT_FOUND",message:"Capability unavailable",retryable:false},{reply_to:request.id}));
            else if(this.activeHandlers>=8)await write(s,frame("ERROR",{code:"BUSY",message:"Handler limit",retryable:true},{reply_to:request.id}));
            else if(body.streaming&&streams.size>=4)await write(s,frame("ERROR",{code:"BUSY",message:"Stream limit",retryable:true},{reply_to:request.id}));
            else if(body.streaming){
              const streamId=randomUUID(),state:SessionStream={requestId:request.id,controls:[],controller:new AbortController()};
              streams.set(streamId,state);streamRequests.set(request.id,streamId);
              await write(s,frame("STREAM_OPEN",{kind:"json"},{reply_to:request.id,stream:streamId}));
              this.activeHandlers++;
              void runStream(request,handler as (peer:string,params:Json,context:RequestContext)=>AsyncIterable<Json>,streamId,state,body.timeout_ms)
                .catch(()=>s.destroy());
            }
            else{
              this.activeHandlers++;
              const controller=new AbortController();
              const onClose=()=>controller.abort();s.once("close",onClose);
              const rpcHandler=handler as (peer:string,params:Json,context:RequestContext)=>Promise<Json>;
              const running=Promise.resolve().then(()=>rpcHandler(peer,body.params,{requestId:request.id,signal:controller.signal}));
              void running.then(()=>{this.activeHandlers--;},()=>{this.activeHandlers--;});
              void (async()=>{
                let timer:ReturnType<typeof setTimeout>|undefined;
                try{
                  const result=await Promise.race([running,new Promise<never>((_resolve,reject)=>{
                    timer=setTimeout(()=>{controller.abort();reject(new MeshError("TIMEOUT"));},body.timeout_ms);
                  })]);
                  if(!s.destroyed)await write(s,frame("RPC_RESULT",{value:result},{reply_to:request.id}));
                }catch(error){
                  if(!s.destroyed)await write(s,frame("ERROR",{code:error instanceof MeshError?error.code:"INTERNAL",message:"Operation failed",retryable:error instanceof MeshError?error.retryable:false},{reply_to:request.id}));
                }finally{if(timer)clearTimeout(timer);s.off("close",onClose);}
              })().catch(()=>s.destroy());
            }
          }
        } else if(current.type==="STREAM_CREDIT"){
          const state=current.stream?streams.get(current.stream):undefined;
          if(!state||current.reply_to||current.seq!==undefined||Object.keys(b).join(",")!=="bytes"||
            !Number.isSafeInteger(b.bytes)||b.bytes<1||b.bytes>262144||state.controls.length>=1)throw new MeshError("INVALID_FRAME");
          if(state.wake){const wake=state.wake;state.wake=undefined;wake.resolve(current);}else state.controls.push(current);
        } else if(current.type==="CANCEL"){
          const streamId=streamRequests.get(b.target);
          if(Object.keys(b).join(",")!=="target"||!streamId||current.reply_to||current.stream||current.seq!==undefined)throw new MeshError("INVALID_FRAME");
          await write(s,frame("ACK",{status:"accepted"},{reply_to:current.id}));
          const state=streams.get(streamId)!;state.controller.abort();state.wake?.reject(new MeshError("CANCELLED"));state.wake=undefined;
        } else if(current.type==="CAP_LIST"){
          if(Object.keys(b).some(k=>k!=="filter")||b.filter!==undefined&&(typeof b.filter!=="string"||b.filter.length>128)||
            current.reply_to||current.stream||current.seq!==undefined)throw new MeshError("INVALID_FRAME");
          if(!this.allowed(peer,"capability.list"))await write(s,frame("ERROR",{code:"FORBIDDEN",message:"Operation denied",retryable:false},{reply_to:current.id}));
          else await write(s,frame("CAP_RESULT",{items:[...this.capabilityMap.values()].filter(c=>c.name.startsWith(b.filter??""))},{reply_to:current.id}));
        } else if(current.type==="REQUEST"){
          if(Object.keys(b).sort().join(",")!=="data,kind,timeout_ms"||!Number.isSafeInteger(b.timeout_ms)||b.timeout_ms<1||b.timeout_ms>120000||
            current.reply_to||current.stream||current.seq!==undefined)throw new MeshError("INVALID_FRAME");
          const value=unpack(b),request=current;
          if(!this.allowed(peer,"message.request"))await write(s,frame("ERROR",{code:"FORBIDDEN",message:"Operation denied",retryable:false},{reply_to:request.id}));
          else if(!this.handler)await write(s,frame("ERROR",{code:"NOT_FOUND",message:"No request handler",retryable:false},{reply_to:request.id}));
          else if(this.activeHandlers>=8)await write(s,frame("ERROR",{code:"BUSY",message:"Handler limit",retryable:true},{reply_to:request.id}));
          else{
            this.activeHandlers++;
            const controller=new AbortController(),onClose=()=>controller.abort();s.once("close",onClose);
            const running=Promise.resolve().then(()=>this.handler!(peer,value,{requestId:request.id,signal:controller.signal}));
            void running.then(()=>{this.activeHandlers--;},()=>{this.activeHandlers--;});
            void (async()=>{
              let timer:ReturnType<typeof setTimeout>|undefined;
              try{
                const result=await Promise.race([running,new Promise<never>((_resolve,reject)=>{
                  timer=setTimeout(()=>{controller.abort();reject(new MeshError("TIMEOUT"));},b.timeout_ms);
                })]);
                if(!s.destroyed)await write(s,frame("RESPONSE",payload(result),{reply_to:request.id}));
              }catch(error){if(!s.destroyed)await write(s,frame("ERROR",{code:error instanceof MeshError?error.code:"INTERNAL",message:"Operation failed",retryable:false},{reply_to:request.id}));}
              finally{if(timer)clearTimeout(timer);s.off("close",onClose);}
            })().catch(()=>s.destroy());
          }
        } else if(current.type==="SUBSCRIBE"){
          const topic=b.topic;
          if(Object.keys(b).join(",")!=="topic"||typeof topic!=="string"||topic.length>128||!topicName.test(topic)||
            current.reply_to||current.stream||current.seq!==undefined)throw new MeshError("INVALID_FRAME");
          if(!this.allowed(peer,"event.subscribe:"+topic))await write(s,frame("ERROR",{code:"FORBIDDEN",message:"Operation denied",retryable:false},{reply_to:current.id}));
          else if([...(this.subscriptions.get(topic)?.values()??[])].includes(peer))await write(s,frame("ERROR",{code:"CONFLICT",message:"Already subscribed",retryable:false},{reply_to:current.id}));
          else if([...this.subscriptions.values()].reduce((n,group)=>n+group.size,0)>=32)await write(s,frame("ERROR",{code:"BUSY",message:"Subscriber limit",retryable:true},{reply_to:current.id}));
          else{
            const group=this.subscriptions.get(topic)??new Map<tls.TLSSocket,string>();
            group.set(s,peer);this.subscriptions.set(topic,group);
            await write(s,frame("ACK",{status:"accepted"},{reply_to:current.id}));
          }
        } else if(current.type==="UNSUBSCRIBE"){
          const topic=b.topic,group=this.subscriptions.get(topic);
          if(Object.keys(b).join(",")!=="topic"||typeof topic!=="string"||!group?.has(s)||current.reply_to||current.stream||current.seq!==undefined)
            throw new MeshError("INVALID_FRAME");
          group.delete(s);if(!group.size)this.subscriptions.delete(topic);
          await write(s,frame("ACK",{status:"accepted"},{reply_to:current.id}));
        } else if(current.type==="CLOSE"){
          if(Object.keys(b).join(",")!=="reason" || typeof b.reason!=="string" || b.reason.length>128)throw new MeshError("INVALID_FRAME");
          return;
        } else {
          await write(s,frame("ERROR",{code:"UNSUPPORTED_OPERATION",message:"Session operation unsupported",retryable:false},{reply_to:current.id}));return;
        }
        current=await r.read();
      }
    } finally {
      for(const state of streams.values()){state.controller.abort();state.wake?.reject(new MeshError("UNAVAILABLE"));}
      for(const [topic,group] of this.subscriptions){group.delete(s);if(!group.size)this.subscriptions.delete(topic);}
      if(this.inboundSessions.get(peer)===s)this.inboundSessions.delete(peer);
    }
  }
  private async serveRpcStream(peer:string,r:Reader,s:tls.TLSSocket,request:Frame,
    handler:(peer:string,params:Json,context:RequestContext)=>AsyncIterable<Json>,deadlineMs:number){
    const streamId=randomUUID(),controller=new AbortController();
    let seq=0,creditBalance=0;
    const timer=setTimeout(()=>{controller.abort();s.destroy();},deadlineMs);
    await write(s,frame("STREAM_OPEN",{kind:"json"},{reply_to:request.id,stream:streamId}));
    try {
      const iterator=handler(peer,request.body.params,{requestId:request.id,signal:controller.signal})[Symbol.asyncIterator]();
      try {
        for(;;){
          const control=await r.read();
          if(control.type==="CANCEL" && Object.keys(control.body).join(",")==="target" && control.body.target===request.id){
            controller.abort();await write(s,frame("ACK",{status:"accepted"},{reply_to:control.id}));return;
          }
          if(control.type!=="STREAM_CREDIT" || control.stream!==streamId || control.reply_to!==undefined || control.seq!==undefined ||
             Object.keys(control.body).join(",")!=="bytes" || !Number.isSafeInteger(control.body.bytes) || control.body.bytes<1 || control.body.bytes>262144)
            throw new MeshError("INVALID_FRAME");
          creditBalance+=control.body.bytes;
          if(creditBalance>262144)throw new MeshError("INVALID_FRAME");
          if(!this.allowed(peer,"rpc.invoke:"+request.body.method))throw new MeshError("FORBIDDEN");
          const item=await iterator.next();
          if(item.done){await write(s,frame("STREAM_END",{status:"ok"},{stream:streamId,seq}));return;}
          const data=frame("STREAM_DATA",{data:item.value},{stream:streamId,seq});
          const size=encode(data).length-4;
          if(size>creditBalance || size>65536)throw new MeshError("RESOURCE_EXHAUSTED");
          await write(s,data);creditBalance-=size;seq++;
        }
      } finally {if(iterator.return)await iterator.return();}
    } catch(error){
      if(s.destroyed)return;
      const code=error instanceof MeshError?error.code:"INTERNAL";
      await write(s,frame("STREAM_END",{status:"error",error:{code,message:"Stream failed",retryable:false}},{stream:streamId,seq}));
    } finally {clearTimeout(timer);}
  }
  private async serveFile(peer:string,r:Reader,s:tls.TLSSocket,offer:Frame,extensions:Record<string,number>){
    let current=offer;
    try {
      const b=offer.body;
      const paged=Object.keys(b).sort().join(",")==="inbox,manifest_sha256,manifest_size,page_count,transfer_id";
      if(!paged&&Object.keys(b).sort().join(",")!=="inbox,manifest,manifest_sha256,transfer_id" || offer.reply_to || offer.stream || offer.seq!==undefined ||
        typeof b.transfer_id!=="string" || !transferId.test(b.transfer_id) || typeof b.inbox!=="string" || !inboxName.test(b.inbox) ||
        typeof b.manifest_sha256!=="string" || !/^[0-9a-f]{64}$/.test(b.manifest_sha256))throw new MeshError("INVALID_FRAME");
      if(!this.allowed(peer,"file.offer")||!this.allowed(peer,"file.receive:"+b.inbox))throw new MeshError("FORBIDDEN");
      const inbox=this.fileInboxes.get(b.inbox);if(!inbox)throw new MeshError("NOT_FOUND");
      let manifest:FileManifest;
      if(paged){
        if(extensions.file_pages!==1||!Number.isSafeInteger(b.manifest_size)||b.manifest_size<1||b.manifest_size>MAX_MANIFEST_BYTES||
          !Number.isSafeInteger(b.page_count)||b.page_count!==Math.ceil(b.manifest_size/32768))throw new MeshError("INVALID_FRAME");
        const pages:Buffer[]=[];
        const pageTimer=setTimeout(()=>s.destroy(),30000);
        try{
          for(let index=0;index<b.page_count;index++){
            current=await r.read();const part=current.body;
            if(current.type!=="FILE_PAGE"||Object.keys(part).sort().join(",")!=="data,index,transfer_id"||
              part.transfer_id!==b.transfer_id||part.index!==index||typeof part.data!=="string"||current.reply_to||current.stream||current.seq!==undefined)
              throw new MeshError("INVALID_FRAME");
            const data=Buffer.from(part.data,"base64");
            if(data.toString("base64")!==part.data||data.length!==Math.min(32768,b.manifest_size-index*32768))throw new MeshError("INVALID_FRAME");
            pages.push(data);
          }
        }finally{clearTimeout(pageTimer);}
        const raw=Buffer.concat(pages);
        if(createHash("sha256").update(raw).digest("hex")!==b.manifest_sha256)throw new MeshError("INTEGRITY_FAILED");
        try{manifest=JSON.parse(raw.toString("utf8"));validateManifest(manifest);if(!canonicalJson(manifest).equals(raw))throw Error();}
        catch{throw new MeshError("INVALID_ARGUMENT");}
      }else{
        manifest=b.manifest as FileManifest;
        try{if(canonicalJson(manifest).length>512*1024)throw Error();}catch{throw new MeshError("RESOURCE_EXHAUSTED");}
      }
      let digest:string;
      try {digest=manifestDigest(manifest);}catch {throw new MeshError("INVALID_ARGUMENT");}
      if(digest!==b.manifest_sha256)throw new MeshError("INTEGRITY_FAILED");
      const key=b.inbox+":"+b.transfer_id;
      if(this.fileActive.has(key))throw new MeshError("BUSY",true);
      let approvalTimer:ReturnType<typeof setTimeout>|undefined;
      let approved:boolean;
      try {approved=await Promise.race([
        Promise.resolve().then(()=>inbox.accept(peer,manifest)),
        new Promise<never>((_resolve,reject)=>{approvalTimer=setTimeout(()=>reject(new MeshError("TIMEOUT")),15000);})
      ]);} finally {if(approvalTimer)clearTimeout(approvalTimer);}
      if(approved!==true)throw new MeshError("FORBIDDEN");
      this.fileActive.add(key);
      s.setTimeout(45000,()=>s.destroy());
      try {
        let release!:()=>void;
        const previous=this.filePrepTail;
        this.filePrepTail=new Promise<void>(resolve=>{release=resolve;});
        await previous;
        let prepared:Awaited<ReturnType<typeof prepareFile>>;
        try {prepared=await prepareFile(inbox.root,peer,b.transfer_id,b.inbox,manifest,digest,[...this.fileInboxes.values()].map(item=>item.root));}
        finally {release();}
        const {stage,missing}=prepared;
        await write(s,frame("FILE_ACCEPT",{transfer_id:b.transfer_id,missing,credit_bytes:262144},{reply_to:offer.id}));
        for(;;){
          current=await r.read();
          if(current.type==="FILE_CHUNK"){
            if(!this.allowed(peer,"file.offer")||!this.allowed(peer,"file.receive:"+b.inbox))throw new MeshError("FORBIDDEN");
            const part=current.body;
            if(Object.keys(part).sort().join(",")!=="data,index,path,sha256,transfer_id" || part.transfer_id!==b.transfer_id || current.reply_to ||
              typeof part.data!=="string" || typeof part.path!=="string" || typeof part.sha256!=="string")throw new MeshError("INVALID_FRAME");
            const data=Buffer.from(part.data,"base64");
            if(data.toString("base64")!==part.data)throw new MeshError("INVALID_FRAME");
            const status=await storeChunk(stage,manifest,part.path,part.index,data,part.sha256);
            await write(s,frame("ACK",{status,credit_bytes:r.lastSize},{reply_to:current.id}));
          } else if(current.type==="FILE_COMMIT"){
            if(Object.keys(current.body).sort().join(",")!=="manifest_sha256,transfer_id" || current.body.transfer_id!==b.transfer_id || current.body.manifest_sha256!==digest ||
              !this.allowed(peer,"file.offer")||!this.allowed(peer,"file.receive:"+b.inbox))throw new MeshError("FORBIDDEN");
            let commitRelease!:()=>void;
            const beforeCommit=this.filePrepTail;
            this.filePrepTail=new Promise<void>(resolve=>{commitRelease=resolve;});
            await beforeCommit;
            try{await commitFile(inbox.root,stage,manifest,b.transfer_id);}
            finally{commitRelease();}
            await write(s,frame("FILE_RESULT",{transfer_id:b.transfer_id,status:"completed",manifest_sha256:digest},{reply_to:current.id}));
            return;
          } else if(current.type==="CANCEL"){
            if(Object.keys(current.body).join(",")!=="target"||current.body.target!==offer.id||current.reply_to)throw new MeshError("INVALID_FRAME");
            await write(s,frame("ACK",{status:"accepted"},{reply_to:current.id}));
            return;
          } else throw new MeshError("UNSUPPORTED_OPERATION");
        }
      } finally {this.fileActive.delete(key);}
    } catch(error){
      if(s.destroyed)return;
      const code=error instanceof MeshError?error.code:"INTERNAL";
      await write(s,frame("ERROR",{code,message:"Transfer failed",retryable:error instanceof MeshError?error.retryable:false},{reply_to:current.id}));
    }
  }
  private async accept(s:tls.TLSSocket){
    const peer=this.peer(s),r=new Reader(s);const extensions=await this.hello(r,s,peer);
    const f=await r.read(),action=f.type==="MESSAGE"?"message.receive":f.type==="REQUEST"?"message.request":f.type==="CAP_LIST"?"capability.list":f.type==="RPC_REQUEST"?"rpc.invoke:"+String(f.body.method??""):"";
    if(f.type==="FILE_OFFER"){
      if(!("files" in extensions))throw new MeshError("UNSUPPORTED_OPERATION");
      await this.serveFile(peer,r,s,f,extensions);return;
    }
    if(f.type==="PING"){await this.serveSession(peer,r,s,f);return;}
    if(f.type==="SUBSCRIBE"){
      const topic=f.body.topic;
      if(Object.keys(f.body).join(",")!=="topic" || typeof topic!=="string" || topic.length>128 || !topicName.test(topic) || f.reply_to)throw Error("topic");
      if(!this.allowed(peer,"event.subscribe:"+topic)){
        await write(s,frame("ERROR",{code:"FORBIDDEN",message:"Operation denied",retryable:false},{reply_to:f.id}));return;
      }
      if([...(this.subscriptions.get(topic)?.values()??[])].includes(peer)){
        await write(s,frame("ERROR",{code:"CONFLICT",message:"Already subscribed",retryable:false},{reply_to:f.id}));return;
      }
      if([...this.subscriptions.values()].reduce((n,group)=>n+group.size,0)>=32){
        await write(s,frame("ERROR",{code:"BUSY",message:"Subscriber limit",retryable:true},{reply_to:f.id}));return;
      }
      const group=this.subscriptions.get(topic)??new Map<tls.TLSSocket,string>();
      group.set(s,peer);this.subscriptions.set(topic,group);
      try {
        await write(s,frame("ACK",{status:"accepted"},{reply_to:f.id}));
        s.setTimeout(0);
        const control=await r.read();
        if(control.type!=="UNSUBSCRIBE" || Object.keys(control.body).join(",")!=="topic" || control.body.topic!==topic)throw Error("unsubscribe");
        await write(s,frame("ACK",{status:"accepted"},{reply_to:control.id}));
      } finally {group.delete(s);if(!group.size)this.subscriptions.delete(topic);}
      return;
    }
    if(!action || !this.identity.trust[peer]?.grants.includes(action)){
      await write(s,frame("ERROR",{code:"FORBIDDEN",message:"Operation denied",retryable:false},{reply_to:f.id}));return;
    }
    if(f.type==="CAP_LIST"){
      if(Object.keys(f.body).some(k=>k!=="filter") || f.body.filter!==undefined&&(typeof f.body.filter!=="string"||f.body.filter.length>128))throw Error("body");
      const prefix=f.body.filter??"",items=[...this.capabilityMap.values()].filter(c=>c.name.startsWith(prefix));
      await write(s,frame("CAP_RESULT",{items},{reply_to:f.id}));return;
    }
    if(f.type==="RPC_REQUEST"){
      if(Object.keys(f.body).sort().join(",")!=="method,params,streaming,timeout_ms"||typeof f.body.streaming!=="boolean"||
         !Number.isInteger(f.body.timeout_ms)||f.body.timeout_ms<1||f.body.timeout_ms>120000)throw Error("body");
      const fn=f.body.streaming?this.rpcStreamHandlers.get(f.body.method):this.rpcHandlers.get(f.body.method);
      if(!fn){await write(s,frame("ERROR",{code:"NOT_FOUND",message:"Capability unavailable",retryable:false},{reply_to:f.id}));return;}
      if(this.activeHandlers>=8){await write(s,frame("ERROR",{code:"BUSY",message:"Handler limit",retryable:true},{reply_to:f.id}));return;}
      this.activeHandlers++;
      s.setTimeout(f.body.timeout_ms+5000,()=>s.destroy());
      if(f.body.streaming){
        try {await this.serveRpcStream(peer,r,s,f,fn as (peer:string,params:Json,context:RequestContext)=>AsyncIterable<Json>,f.body.timeout_ms);}
        finally {this.activeHandlers--;}
        return;
      }
      const controller=new AbortController();
      let timer:ReturnType<typeof setTimeout>|undefined;
      try {
        const deadline=new Promise<never>((_resolve,reject)=>{
          timer=setTimeout(()=>{reject(new MeshError("TIMEOUT"));controller.abort();},f.body.timeout_ms);
        });
        const normalFn=fn as (peer:string,params:Json,context:RequestContext)=>Promise<Json>;
        const running=Promise.resolve().then(()=>normalFn(peer,f.body.params,{requestId:f.id,signal:controller.signal}));
        void running.then(()=>{this.activeHandlers--;},()=>{this.activeHandlers--;});
        const result=await Promise.race([running,deadline]);
        if(!s.destroyed)await write(s,frame("RPC_RESULT",{value:result},{reply_to:f.id}));
      } catch(error) {
        if(error instanceof MeshError && !s.destroyed)
          await write(s,frame("ERROR",{code:error.code,message:"Operation failed",retryable:error.retryable},{reply_to:f.id}));
        else throw error;
      } finally {if(timer)clearTimeout(timer);}
      return;
    }
    const required=f.type==="MESSAGE"?["kind","data","ack"]:["kind","data","timeout_ms"];
    if(Object.keys(f.body).length!==3 || required.some(k=>!Object.hasOwn(f.body,k)) || f.reply_to || f.stream || f.seq!==undefined) throw Error("body");
    if(f.type==="MESSAGE"){
      await this.receiveMessage(peer,f,s);
    } else {
      const value=unpack(f.body);
      if(!this.handler || !Number.isInteger(f.body.timeout_ms) || f.body.timeout_ms<1 || f.body.timeout_ms>120000) throw Error("request");
      if(this.activeHandlers>=8){await write(s,frame("ERROR",{code:"BUSY",message:"Handler limit",retryable:true},{reply_to:f.id}));return;}
      this.activeHandlers++;
      s.setTimeout(f.body.timeout_ms+5000,()=>s.destroy());
      const controller=new AbortController();
      let timer:ReturnType<typeof setTimeout>|undefined;
      try {
        const deadline=new Promise<never>((_resolve,reject)=>{
          timer=setTimeout(()=>{reject(new MeshError("TIMEOUT"));controller.abort();},f.body.timeout_ms);
        });
        const running=Promise.resolve().then(()=>this.handler!(peer,value,{requestId:f.id,signal:controller.signal}));
        void running.then(()=>{this.activeHandlers--;},()=>{this.activeHandlers--;});
        const result=await Promise.race([running,deadline]);
        if(!s.destroyed)await write(s,frame("RESPONSE",payload(result),{reply_to:f.id}));
      } catch(error) {
        if(error instanceof MeshError && error.code==="TIMEOUT" && !s.destroyed)
          await write(s,frame("ERROR",{code:"TIMEOUT",message:"Handler deadline",retryable:false},{reply_to:f.id}));
        else throw error;
      } finally {if(timer)clearTimeout(timer);}
    }
  }
  receive(){return this.inbox.shift();}
  async *messages():AsyncGenerator<{peer:string;value:Json|Uint8Array}>{
    while(!this.closed || this.inbox.length){
      const message=this.receive();
      if(message){yield message;continue;}
      await new Promise<void>(resolve=>this.messageWaiters.add(resolve));
    }
  }
  registerRpc(method:string,handler:(peer:string,params:Json,context:RequestContext)=>Promise<Json>,options:{version?:string;description?:string}={}){
    if(this.capabilityMap.has(method))throw Error("method");
    this.advertise({name:method,version:options.version??"1",description:options.description??"",streaming:false,available:true});
    this.rpcHandlers.set(method,handler);
  }
  registerRpcStream(method:string,handler:(peer:string,params:Json,context:RequestContext)=>AsyncIterable<Json>,options:{version?:string;description?:string}={}){
    if(this.capabilityMap.has(method))throw Error("method");
    this.advertise({name:method,version:options.version??"1",description:options.description??"",streaming:true,available:true});
    this.rpcStreamHandlers.set(method,handler);
  }
  advertise(capability:Capability){
    const item=validateCapability(capability);
    if(this.rpcHandlers.has(item.name) || (!this.capabilityMap.has(item.name)&&this.capabilityMap.size>=128))throw new MeshError("RESOURCE_EXHAUSTED");
    const candidate=new Map(this.capabilityMap);candidate.set(item.name,item);
    try {if(encode(frame("CAP_RESULT",{items:[...candidate.values()]})).length>524288)throw Error("size");}
    catch {throw new MeshError("RESOURCE_EXHAUSTED");}
    this.capabilityMap.set(item.name,structuredClone(item));
  }
  async capabilities(peer:string,endpoint?:{host:string;port:number},filter?:string,timeoutMs=10000){
    const f=frame("CAP_LIST",filter===undefined?{}:{filter});
    const session=this.sessions.get(peer);
    const r=session&&!session.isClosed?await session.capabilities(filter,timeoutMs):await this.exchange(peer,endpoint,f,timeoutMs);
    if(r?.type!=="CAP_RESULT"||Object.keys(r.body).join(",")!=="items"||!Array.isArray(r.body.items)||r.body.items.length>128)throw new MeshError("INVALID_FRAME");
    try {return r.body.items.map((item:Capability)=>validateCapability(item));}
    catch {throw new MeshError("INVALID_FRAME");}
  }
  async invoke(peer:string,method:string,params:Json,endpoint?:{host:string;port:number},timeoutMs=10000):Promise<Json>{
    const session=this.sessions.get(peer);
    if(session&&!session.isClosed)return session.invoke(method,params,timeoutMs);
    const f=frame("RPC_REQUEST",{method,params,timeout_ms:timeoutMs,streaming:false});
    const r=await this.exchange(peer,endpoint,f,timeoutMs);
    if(r?.type!=="RPC_RESULT"||Object.keys(r.body).join(",")!=="value")throw new MeshError("INVALID_FRAME");
    return r.body.value;
  }
  async invokeStream(peer:string,method:string,params:Json,endpoint?:{host:string;port:number},timeoutMs=10000):Promise<RpcStream|SessionRpcStream>{
    if(!this.allowedPeer(peer))throw new MeshError("UNAUTHENTICATED");
    const session=this.sessions.get(peer);
    if(session&&!session.isClosed)return session.invokeStream(method,params,timeoutMs);
    const target=endpoint??this.endpoints.get(peer);if(!target)throw new MeshError("UNAVAILABLE");
    const socket=tls.connect({...this.options(),...target,servername:undefined,checkServerIdentity:()=>undefined});
    this.sockets.add(socket);socket.on("error",()=>{});
    const timer=setTimeout(()=>socket.destroy(Error("timeout")),timeoutMs);
    try {
      await new Promise<void>((resolve,reject)=>{socket.once("secureConnect",resolve);socket.once("error",reject);});
      this.peer(socket,peer);const reader=new Reader(socket);await this.hello(reader,socket,peer);
      const request=frame("RPC_REQUEST",{method,params,timeout_ms:timeoutMs,streaming:true});
      await write(socket,request);
      const reply=await reader.read();
      if(reply.reply_to!==request.id)throw new MeshError("INVALID_FRAME");
      if(reply.type==="ERROR")throw remoteError(reply);
      if(reply.type!=="STREAM_OPEN" || Object.keys(reply.body).join(",")!=="kind" || reply.body.kind!=="json" || !reply.stream || reply.seq!==undefined)
        throw new MeshError("INVALID_FRAME");
      const stream=new RpcStream(this,peer,request.id,reply.stream,socket,reader,timeoutMs);
      await write(socket,frame("STREAM_CREDIT",{bytes:262144},{stream:reply.stream}));
      return stream;
    } catch(error){socket.destroy();this.sockets.delete(socket);throw error;}
    finally {clearTimeout(timer);}
  }
  startFileTransfer(peer:string,root:string,inbox:string,endpoint?:{host:string;port:number},id:string=randomUUID(),timeoutMs=30000){
    return new FileTransfer(this,peer,root,inbox,endpoint,id,timeoutMs);
  }
  async sendFile(peer:string,root:string,inbox:string,endpoint?:{host:string;port:number},id:string=randomUUID(),timeoutMs=30000,
    progress?:FileProgress,cancellation?:{requested:boolean}){
    if(process.platform!=="linux")throw new MeshError("UNSUPPORTED_OPERATION");
    if(typeof inbox!=="string"||!inboxName.test(inbox)||!transferId.test(id))throw new MeshError("INVALID_ARGUMENT");
    const manifest=await buildManifest(root),digest=manifestDigest(manifest);
    const total=manifest.entries.reduce((sum,entry)=>sum+(entry.kind==="file"?entry.size:0),0);
    if(progress){progress.stage="offering";progress.totalBytes=total;}
    if(!this.allowedPeer(peer))throw new MeshError("UNAUTHENTICATED");
    const target=endpoint??this.endpoints.get(peer);if(!target)throw new MeshError("UNAVAILABLE");
    const socket=tls.connect({...this.options(),...target,servername:undefined,checkServerIdentity:()=>undefined});
    this.sockets.add(socket);socket.on("error",()=>{});
    const timer=setTimeout(()=>socket.destroy(Error("timeout")),timeoutMs);
    try {
      await new Promise<void>((resolve,reject)=>{socket.once("secureConnect",resolve);socket.once("error",reject);});
      this.peer(socket,peer);const reader=new Reader(socket);
      const extensions=await this.hello(reader,socket,peer);
      if(!("files" in extensions))throw new MeshError("UNSUPPORTED_OPERATION");
      clearTimeout(timer);socket.setTimeout(45000,()=>socket.destroy());
      const raw=canonicalJson(manifest),paged=raw.length>512*1024;
      if(paged&&extensions.file_pages!==1)throw new MeshError("UNSUPPORTED_OPERATION");
      const offer=frame("FILE_OFFER",paged?{transfer_id:id,inbox,manifest_size:raw.length,page_count:Math.ceil(raw.length/32768),manifest_sha256:digest}:
        {transfer_id:id,inbox,manifest,manifest_sha256:digest});
      await write(socket,offer);
      if(paged)for(let index=0,start=0;start<raw.length;index++,start+=32768)
        await write(socket,frame("FILE_PAGE",{transfer_id:id,index,data:raw.subarray(start,start+32768).toString("base64")}));
      const reply=await reader.read();
      if(reply.reply_to!==offer.id)throw new MeshError("INVALID_FRAME");
      if(reply.type==="ERROR")throw remoteError(reply);
      const info=reply.body;
      if(reply.type!=="FILE_ACCEPT" || Object.keys(info).sort().join(",")!=="credit_bytes,missing,transfer_id" || info.transfer_id!==id ||
        !Array.isArray(info.missing)||!Number.isSafeInteger(info.credit_bytes)||info.credit_bytes<1||info.credit_bytes>262144)throw new MeshError("INVALID_FRAME");
      const entries=new Map(manifest.entries.filter((e):e is import("./files.js").FileEntry=>e.kind==="file").map(e=>[e.path,e]));
      let missingBytes=0;
      for(const item of info.missing){
        if(item&&typeof item==="object"&&entries.has(item.path)&&Array.isArray(item.ranges)){
          const entry=entries.get(item.path)!;
          for(const pair of item.ranges)if(Array.isArray(pair)&&pair.length===2&&pair.every(Number.isSafeInteger)&&pair[0]>=0&&pair[0]<=pair[1]&&pair[1]<=entry.chunks.length)
            for(let index=pair[0];index<pair[1];index++)missingBytes+=Math.min(65536,entry.size-index*65536);
        }
      }
      if(progress){progress.stage="transferring";progress.verifiedBytes=Math.max(0,total-missingBytes);}
      let credit=info.credit_bytes;const seen=new Set<string>();
      const checkCancel=async()=>{
        if(cancellation?.requested){
          const request=frame("CANCEL",{target:offer.id});await write(socket,request);
          let cancelTimer:ReturnType<typeof setTimeout>|undefined;
          try {const reply=await Promise.race([reader.read(),new Promise<never>((_resolve,reject)=>{
            cancelTimer=setTimeout(()=>reject(new MeshError("TIMEOUT")),2000);
          })]);if(reply.reply_to!==request.id||reply.type!=="ACK")throw new MeshError("INVALID_FRAME");}
          catch {} finally {if(cancelTimer)clearTimeout(cancelTimer);}
          if(progress)progress.stage="cancelled";
          throw new MeshError("CANCELLED");
        }
      };
      for(const item of info.missing){
        if(!item||typeof item!=="object"||Object.keys(item).sort().join(",")!=="path,ranges"||!entries.has(item.path)||seen.has(item.path)||!Array.isArray(item.ranges))throw new MeshError("INVALID_FRAME");
        seen.add(item.path);const entry=entries.get(item.path)!;let previous=0;
        for(const pair of item.ranges){
          if(!Array.isArray(pair)||pair.length!==2||!pair.every(Number.isSafeInteger)||pair[0]<previous||pair[0]>=pair[1]||pair[1]>entry.chunks.length)throw new MeshError("INVALID_FRAME");
          previous=pair[1];
          for(let index=pair[0];index<pair[1];index++){
            await checkCancel();
            const data=await sourceChunk(root,item.path,index,Math.min(65536,entry.size-index*65536));
            const chunkDigest=digestBytes(data);
            if(chunkDigest!==entry.chunks[index])throw new MeshError("INTEGRITY_FAILED");
            const chunk=frame("FILE_CHUNK",{transfer_id:id,path:item.path,index,data:data.toString("base64"),sha256:chunkDigest});
            const size=encode(chunk).length-4;if(size>credit)throw new MeshError("RESOURCE_EXHAUSTED");credit-=size;
            await write(socket,chunk);
            const ack=await reader.read();
            if(ack.reply_to!==chunk.id)throw new MeshError("INVALID_FRAME");
            if(ack.type==="ERROR")throw remoteError(ack);
            if(ack.type!=="ACK"||Object.keys(ack.body).sort().join(",")!=="credit_bytes,status"||
              !["accepted","duplicate"].includes(ack.body.status)||ack.body.credit_bytes!==size)throw new MeshError("INVALID_FRAME");
            credit+=size;
            if(progress)progress.verifiedBytes+=data.length;
          }
        }
      }
      await checkCancel();
      if(progress)progress.stage="committing";
      const commit=frame("FILE_COMMIT",{transfer_id:id,manifest_sha256:digest});await write(socket,commit);
      const result=await reader.read();
      if(result.reply_to!==commit.id)throw new MeshError("INVALID_FRAME");
      if(result.type==="ERROR")throw remoteError(result);
      if(result.type!=="FILE_RESULT"||JSON.stringify(result.body)!==JSON.stringify({transfer_id:id,status:"completed",manifest_sha256:digest}))throw new MeshError("INVALID_FRAME");
      if(progress){progress.stage="completed";progress.verifiedBytes=total;}
      return result.body as {transfer_id:string;status:"completed";manifest_sha256:string};
    } finally {clearTimeout(timer);socket.destroy();this.sockets.delete(socket);}
  }
  onRequest(handler:(peer:string,value:Json|Uint8Array,context:RequestContext)=>Promise<Json|Uint8Array>){this.handler=handler;}
  private async exchange(peer:string,endpoint:{host:string;port:number}|undefined,f:Frame,timeoutMs:number){
    if(!this.identity.trust[peer]) throw new MeshError("UNAUTHENTICATED");
    const target=endpoint??this.endpoints.get(peer);if(!target)throw new MeshError("UNAVAILABLE");
    const s=tls.connect({...this.options(),...target,servername:undefined,
      // Certificate chain verification remains enabled. Identity is checked against the pin before frames.
      checkServerIdentity:()=>undefined});
    this.sockets.add(s);
    const timer=setTimeout(()=>s.destroy(Error("timeout")),timeoutMs);
    try {
      await new Promise<void>((resolve,reject)=>{s.once("secureConnect",resolve);s.once("error",reject);});
      this.peer(s,peer); const r=new Reader(s); await this.hello(r,s,peer); await write(s,f);
      if(f.type==="MESSAGE" && !f.body.ack) return undefined;
      const reply=await r.read();
      if(reply.reply_to!==f.id) throw new MeshError("INVALID_FRAME");
      if(reply.type==="ERROR") throw remoteError(reply);
      return reply;
    } finally {clearTimeout(timer);this.sockets.delete(s);s.destroy();}
  }
  async send(peer:string,value:Json|Uint8Array,endpoint:{host:string;port:number}|undefined=undefined,opts:{ack?:boolean;timeoutMs?:number}={}){
    const session=this.sessions.get(peer);
    if(session && !session.isClosed && opts.ack!==false)return session.send(value,opts);
    const reply=await this.exchange(peer,endpoint,frame("MESSAGE",{...payload(value),ack:opts.ack??true}),opts.timeoutMs??10000);
    if(reply && reply.type!=="ACK") throw new MeshError("INVALID_FRAME");
    return reply?.body as {status:"accepted"|"duplicate"}|undefined;
  }
  async broadcast(value:Json|Uint8Array,peers?:string[],opts:{endpoints?:Record<string,{host:string;port:number}>;ack?:boolean;timeoutMs?:number}={}){
    const selected=peers??Object.entries(this.identity.trust).filter(([,trust])=>!trust.blocked).map(([peer])=>peer);
    if(!Array.isArray(selected) || selected.length>32 || selected.some(peer=>typeof peer!=="string") || new Set(selected).size!==selected.length) throw new MeshError("INVALID_ARGUMENT");
    const outcomes:Record<string,{success:boolean;result?:{status:"accepted"|"duplicate"}|null;error?:string}>=Object.create(null);
    let next=0;
    const worker=async()=>{
      while(next<selected.length){
        const peer=selected[next++];
        try {
          if(!this.identity.trust[peer] || this.identity.trust[peer].blocked) throw new MeshError("UNAUTHENTICATED");
          const result=await this.send(peer,value,opts.endpoints?.[peer],{ack:opts.ack,timeoutMs:opts.timeoutMs});
          outcomes[peer]={success:true,result:result??null};
        } catch(error) {
          outcomes[peer]={success:false,error:error instanceof MeshError?error.code:"UNAVAILABLE"};
        }
      }
    };
    await Promise.all(Array.from({length:Math.min(8,selected.length)},()=>worker()));
    return outcomes;
  }
  async request(peer:string,value:Json|Uint8Array,endpoint:{host:string;port:number}|undefined=undefined,timeoutMs=10000){
    const session=this.sessions.get(peer);
    if(session&&!session.isClosed)return session.request(value,timeoutMs);
    const reply=await this.exchange(peer,endpoint,frame("REQUEST",{...payload(value),timeout_ms:timeoutMs}),timeoutMs);
    if(reply?.type!=="RESPONSE") throw new MeshError("INVALID_FRAME");
    return unpack(reply.body);
  }
  async subscribe(peer:string,topic:string,endpoint?:{host:string;port:number},timeoutMs=10000):Promise<EventSubscription|SessionEventSubscription>{
    if(typeof topic!=="string" || topic.length>128 || !topicName.test(topic))throw new MeshError("INVALID_ARGUMENT");
    if(!this.allowed(peer,"event.receive:"+topic))throw new MeshError("FORBIDDEN");
    const session=this.sessions.get(peer);
    if(session&&!session.isClosed)return session.subscribe(topic,timeoutMs);
    if(!this.identity.trust[peer] || this.identity.trust[peer].blocked)throw new MeshError("UNAUTHENTICATED");
    const target=endpoint??this.endpoints.get(peer);if(!target)throw new MeshError("UNAVAILABLE");
    const s=tls.connect({...this.options(),...target,servername:undefined,checkServerIdentity:()=>undefined});
    this.sockets.add(s);
    s.once("close",()=>this.sockets.delete(s));
    s.on("error",()=>{});
    const timer=setTimeout(()=>s.destroy(Error("timeout")),timeoutMs);
    try {
      await new Promise<void>((resolve,reject)=>{s.once("secureConnect",resolve);s.once("error",reject);});
      this.peer(s,peer);const r=new Reader(s);await this.hello(r,s,peer);
      const f=frame("SUBSCRIBE",{topic});await write(s,f);
      const reply=await r.read();
      if(reply.reply_to!==f.id)throw new MeshError("INVALID_FRAME");
      if(reply.type==="ERROR")throw remoteError(reply);
      if(reply.type!=="ACK" || reply.body.status!=="accepted")throw new MeshError("INVALID_FRAME");
      return new EventSubscription(this,peer,topic,s,r);
    } catch(error) {s.destroy();throw error;} finally {clearTimeout(timer);}
  }
  async publish(topic:string,data:Json,timeoutMs=10000){
    if(typeof topic!=="string" || topic.length>128 || !topicName.test(topic))throw new MeshError("INVALID_ARGUMENT");
    const event=frame("EVENT",{topic,event_id:randomUUID(),data});encode(event);
    const outcomes:Record<string,{success:boolean;error?:string}>=Object.create(null);
    const subscribers=[...(this.subscriptions.get(topic)??new Map())];let next=0;
    const worker=async()=>{
      while(next<subscribers.length){
        const [socket,peer]=subscribers[next++];
        if(!this.allowed(peer,"event.subscribe:"+topic)){outcomes[peer]={success:false,error:"FORBIDDEN"};socket.destroy();continue;}
        try {
          await new Promise<void>((resolve,reject)=>{
            const timer=setTimeout(()=>reject(Error("timeout")),timeoutMs);
            write(socket,event).then(()=>{clearTimeout(timer);resolve();},error=>{clearTimeout(timer);reject(error);});
          });
          outcomes[peer]={success:true};
        }
        catch {outcomes[peer]={success:false,error:"UNAVAILABLE"};socket.destroy();}
      }
    };
    await Promise.all(Array.from({length:Math.min(8,subscribers.length)},()=>worker()));
    return outcomes;
  }
}
