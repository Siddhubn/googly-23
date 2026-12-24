export const MAX = 1048576;
const types = new Set("HELLO HELLO_ACK PING PONG CLOSE MESSAGE REQUEST RESPONSE ACK ERROR CANCEL SUBSCRIBE UNSUBSCRIBE EVENT CAP_LIST CAP_RESULT RPC_REQUEST RPC_RESULT STREAM_OPEN STREAM_CREDIT STREAM_DATA STREAM_END FILE_OFFER FILE_PAGE FILE_ACCEPT FILE_CHUNK FILE_COMMIT FILE_RESULT".split(" "));
const uuid = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
export interface Frame {v:1; id:string; type:string; body:Record<string, any>; reply_to?:string; stream?:string; seq?:number}
function strictJson(s:string):any {
  let i=0;
  const ws=()=>{while (/\s/.test(s[i] ?? "") && i<s.length) {if (!" \r\n\t".includes(s[i])) throw Error("whitespace"); i++;}};
  const str=():string=>{
    const start=i++;
    while(i<s.length) {const c=s[i++]; if(c==="\\") {i++; continue;} if(c==='"') {
      const v=JSON.parse(s.slice(start,i)) as string;
      if (!v.isWellFormed()) throw Error("unicode");
      return v;
    }}
    throw Error("string");
  };
  const value=(depth:number):any=>{
    ws(); const c=s[i];
    if(c==='"') return str();
    if(c==="{" || c==="[") {
      if(depth>=32) throw Error("depth");
      i++; ws(); const obj:Record<string,any>=Object.create(null); const arr:any[]=[];
      const end=c==="{"?"}":"]";
      if(s[i]===end){i++;return c==="{"?obj:arr;}
      for(;;) {
        if(c==="{") {
          ws(); if(s[i]!=='"') throw Error("key"); const k=str();
          if(Object.hasOwn(obj,k)) throw Error("duplicate");
          ws(); if(s[i++]!==":") throw Error("colon"); obj[k]=value(depth+1);
        } else arr.push(value(depth+1));
        ws(); const sep=s[i++]; if(sep===end) break; if(sep!==",") throw Error("separator");
      }
      return c==="{"?obj:arr;
    }
    const m=/^(?:true|false|null|-?(?:0|[1-9]\d*)(?:\.\d+)?(?:[eE][+-]?\d+)?)/.exec(s.slice(i));
    if(!m) throw Error("value"); i+=m[0].length;
    const n=JSON.parse(m[0]); if(typeof n==="number" && (!Number.isFinite(n)||Math.abs(n)>Number.MAX_SAFE_INTEGER)) throw Error("number");
    return n;
  };
  const result=value(0); ws(); if(i!==s.length) throw Error("trailing"); return result;
}
function validate(o:any):Frame {
  if(!o || Array.isArray(o) || typeof o!=="object" || o.v!==1 || (typeof o.id!=="string" || !uuid.test(o.id)) || !types.has(o.type) ||
    !o.body || Array.isArray(o.body) || typeof o.body!=="object" ||
    Object.keys(o).some(k=>!["v","id","type","body","reply_to","stream","seq"].includes(k))) throw Error("envelope");
  for(const k of ["id","reply_to","stream"]) if(k in o && (typeof o[k]!=="string" || !uuid.test(o[k]))) throw Error("uuid");
  if("seq" in o && (!Number.isSafeInteger(o.seq)||o.seq<0)) throw Error("seq");
  return o;
}
export function decode(raw:Buffer):Frame {
  if(raw.length<5 || raw.length>MAX+4 || raw.readUInt32BE(0)!==raw.length-4) throw Error("length");
  const s=new TextDecoder("utf-8",{fatal:true,ignoreBOM:true}).decode(raw.subarray(4));
  const f=validate(strictJson(s));
  if(raw.length-4>65536 && !["MESSAGE","REQUEST","RESPONSE","RPC_REQUEST","RPC_RESULT","EVENT","CAP_RESULT","STREAM_DATA","FILE_OFFER","FILE_ACCEPT","FILE_CHUNK"].includes(f.type)) throw Error("control frame");
  return f;
}
export function encode(f:Frame):Buffer {
  const s=JSON.stringify(f, (_k,v)=>{if(typeof v==="number" && (!Number.isFinite(v)||Math.abs(v)>Number.MAX_SAFE_INTEGER)) throw Error("number"); if(["undefined","function","bigint","symbol"].includes(typeof v)) throw Error("value"); return v;});
  const b=Buffer.from(s); if(b.length>MAX) throw Error("length");
  const h=Buffer.alloc(4); h.writeUInt32BE(b.length); const raw=Buffer.concat([h,b]); decode(raw); return raw;
}
