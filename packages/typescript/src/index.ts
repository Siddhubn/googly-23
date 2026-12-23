import * as tls from "node:tls";
import { constants as cryptoConstants } from "node:crypto";
import { isIP } from "node:net";
import { Discovery, selectIPv4 } from "./discovery.js";
import { randomUUID, X509Certificate } from "node:crypto";
import { Identity, digest, type Invitation } from "./identity.js";
import { decode, encode, MAX, type Frame } from "./wire.js";
export { buildManifest, canonicalJson, manifestDigest, validateManifest, validatePath, CHUNK_SIZE } from "./files.js";
export type { FileManifest, FileEntry, DirectoryEntry } from "./files.js";
export type { Invitation } from "./identity.js";
export type Json = null|boolean|number|string|Json[]|{[key:string]:Json};
export class MeshError extends Error {constructor(public code:string){super(code);}}
function frame(type:string,body:Record<string,any>,extra:Partial<Frame>={}):Frame {
  return {v:1,id:randomUUID(),type,body,...extra};
}
function payload(v:Json|Uint8Array) {
  return v instanceof Uint8Array ? {kind:"binary",data:Buffer.from(v).toString("base64")} : {kind:"json",data:v};
}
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
  constructor(socket:tls.TLSSocket){this.it=socket[Symbol.asyncIterator]();}
  async read():Promise<Frame>{
    while(this.buf.length<4 || this.buf.length<4+this.buf.readUInt32BE(0)) {
      if(this.buf.length>=4 && (this.buf.readUInt32BE(0)<1 || this.buf.readUInt32BE(0)>MAX)) throw Error("length");
      const n=await this.it.next(); if(n.done) throw Error("EOF");
      this.buf=Buffer.concat([this.buf,n.value]);
      if(this.buf.length>MAX+4+65536) throw Error("buffer");
    }
    const n=this.buf.readUInt32BE(0)+4;
    const out=decode(this.buf.subarray(0,n)); this.buf=this.buf.subarray(n); return out;
  }
}
function write(s:tls.TLSSocket,f:Frame):Promise<void>{
  return new Promise((resolve,reject)=>s.write(encode(f),e=>e?reject(e):resolve()));
}
export class Mesh {
  private server?:tls.Server;
  private discovery?:Discovery;
  private endpoints=new Map<string,{host:string;port:number}>();
  private readonly lan:boolean;
  private sockets=new Set<tls.TLSSocket>();
  private inbox:Array<{peer:string;value:Json|Uint8Array}>=[];
  private seen=new Map<string,number>();
  private handler?: (peer:string,value:Json|Uint8Array)=>Promise<Json|Uint8Array>;
  private rpcHandlers=new Map<string,(peer:string,params:Json)=>Promise<Json>>();
  private capabilityMap=new Map<string,{name:string;version:string;description:string;streaming:boolean;available:boolean}>();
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
  private options() {
    return {key:this.identity.pem,cert:this.identity.cert,ca:Object.values(this.identity.trust).filter(x=>!x.blocked).map(x=>x.certificate_pem),
      secureOptions:cryptoConstants.SSL_OP_NO_TICKET,minVersion:"TLSv1.3" as const,maxVersion:"TLSv1.3" as const,ALPNProtocols:["googly-23/1"],rejectUnauthorized:true};
  }
  private refresh(){this.server?.setSecureContext(this.options());}
  async start(){
    if(this.server) return this;
    const s=tls.createServer({...this.options(),requestCert:true,handshakeTimeout:5000},socket=>{
      if(this.sockets.size>=32){socket.destroy();return;}
      this.sockets.add(socket); socket.on("error",()=>{}); socket.once("close",()=>this.sockets.delete(socket));
      socket.setTimeout(15000,()=>socket.destroy());
      void this.accept(socket).catch(()=>{}).finally(()=>socket.destroy());
    });
    s.on("tlsClientError",()=>{});
    await new Promise<void>((resolve,reject)=>{s.once("error",reject);s.listen(this.port,this.host,()=>{s.removeListener("error",reject);resolve();});});
    this.server=s; this.port=(s.address() as import("node:net").AddressInfo).port; return this;
  }
  async close(){
    this.discovery?.close();this.discovery=undefined;
    for(const s of this.sockets) s.destroy();
    const server=this.server; this.server=undefined;
    if(server) await new Promise<void>(resolve=>server.close(()=>resolve()));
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
    const h=frame("HELLO",{peer_id:this.id,min_version:1,max_version:1,extensions:{},max_frame:MAX});
    await write(s,h); const other=await r.read(); const b=other.body;
    if(other.type!=="HELLO" || b.peer_id!==peer || b.min_version!==1 || b.max_version!==1 ||
      !b.extensions || Object.keys(b.extensions).length || !Number.isInteger(b.max_frame) || b.max_frame<65536 || b.max_frame>MAX) throw Error("hello");
    await write(s,frame("HELLO_ACK",{version:1,extensions:{},max_frame:b.max_frame},{reply_to:other.id}));
    const ack=await r.read();
    if(ack.type!=="HELLO_ACK" || ack.reply_to!==h.id || ack.body.version!==1 || ack.body.max_frame!==MAX ||
      !ack.body.extensions || Object.keys(ack.body.extensions).length) throw Error("ack");
  }
  private async accept(s:tls.TLSSocket){
    const peer=this.peer(s),r=new Reader(s); await this.hello(r,s,peer);
    const f=await r.read(),action=f.type==="MESSAGE"?"message.receive":f.type==="REQUEST"?"message.request":f.type==="CAP_LIST"?"capability.list":f.type==="RPC_REQUEST"?"rpc.invoke:"+String(f.body.method??""):"";
    if(!action || !this.identity.trust[peer]?.grants.includes(action)){
      await write(s,frame("ERROR",{code:"FORBIDDEN",message:"Operation denied",retryable:false},{reply_to:f.id}));return;
    }
    if(f.type==="CAP_LIST"){
      if(Object.keys(f.body).some(k=>k!=="filter") || f.body.filter!==undefined&&typeof f.body.filter!=="string")throw Error("body");
      const prefix=f.body.filter??"",items=[...this.capabilityMap.values()].filter(c=>c.name.startsWith(prefix));
      await write(s,frame("CAP_RESULT",{items},{reply_to:f.id}));return;
    }
    if(f.type==="RPC_REQUEST"){
      if(Object.keys(f.body).sort().join(",")!=="method,params,streaming,timeout_ms"||f.body.streaming!==false||
         !Number.isInteger(f.body.timeout_ms)||f.body.timeout_ms<1||f.body.timeout_ms>120000)throw Error("body");
      const fn=this.rpcHandlers.get(f.body.method);
      if(!fn){await write(s,frame("ERROR",{code:"NOT_FOUND",message:"Capability unavailable",retryable:false},{reply_to:f.id}));return;}
      const result=await fn(peer,f.body.params);
      await write(s,frame("RPC_RESULT",{value:result},{reply_to:f.id}));return;
    }
    const required=f.type==="MESSAGE"?["kind","data","ack"]:["kind","data","timeout_ms"];
    if(Object.keys(f.body).length!==3 || required.some(k=>!Object.hasOwn(f.body,k)) || f.reply_to || f.stream || f.seq!==undefined) throw Error("body");
    const value=unpack(f.body);
    if(f.type==="MESSAGE"){
      if(typeof f.body.ack!=="boolean") throw Error("ack");
      const now=Date.now();
      while(this.seen.size && now-this.seen.values().next().value!>300000) this.seen.delete(this.seen.keys().next().value!);
      const key=peer+f.id,duplicate=this.seen.has(key);
      if(!duplicate){
        if(this.inbox.length>=128) throw new MeshError("BUSY");
        this.inbox.push({peer,value}); this.seen.set(key,Date.now());
        if([...this.seen.keys()].filter(k=>k.startsWith(peer)).length>4096){
          const oldest=[...this.seen.keys()].find(k=>k.startsWith(peer)); if(oldest) this.seen.delete(oldest);
        }
        if(this.seen.size>32768) this.seen.delete(this.seen.keys().next().value!);
      }
      if(f.body.ack) await write(s,frame("ACK",{status:duplicate?"duplicate":"accepted"},{reply_to:f.id}));
    } else {
      if(!this.handler || !Number.isInteger(f.body.timeout_ms) || f.body.timeout_ms<1 || f.body.timeout_ms>120000) throw Error("request");
      const result=await this.handler(peer,value);
      if(!s.destroyed) await write(s,frame("RESPONSE",payload(result),{reply_to:f.id}));
    }
  }
  receive(){return this.inbox.shift();}
  registerRpc(method:string,handler:(peer:string,params:Json)=>Promise<Json>,options:{version?:string;description?:string}={}){
    if(!/^[a-z0-9_-]+(?:\.[a-z0-9_-]+)*$/.test(method)||this.rpcHandlers.has(method))throw Error("method");
    this.rpcHandlers.set(method,handler);
    this.capabilityMap.set(method,{name:method,version:options.version??"1",description:options.description??"",streaming:false,available:true});
  }
  async capabilities(peer:string,endpoint?:{host:string;port:number},filter?:string,timeoutMs=10000){
    const f=frame("CAP_LIST",filter===undefined?{}:{filter});
    const r=await this.exchange(peer,endpoint,f,timeoutMs);
    if(r?.type!=="CAP_RESULT"||!Array.isArray(r.body.items))throw new MeshError("INVALID_FRAME");
    return r.body.items;
  }
  async invoke(peer:string,method:string,params:Json,endpoint?:{host:string;port:number},timeoutMs=10000):Promise<Json>{
    const f=frame("RPC_REQUEST",{method,params,timeout_ms:timeoutMs,streaming:false});
    const r=await this.exchange(peer,endpoint,f,timeoutMs);
    if(r?.type!=="RPC_RESULT"||Object.keys(r.body).join(",")!=="value")throw new MeshError("INVALID_FRAME");
    return r.body.value;
  }
  onRequest(handler:(peer:string,value:Json|Uint8Array)=>Promise<Json|Uint8Array>){this.handler=handler;}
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
      if(reply.type==="ERROR") throw new MeshError(reply.body.code);
      return reply;
    } finally {clearTimeout(timer);this.sockets.delete(s);s.destroy();}
  }
  async send(peer:string,value:Json|Uint8Array,endpoint:{host:string;port:number}|undefined=undefined,opts:{ack?:boolean;timeoutMs?:number}={}){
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
    const reply=await this.exchange(peer,endpoint,frame("REQUEST",{...payload(value),timeout_ms:timeoutMs}),timeoutMs);
    if(reply?.type!=="RESPONSE") throw new MeshError("INVALID_FRAME");
    return unpack(reply.body);
  }
}
