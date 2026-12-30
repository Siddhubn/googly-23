/** Private staging and verified chunk storage for the files:1 extension. */
import { createHash } from "node:crypto";
import { constants } from "node:fs";
import { mkdir, lstat, readFile, open, rm, rename, readdir, readlink } from "node:fs/promises";
import { join, resolve, sep } from "node:path";
import { CHUNK_SIZE, type FileManifest, type FileEntry, validateManifest } from "./files.js";
import { MeshError } from "./index.js";

export const transferId=/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
export const inboxName=/^[a-z0-9_-]{1,64}$/;
const hash=(data:Uint8Array)=>createHash("sha256").update(data).digest("hex");
export type Missing={path:string;ranges:[number,number][]};

export async function configureInbox(name:string,root:string,cleanup=true){
  if(!inboxName.test(name) || process.platform!=="linux")throw new MeshError("INVALID_ARGUMENT");
  const path=resolve(root);
  await mkdir(path,{recursive:true,mode:0o700});
  const info=await lstat(path);
  if(!info.isDirectory()||info.isSymbolicLink()||(info.mode&0o077))throw new MeshError("FORBIDDEN");
  const stage=join(path,".googly23-staging");
  await mkdir(stage,{recursive:true,mode:0o700});
  const staging=await lstat(stage);
  if(!staging.isDirectory()||staging.isSymbolicLink()||(staging.mode&0o077))throw new MeshError("FORBIDDEN");
  if(cleanup)for(const child of await readdir(stage)){
    if(!transferId.test(child))continue;
    const path=join(stage,child),info=await lstat(path);
    if(info.isDirectory()&&!info.isSymbolicLink()&&Date.now()-info.mtimeMs>86400000)await rm(path,{recursive:true,force:true});
  }
  return path;
}

export async function missingChunks(stage:string,manifest:FileManifest):Promise<Missing[]>{
  const missing:Missing[]=[];
  let directory;
  try{directory=await open(stage,constants.O_RDONLY|constants.O_DIRECTORY|constants.O_NOFOLLOW);}
  catch{throw new MeshError("INTEGRITY_FAILED");}
  try{
    for(const [entryIndex,entry] of manifest.entries.entries()){
      if(entry.kind!=="file")continue;
      const ranges:[number,number][]=[];let start:number|undefined;
      for(const [index,digest] of entry.chunks.entries()){
        const path=join("/proc/self/fd",String(directory.fd),`${entryIndex}-${index}`);
        const expected=Math.min(CHUNK_SIZE,entry.size-index*CHUNK_SIZE);
        let good=false;
        try{
          const file=await open(path,constants.O_RDONLY|constants.O_NOFOLLOW|constants.O_NONBLOCK);
          try{
            const info=await file.stat();
            if(info.isFile()&&info.size===expected){
              const data=Buffer.alloc(expected+1);let length=0;
              while(length<data.length){
                const result=await file.read(data,length,data.length-length,null);
                if(!result.bytesRead)break;
                length+=result.bytesRead;
              }
              good=length===expected&&hash(data.subarray(0,length))===digest;
            }
          }finally{await file.close();}
        }catch(error){
          if(!["ENOENT","ELOOP","ENOTDIR"].includes((error as NodeJS.ErrnoException).code??""))throw new MeshError("INTEGRITY_FAILED");
        }
        if(!good){
          try{await rm(path,{force:true});}catch{throw new MeshError("INTEGRITY_FAILED");}
          if(start===undefined)start=index;
        }else if(start!==undefined){ranges.push([start,index]);start=undefined;}
      }
      if(start!==undefined)ranges.push([start,entry.chunks.length]);
      if(ranges.length)missing.push({path:entry.path,ranges});
    }
  }finally{await directory.close();}
  return missing;
}

async function aggregateUsage(roots:string[]){
  let total=0,inspected=0;
  const visited=new Set<string>();
  for(const root of roots){
    const canonical=resolve(root);
    if(visited.has(canonical))continue;
    visited.add(canonical);
    for(const name of await readdir(root)){
      if(++inspected>8192)throw new MeshError("RESOURCE_EXHAUSTED");
      const child=join(root,name);
      if(name===".googly23-staging"){
        const info=await lstat(child);
        if(!info.isDirectory()||info.isSymbolicLink())throw new MeshError("RESOURCE_EXHAUSTED");
        for(const stageName of await readdir(child)){
          if(++inspected>8192)throw new MeshError("RESOURCE_EXHAUSTED");
          if(!transferId.test(stageName))continue;
          const stage=join(child,stageName),stageInfo=await lstat(stage);
          if(!stageInfo.isDirectory()||stageInfo.isSymbolicLink())throw new MeshError("RESOURCE_EXHAUSTED");
          let meta:{total?:unknown};
          try{meta=JSON.parse(await readFile(join(stage,"meta.json"),"utf8"));}
          catch{throw new MeshError("RESOURCE_EXHAUSTED");}
          if(!Number.isSafeInteger(meta.total)||(meta.total as number)<0||(meta.total as number)>1024**3)throw new MeshError("RESOURCE_EXHAUSTED");
          total+=meta.total as number;
        }
      }else if(transferId.test(name)){
        const info=await lstat(child);
        if(!info.isDirectory()||info.isSymbolicLink())throw new MeshError("RESOURCE_EXHAUSTED");
        const pending=[child];
        while(pending.length){
          const directory=pending.pop()!;
          for(const item of await readdir(directory)){
            if(++inspected>8192)throw new MeshError("RESOURCE_EXHAUSTED");
            const path=join(directory,item),entry=await lstat(path);
            if(entry.isSymbolicLink())throw new MeshError("RESOURCE_EXHAUSTED");
            if(entry.isDirectory())pending.push(path);
            else if(entry.isFile())total+=entry.size;
            else throw new MeshError("RESOURCE_EXHAUSTED");
          }
        }
      }
      if(total>1024**3)return total;
    }
  }
  return total;
}

export async function prepare(root:string,peer:string,id:string,inbox:string,manifest:FileManifest,digest:string,roots:string[]=[root]){
  validateManifest(manifest);
  const total=manifest.entries.reduce((n,e)=>n+(e.kind==="file"?e.size:0),0);
  if(total>1024**3)throw new MeshError("RESOURCE_EXHAUSTED");
  const stage=join(root,".googly23-staging",id);
  const meta={owner:peer,transfer_id:id,manifest_sha256:digest,inbox,total};
  let created=true;
  try {
    await mkdir(stage,{mode:0o700});
    const file=await open(join(stage,"meta.json"),constants.O_WRONLY|constants.O_CREAT|constants.O_EXCL|constants.O_NOFOLLOW,0o600);
    try {await file.writeFile(JSON.stringify(meta));await file.sync();}finally{await file.close();}
  } catch(error){
    if((error as NodeJS.ErrnoException).code!=="EEXIST")throw error;
    created=false;
    const info=await lstat(stage);if(!info.isDirectory()||info.isSymbolicLink()||(info.mode&0o077))throw new MeshError("CONFLICT");
    let previous;
    try {previous=JSON.parse(await readFile(join(stage,"meta.json"),"utf8"));}
    catch {throw new MeshError("CONFLICT");}
    if(JSON.stringify(previous)!==JSON.stringify(meta))throw new MeshError("CONFLICT");
  }
  let reservations=0,ownerCount=0;
  for(const name of await readdir(join(root,".googly23-staging"))){
    if(name===id)continue;
    try {const previous=JSON.parse(await readFile(join(root,".googly23-staging",name,"meta.json"),"utf8"));
      if(Number.isSafeInteger(previous.total)&&previous.total>=0)reservations+=previous.total;
      if(previous.owner===peer)ownerCount++;
    }catch {}
  }
  let aggregate:number;
  try{aggregate=await aggregateUsage(roots);}catch(error){if(created)await rm(stage,{recursive:true,force:true});throw error instanceof MeshError?error:new MeshError("UNAVAILABLE");}
  if(reservations+total>1024**3||aggregate>1024**3||ownerCount>=2){if(created)await rm(stage,{recursive:true,force:true});throw new MeshError("RESOURCE_EXHAUSTED");}
  return {stage,missing:await missingChunks(stage,manifest)};
}

export async function storeChunk(stage:string,manifest:FileManifest,path:string,index:number,data:Buffer,digest:string){
  const entryIndex=manifest.entries.findIndex(e=>e.kind==="file"&&e.path===path);
  if(entryIndex<0)throw new MeshError("INVALID_ARGUMENT");
  const entry=manifest.entries[entryIndex] as FileEntry;
  if(!Number.isSafeInteger(index)||index<0||index>=entry.chunks.length||data.length!==Math.min(CHUNK_SIZE,entry.size-index*CHUNK_SIZE)||
    digest!==entry.chunks[index]||hash(data)!==digest)throw new MeshError("INTEGRITY_FAILED");
  let directory;
  try {directory=await open(stage,constants.O_RDONLY|constants.O_DIRECTORY|constants.O_NOFOLLOW);}
  catch {throw new MeshError("INTEGRITY_FAILED");}
  try {
    const target=join("/proc/self/fd",String(directory.fd),`${entryIndex}-${index}`);
    let file;
    try {file=await open(target,constants.O_WRONLY|constants.O_CREAT|constants.O_EXCL|constants.O_NOFOLLOW,0o600);}
    catch(error){
      if((error as NodeJS.ErrnoException).code!=="EEXIST")throw error;
      let existing;
      try {
        existing=await open(target,constants.O_RDONLY|constants.O_NOFOLLOW|constants.O_NONBLOCK);
        const info=await existing.stat();
        if(!info.isFile()||info.size!==data.length)throw new MeshError("INTEGRITY_FAILED");
        const old=Buffer.alloc(data.length+1);
        let length=0;
        while(length<old.length){
          const read=await existing.read(old,length,old.length-length,length);
          if(!read.bytesRead)break;
          length+=read.bytesRead;
        }
        if(length!==data.length||hash(old.subarray(0,length))!==digest)throw new MeshError("INTEGRITY_FAILED");
      }catch{throw new MeshError("INTEGRITY_FAILED");}
      finally{await existing?.close();}
      return "duplicate" as const;
    }
    try {await file.writeFile(data);await file.sync();}finally{await file.close();}
    return "accepted" as const;
  }finally{await directory.close();}
}

export async function commit(root:string,stage:string,manifest:FileManifest,id:string){
  if((await missingChunks(stage,manifest)).length)throw new MeshError("CONFLICT");
  let stageDirectory;
  try{stageDirectory=await open(stage,constants.O_RDONLY|constants.O_DIRECTORY|constants.O_NOFOLLOW);}
  catch{throw new MeshError("INTEGRITY_FAILED");}
  try{await commitFromStage(root,stage,stageDirectory.fd,manifest,id);}
  finally{await stageDirectory.close();}
}

async function commitFromStage(root:string,stage:string,stageFd:number,manifest:FileManifest,id:string){
  let rootDirectory;
  try{rootDirectory=await open(root,constants.O_RDONLY|constants.O_DIRECTORY|constants.O_NOFOLLOW);}
  catch{throw new MeshError("INTEGRITY_FAILED");}
  try {
    const target=join("/proc/self/fd",String(rootDirectory.fd),id);
    try {await lstat(target);throw new MeshError("CONFLICT");}
    catch(error){if((error as NodeJS.ErrnoException).code!=="ENOENT")throw error;}
    const output=join("/proc/self/fd",String(stageFd),"output");
    await mkdir(output,{mode:0o700});
    const outputDirectory=await open(output,constants.O_RDONLY|constants.O_DIRECTORY|constants.O_NOFOLLOW);
    try {
      try {
        for(const [entryIndex,entry] of manifest.entries.entries()){
          const parts=entry.path.split("/");
          const parent=await openOutputDirectory(outputDirectory.fd,entry.kind==="dir"?parts:parts.slice(0,-1));
          try {
            if(entry.kind==="dir")continue;
            const path=join("/proc/self/fd",String(parent.fd),parts.at(-1)!);
            const file=await open(path,constants.O_WRONLY|constants.O_CREAT|constants.O_EXCL|constants.O_NOFOLLOW,0o600);
            const whole=createHash("sha256");let size=0;
            try {for(const index of entry.chunks.keys()){
              const expected=Math.min(CHUNK_SIZE,entry.size-index*CHUNK_SIZE);
              const chunkPath=join("/proc/self/fd",String(stageFd),`${entryIndex}-${index}`);
              let chunk;
              try{chunk=await open(chunkPath,constants.O_RDONLY|constants.O_NOFOLLOW|constants.O_NONBLOCK);}
              catch{throw new MeshError("INTEGRITY_FAILED");}
              let block:Buffer;
              try{
                const info=await chunk.stat();
                if(!info.isFile()||info.size!==expected)throw new MeshError("INTEGRITY_FAILED");
                block=Buffer.alloc(expected+1);let length=0;
                while(length<block.length){
                  const result=await chunk.read(block,length,block.length-length,null);
                  if(!result.bytesRead)break;
                  length+=result.bytesRead;
                }
                if(length!==expected||hash(block.subarray(0,length))!==entry.chunks[index])throw new MeshError("INTEGRITY_FAILED");
              }catch{throw new MeshError("INTEGRITY_FAILED");
              }finally{await chunk.close();}
              whole.update(block.subarray(0,expected));size+=expected;
              let written=0;
              while(written<expected){
                const result=await file.write(block,written,expected-written,null);
                if(!result.bytesWritten)throw new MeshError("UNAVAILABLE");
                written+=result.bytesWritten;
              }
            }await file.sync();}finally{await file.close();}
            if(size!==entry.size||whole.digest("hex")!==entry.sha256)throw new MeshError("INTEGRITY_FAILED");
          }finally{await parent.close();}
        }
        const current=await lstat(output),opened=await outputDirectory.stat();
        if(!current.isDirectory()||current.dev!==opened.dev||current.ino!==opened.ino)throw new MeshError("INTEGRITY_FAILED");
        await rename(output,target);
        await rootDirectory.sync();
      }catch(error){await rm(output,{recursive:true,force:true});throw error;}
    }finally{await outputDirectory.close();}
  }finally{await rootDirectory.close();}
  await rm(stage,{recursive:true,force:true});
}

async function openOutputDirectory(outputFd:number,parts:string[]){
  let current=await open(join("/proc/self/fd",String(outputFd)),constants.O_RDONLY|constants.O_DIRECTORY);
  try{
    for(const part of parts){
      const path=join("/proc/self/fd",String(current.fd),part);
      try{await mkdir(path,{mode:0o700});}
      catch(error){if((error as NodeJS.ErrnoException).code!=="EEXIST")throw error;}
      const next=await open(path,constants.O_RDONLY|constants.O_DIRECTORY|constants.O_NOFOLLOW);
      await current.close();current=next;
    }
    return current;
  }catch(error){await current.close();throw error instanceof MeshError?error:new MeshError("INTEGRITY_FAILED");}
}

export async function sourceChunk(root:string,path:string,index:number,size:number){
  const base=resolve(root),full=join(base,...path.split("/"));
  const info=await lstat(full);if(!info.isFile()||info.isSymbolicLink())throw new MeshError("INVALID_ARGUMENT");
  const file=await open(full,constants.O_RDONLY|constants.O_NOFOLLOW);
  try {
    const actual=await readlink(`/proc/self/fd/${file.fd}`);
    if(actual!==base && !actual.startsWith(base+sep))throw new MeshError("FORBIDDEN");
    const data=Buffer.alloc(size),read=await file.read(data,0,size,index*CHUNK_SIZE);
    if(read.bytesRead!==size)throw new MeshError("INTEGRITY_FAILED");
    return data;
  } finally {await file.close();}
}
