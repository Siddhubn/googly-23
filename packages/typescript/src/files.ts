/** Safe deterministic files:1 manifest primitives. No file transfer is performed here. */
import { createHash } from "node:crypto";
import { lstat, readdir, open } from "node:fs/promises";
import { join } from "node:path";

export const CHUNK_SIZE = 65_536;
export const MAX_ENTRIES = 4096;
export const MAX_MANIFEST_BYTES = 512 * 1024;
const hash = (value: Uint8Array|string) => createHash("sha256").update(value).digest("hex");
const reserved = /^(con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\..*)?$/i;

export type FileEntry = {kind:"file";path:string;size:number;sha256:string;chunks:string[]};
export type DirectoryEntry = {kind:"dir";path:string};
export type FileManifest = {version:1;entries:Array<FileEntry|DirectoryEntry>};

export function validatePath(path:unknown):string {
  if(typeof path!=="string" || !path || path.includes("\0") || path.normalize("NFC")!==path ||
    path.startsWith("/") || path.includes("\\") || /^[A-Za-z]:/.test(path)) throw Error("unsafe path");
  for(const part of path.split("/")) {
    if(!part || part==="." || part===".." || /[. ]$/.test(part) || reserved.test(part) || /[\p{Cc}:]/u.test(part)) throw Error("unsafe path component");
    for(const character of part) {
      const point=character.codePointAt(0)!;
      if(point>=0xd800 && point<=0xdfff) throw Error("unpaired surrogate in path");
    }
  }
  return path;
}

/** RFC 8785-compatible for the restricted manifest value domain (strings, arrays, objects, safe integers). */
export function canonicalJson(value:unknown):Buffer {
  const emit=(v:unknown):string=>{
    if(v===null || typeof v==="boolean" || typeof v==="string") return JSON.stringify(v);
    if(typeof v==="number" && Number.isSafeInteger(v)) return String(v);
    if(Array.isArray(v)) return `[${v.map(emit).join(",")}]`;
    if(v && typeof v==="object") {
      const object=v as Record<string,unknown>;
      const keys=Object.keys(object).sort();
      return `{${keys.map(k=>`${JSON.stringify(k)}:${emit(object[k])}`).join(",")}}`;
    }
    throw Error("unsupported canonical JSON value");
  };
  return Buffer.from(emit(value),"utf8");
}

export async function buildManifest(root:string):Promise<FileManifest> {
  const rootInfo=await lstat(root);
  if(!rootInfo.isDirectory() || rootInfo.isSymbolicLink()) throw Error("root must be a real directory");
  const entries:Array<FileEntry|DirectoryEntry>=[];
  const folded=new Set<string>();
  const walk=async(directory:string,prefix=""):Promise<void>=>{
    const names=(await readdir(directory)).sort();
    for(const name of names) {
      const path=validatePath(prefix?`${prefix}/${name}`:name);
      const casefold=path.normalize("NFC").toLowerCase();
      if(folded.has(casefold)) throw Error("case-insensitive path collision");
      folded.add(casefold);
      const full=join(directory,name), info=await lstat(full);
      if(info.isSymbolicLink()) throw Error("symlink is not supported");
      if(info.isDirectory()) {
        entries.push({kind:"dir",path}); await walk(full,path);
      } else if(info.isFile()) {
        const fh=await open(full,"r",0o600);
        try {
          const whole=createHash("sha256"), chunks:string[]=[];
          let size=0;
          const buffer=Buffer.alloc(CHUNK_SIZE);
          for(;;) {
            const {bytesRead}=await fh.read(buffer,0,buffer.length,null);
            if(bytesRead===0) break;
            const block=buffer.subarray(0,bytesRead); whole.update(block); chunks.push(hash(block)); size+=bytesRead;
          }
          entries.push({kind:"file",path,size,sha256:whole.digest("hex"),chunks});
        } finally { await fh.close(); }
      } else throw Error("special file is not supported");
      if(entries.length>MAX_ENTRIES) throw Error("manifest entry limit");
    }
  };
  await walk(root);
  entries.sort((a,b)=>a.path<b.path?-1:a.path>b.path?1:0);
  const manifest:FileManifest={version:1,entries};
  if(canonicalJson(manifest).length>MAX_MANIFEST_BYTES) throw Error("manifest exceeds bounded single-page limit");
  return manifest;
}

export function validateManifest(value:unknown):asserts value is FileManifest {
  if(!value || typeof value!=="object" || Array.isArray(value)) throw Error("manifest shape");
  const m=value as Record<string,unknown>;
  if(Object.keys(m).sort().join(",")!=="entries,version" || m.version!==1 || !Array.isArray(m.entries) || m.entries.length>MAX_ENTRIES) throw Error("manifest shape");
  const paths=new Set<string>(), folded=new Set<string>(); let previous:string|undefined;
  for(const raw of m.entries) {
    if(!raw || typeof raw!=="object" || Array.isArray(raw)) throw Error("entry shape");
    const e=raw as Record<string,unknown>, path=validatePath(e.path);
    if(previous!==undefined && path<=previous) throw Error("entries must be uniquely sorted"); previous=path;
    const key=path.normalize("NFC").toLowerCase();
    if(paths.has(path)||folded.has(key)) throw Error("path collision"); paths.add(path);folded.add(key);
    if(e.kind==="dir") {
      if(Object.keys(e).sort().join(",")!=="kind,path") throw Error("directory entry shape");
    } else if(e.kind==="file") {
      if(Object.keys(e).sort().join(",")!=="chunks,kind,path,sha256,size" || !Number.isSafeInteger(e.size) || (e.size as number)<0 ||
        !Array.isArray(e.chunks) || e.chunks.length!==Math.ceil((e.size as number)/CHUNK_SIZE) ||
        !e.chunks.every(h=>typeof h==="string"&&/^[0-9a-f]{64}$/.test(h)) || typeof e.sha256!=="string" || !/^[0-9a-f]{64}$/.test(e.sha256)) throw Error("file entry shape");
    } else throw Error("entry kind");
  }
  for(const path of paths) {
    let parent=path.slice(0,path.lastIndexOf("/"));
    while(parent) {
      if(paths.has(parent) && !m.entries.some(raw=>{
        const e=raw as Record<string,unknown>; return e.path===parent && e.kind==="dir";
      })) throw Error("file cannot be a parent path");
      parent=parent.slice(0,parent.lastIndexOf("/"));
    }
  }
  if(canonicalJson(value).length>MAX_MANIFEST_BYTES) throw Error("manifest exceeds bounded single-page limit");
}

export function manifestDigest(manifest:FileManifest):string { validateManifest(manifest); return hash(canonicalJson(manifest)); }
