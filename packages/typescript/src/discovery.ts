import { createSocket, type Socket } from "node:dgram";
import { networkInterfaces } from "node:os";
export const SERVICE="_googly-23._tcp.local.", GROUP="224.0.0.251", MDNS_PORT=5353, TTL=30;
const encName=(name:string):Buffer=>{
  const out:Buffer[]=[];
  for(const label of name.replace(/\.$/,"").toLowerCase().split(".")){
    const b=Buffer.from(label,"ascii"); if(!label || b.length>63) throw Error("DNS label");
    out.push(Buffer.from([b.length]),b);
  }
  return Buffer.concat([...out,Buffer.from([0])]);
};
const readName=(p:Buffer,offset:number):[string,number]=>{
  const labels:string[]=[], seen=new Set<number>();let pos=offset,end=-1;
  for(let i=0;i<32;i++){
    if(pos>=p.length) throw Error("DNS name");
    const n=p[pos]!;
    if(n===0)return [labels.join(".")+".",end<0?pos+1:end];
    if((n&0xc0)===0xc0){
      if(pos+1>=p.length)throw Error("DNS pointer");
      const ptr=((n&63)<<8)|p[pos+1]!;
      if(ptr>=p.length||seen.has(ptr))throw Error("DNS pointer");
      seen.add(ptr);if(end<0)end=pos+2;pos=ptr;continue;
    }
    if((n&0xc0)!==0||n>63||pos+1+n>p.length)throw Error("DNS label");
    const b=p.subarray(pos+1,pos+1+n);
    if([...b].some(c=>c>127))throw Error("DNS ascii");
    labels.push(b.toString("ascii").toLowerCase());pos+=n+1;
  }
  throw Error("DNS depth");
};
export function mdnsQuery():Buffer {
  const h=Buffer.alloc(12);h.writeUInt16BE(1,4);
  const tail=Buffer.alloc(4);tail.writeUInt16BE(12,0);tail.writeUInt16BE(1,2);
  return Buffer.concat([h,encName(SERVICE),tail]);
}
export interface Hint {id:string;host:string;port:number}
export function mdnsAnnouncement(id:string,host:string,port:number,goodbye=false):Buffer {
  if(!/^[0-9a-f]{64}$/.test(id)||!Number.isInteger(port)||port<1||port>65535)throw Error("peer");
  const inst="g-"+id.slice(0,40)+"."+SERVICE, hn="p-"+id.slice(0,32)+".local.";
  const records:Buffer[]=[];
  const rr=(owner:string,type:number,data:Buffer)=>{
    const h=Buffer.alloc(10);h.writeUInt16BE(type,0);h.writeUInt16BE(0x8001,2);h.writeUInt32BE(goodbye?0:TTL,4);h.writeUInt16BE(data.length,8);
    records.push(encName(owner),h,data);
  };
  rr(SERVICE,12,encName(inst));
  const srv=Buffer.alloc(6);srv.writeUInt16BE(port,4);rr(inst,33,Buffer.concat([srv,encName(hn)]));
  const values=[Buffer.from("v=1"),Buffer.from("id="+id)];
  rr(inst,16,Buffer.concat(values.flatMap(x=>[Buffer.from([x.length]),x])));
  const ip=host.split(".").map(Number);
  if(ip.length!==4||ip.some(x=>!Number.isInteger(x)||x<0||x>255))throw Error("IPv4");
  rr(hn,1,Buffer.from(ip));
  const head=Buffer.alloc(12);head.writeUInt16BE(0x8400,2);head.writeUInt16BE(4,6);
  return Buffer.concat([head,...records]);
}
export function parseMdns(p:Buffer):Hint[]{
  if(p.length<12||p.length>9000||!(p.readUInt16BE(2)&0x8000))throw Error("DNS packet");
  const counts=[p.readUInt16BE(4),p.readUInt16BE(6),p.readUInt16BE(8),p.readUInt16BE(10)];
  if(counts.reduce((a,b)=>a+b,0)>128)throw Error("DNS count");
  let pos=12;
  for(let i=0;i<counts[0]!;i++){[,pos]=readName(p,pos);if(pos+4>p.length)throw Error("DNS q");pos+=4;}
  const records=new Map<string,any>();
  for(let i=0;i<counts.slice(1).reduce((a,b)=>a+b,0);i++){
    const [owner,next]=readName(p,pos);pos=next;if(pos+10>p.length)throw Error("DNS rr");
    const type=p.readUInt16BE(pos)!,len=p.readUInt16BE(pos+8)!;pos+=10;
    if(len>9000||pos+len>p.length)throw Error("DNS rdata");
    const start=pos,data=p.subarray(pos,pos+len);pos+=len;
    if(type===12){const [target,end]=readName(p,start);if(end>pos)throw Error("PTR");records.set(owner+type,target);}
    else if(type===33&&len>=7){const [target,end]=readName(p,start+6);if(end>pos)throw Error("SRV");records.set(owner+type,{port:data.readUInt16BE(4),target});}
    else if(type===16){const values:string[]=[];for(let j=0;j<data.length;){const n=data[j++]!;if(j+n>data.length)throw Error("TXT");values.push(data.subarray(j,j+n).toString("ascii"));j+=n;}records.set(owner+type,values);}
    else if(type===1&&len===4)records.set(owner+type,[...data].join("."));
  }
  const out:Hint[]=[];
  for(const [key,target] of records){
    if(!key.toLowerCase().endsWith("12")||key.slice(0,-2).toLowerCase()!==SERVICE)continue;
    if(typeof target!=="string"||!target.toLowerCase().endsWith(SERVICE))continue;
    const srv=records.get(target+33),txt=records.get(target+16);
    if(!srv||!txt)continue;
    const props=new Map<string,string>();
    for(const v of txt) {const i=v.indexOf("=");if(i>0&&!props.has(v.slice(0,i)))props.set(v.slice(0,i),v.slice(i+1));}
    const id=props.get("id"),host=records.get(srv.target+1);
    if(props.get("v")!=="1"||!id||!/^[0-9a-f]{64}$/.test(id)||!host||srv.port<1||srv.port>65535)continue;
    out.push({id,host,port:srv.port});if(out.length>=256)break;
  }
  return out;
}
export class Discovery {
  private socket?:Socket;private peers=new Map<string,{hint:Hint;expires:number}>();
  private queryTimes=new Map<string,number>();
  constructor(private id:string,private host:string,private port:number){}
  async start(){
    const s=createSocket({type:"udp4",reuseAddr:true});this.socket=s;
    s.on("message",(msg,rinfo)=>{
      try{if(msg.equals(mdnsQuery())){
        const now=Date.now(),last=this.queryTimes.get(rinfo.address)??-Infinity;
        if(isPrivate(rinfo.address)&&now-last>=1000){this.queryTimes.set(rinfo.address,now);this.announce();
          if(this.queryTimes.size>256)for(const [address,time] of this.queryTimes)if(now-time>30000)this.queryTimes.delete(address);
        }
        return;
      }
        const now=Date.now();for(const hint of parseMdns(msg)){if(hint.host!==rinfo.address||!isPrivate(hint.host))continue;if(hint.id!==this.id&&(this.peers.has(hint.id)||this.peers.size<256))this.peers.set(hint.id,{hint,expires:now+TTL*1000});}
        if(this.peers.size>256)for(const [id,p] of this.peers)if(p.expires<=now)this.peers.delete(id);
      }catch{}
    });
    s.on("error",()=>{});
    await new Promise<void>((resolve,reject)=>{s.once("error",reject);s.bind(MDNS_PORT,"0.0.0.0",()=>{s.removeListener("error",reject);resolve();});});
    try{s.addMembership(GROUP,this.host);s.setMulticastInterface(this.host);s.setMulticastTTL(255);}catch(e){s.close();this.socket=undefined;throw e;}
    this.announce();s.send(mdnsQuery(),MDNS_PORT,GROUP);
  }
  private announce(goodbye=false){this.socket?.send(mdnsAnnouncement(this.id,this.host,this.port,goodbye),MDNS_PORT,GROUP);}
  async discover(timeoutMs=1000, trustedIds?:Set<string>){
    this.socket?.send(mdnsQuery(),MDNS_PORT,GROUP);
    await new Promise(r=>setTimeout(r,Math.min(10000,Math.max(0,timeoutMs))));
    const now=Date.now();for(const [id,p] of this.peers)if(p.expires<=now)this.peers.delete(id);
    return [...this.peers.values()].filter(p=>!trustedIds||trustedIds.has(p.hint.id)).map(p=>({...p.hint,expiresAt:p.expires}));
  }
  close(){if(this.socket){this.announce(true);this.socket.close();this.socket=undefined;}this.peers.clear();}
}
export function selectIPv4(host:string):string{
  if(host!=="0.0.0.0")return host;
  for(const list of Object.values(networkInterfaces()))for(const i of list??[])
    if(i.family==="IPv4"&&!i.internal&&isPrivate(i.address))return i.address;
  throw Error("Select a private IPv4 interface explicitly");
}
function isPrivate(ip:string){return /^(10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.|169\.254\.)/.test(ip);}
