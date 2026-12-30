"""Bounded, resumable files:1 transfer on explicitly approved local inboxes."""
from __future__ import annotations

import asyncio
import base64
import hashlib
import inspect
import json
import os
from pathlib import Path
import re
import shutil
import stat
import sys
import time
import uuid

from .files import CHUNK_SIZE, MAX_MANIFEST_BYTES, canonical_json, build_manifest, manifest_digest, validate_manifest
from .mesh import MeshError, frame, remote_error
from .wire import encode, read_frame, read_frame_sized

_UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}\Z")
_INBOX = re.compile(r"[a-z0-9_-]{1,64}\Z")
_PAGE_BYTES=32768


class FileTransfer:
    """A cancellable sender task with a snapshot of verified byte progress."""
    def __init__(self, mesh, peer, root, inbox, *, endpoint=None, transfer_id=None, timeout=120):
        self.transfer_id=transfer_id or str(uuid.uuid4())
        self._cancel=asyncio.Event()
        self._progress={"transfer_id":self.transfer_id,"stage":"manifest","verified_bytes":0,"total_bytes":0}
        self._task=asyncio.create_task(send_file(mesh,peer,root,inbox,endpoint=endpoint,
            transfer_id=self.transfer_id,timeout=timeout,_progress=self._progress,_cancel=self._cancel))
    def progress(self):
        return dict(self._progress)
    async def wait(self):
        return await self._task
    async def cancel(self):
        self._cancel.set()
        try:
            await self._task
        except MeshError as exc:
            if exc.code != "CANCELLED":
                raise


def configure_inbox(mesh, name, root, accept):
    if sys.platform != "linux":
        raise MeshError("UNSUPPORTED_OPERATION")
    if not isinstance(name,str) or not _INBOX.fullmatch(name) or not callable(accept):
        raise MeshError("INVALID_ARGUMENT")
    path=Path(root).absolute()
    path.mkdir(mode=0o700,parents=True,exist_ok=True)
    if path.is_symlink() or not path.is_dir() or path.stat().st_mode & 0o077:
        raise MeshError("FORBIDDEN")
    stage=path/".googly23-staging"
    stage.mkdir(mode=0o700,exist_ok=True)
    if stage.is_symlink() or stage.stat().st_mode & 0o077:
        raise MeshError("FORBIDDEN")
    if not mesh.file_active:
        for child in stage.iterdir():
            if _UUID.fullmatch(child.name) and child.is_dir() and not child.is_symlink() and time.time()-child.stat().st_mtime>86400:
                shutil.rmtree(child)
    mesh.file_inboxes[name]=(path,accept)


def _missing(stage, manifest):
    missing=[]
    try:
        stage_fd=os.open(stage,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    except OSError as exc:
        raise MeshError("INTEGRITY_FAILED") from exc
    try:
        for entry_index, entry in enumerate(manifest["entries"]):
            if entry["kind"] != "file":
                continue
            start=None
            ranges=[]
            for index,digest in enumerate(entry["chunks"]):
                name=f"{entry_index}-{index}"
                expected=min(CHUNK_SIZE,entry["size"]-index*CHUNK_SIZE)
                good=False
                try:
                    fd=os.open(name,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=stage_fd)
                    with os.fdopen(fd,"rb") as stream:
                        info=os.fstat(stream.fileno())
                        if stat.S_ISREG(info.st_mode) and info.st_size==expected:
                            data=stream.read(expected+1)
                            good=len(data)==expected and hashlib.sha256(data).hexdigest()==digest
                except OSError:
                    pass
                if not good:
                    try: os.unlink(name,dir_fd=stage_fd)
                    except FileNotFoundError: pass
                    except OSError as exc: raise MeshError("INTEGRITY_FAILED") from exc
                    if start is None: start=index
                elif start is not None:
                    ranges.append([start,index]);start=None
            if start is not None:
                ranges.append([start,len(entry["chunks"])])
            if ranges:
                missing.append({"path":entry["path"],"ranges":ranges})
    finally:
        os.close(stage_fd)
    return missing


def _aggregate_usage(roots):
    total=0
    visited=set()
    inspected=0
    for root in roots:
        canonical=root.resolve()
        if canonical in visited: continue
        visited.add(canonical)
        for child in root.iterdir():
            inspected+=1
            if inspected>8192: raise MeshError("RESOURCE_EXHAUSTED")
            if child.name==".googly23-staging":
                if child.is_symlink() or not child.is_dir(): raise MeshError("RESOURCE_EXHAUSTED")
                for stage in child.iterdir():
                    inspected+=1
                    if inspected>8192: raise MeshError("RESOURCE_EXHAUSTED")
                    if not _UUID.fullmatch(stage.name): continue
                    if stage.is_symlink() or not stage.is_dir(): raise MeshError("RESOURCE_EXHAUSTED")
                    try:
                        meta=json.loads((stage/"meta.json").read_text())
                        amount=meta["total"]
                    except (OSError,ValueError,KeyError,TypeError) as exc: raise MeshError("RESOURCE_EXHAUSTED") from exc
                    if type(amount) is not int or not 0<=amount<=1024**3: raise MeshError("RESOURCE_EXHAUSTED")
                    total+=amount
            elif _UUID.fullmatch(child.name):
                if child.is_symlink() or not child.is_dir(): raise MeshError("RESOURCE_EXHAUSTED")
                for directory,dirs,files in os.walk(child,followlinks=False):
                    inspected+=len(dirs)+len(files)
                    if inspected>8192: raise MeshError("RESOURCE_EXHAUSTED")
                    for name in dirs+files:
                        path=Path(directory)/name
                        if path.is_symlink(): raise MeshError("RESOURCE_EXHAUSTED")
                        info=path.stat()
                        if name in files:
                            if not stat.S_ISREG(info.st_mode): raise MeshError("RESOURCE_EXHAUSTED")
                            total+=info.st_size
            if total>1024**3: return total
    return total


def _prepare(root, peer, transfer_id, inbox, manifest, digest, roots=None):
    total=sum(entry["size"] for entry in manifest["entries"] if entry["kind"]=="file")
    if total > 1024**3:
        raise MeshError("RESOURCE_EXHAUSTED")
    stage=root/".googly23-staging"/transfer_id
    created=True
    try:
        stage.mkdir(mode=0o700)
        meta={"owner":peer,"transfer_id":transfer_id,"manifest_sha256":digest,"inbox":inbox,"total":total}
        path=stage/"meta.json"
        with path.open("x") as stream:
            os.chmod(path,0o600)
            json.dump(meta,stream,separators=(",",":"));stream.flush();os.fsync(stream.fileno())
    except FileExistsError:
        created=False
        if stage.is_symlink() or not stage.is_dir() or stage.stat().st_mode & 0o077:
            raise MeshError("CONFLICT")
        try:
            meta=json.loads((stage/"meta.json").read_text())
        except (OSError,ValueError) as exc:
            raise MeshError("CONFLICT") from exc
        if meta != {"owner":peer,"transfer_id":transfer_id,"manifest_sha256":digest,"inbox":inbox,"total":total}:
            raise MeshError("CONFLICT")
    reservations=0
    owner_count=0
    for directory in (root/".googly23-staging").iterdir():
        if directory == stage or not directory.is_dir() or directory.is_symlink():
            continue
        try:
            previous=json.loads((directory/"meta.json").read_text())
        except (OSError,ValueError):
            continue
        reservations+=previous.get("total",0)
        owner_count+=previous.get("owner")==peer
    try:
        aggregate=_aggregate_usage(roots or [root])
    except OSError as exc:
        if created: shutil.rmtree(stage,ignore_errors=True)
        raise MeshError("UNAVAILABLE") from exc
    except BaseException:
        if created: shutil.rmtree(stage,ignore_errors=True)
        raise
    if reservations+total > 1024**3 or aggregate > 1024**3 or owner_count >= 2:
        if created:
            shutil.rmtree(stage)
        raise MeshError("RESOURCE_EXHAUSTED")
    return stage,_missing(stage,manifest)


def _store_chunk(stage, manifest, path, index, data, digest):
    entry_index=next((i for i,e in enumerate(manifest["entries"]) if e["path"]==path and e["kind"]=="file"),None)
    if entry_index is None:
        raise MeshError("INVALID_ARGUMENT")
    entry=manifest["entries"][entry_index]
    if type(index) is not int or not 0 <= index < len(entry["chunks"]) or len(data)!=min(CHUNK_SIZE,entry["size"]-index*CHUNK_SIZE) or digest!=entry["chunks"][index] or hashlib.sha256(data).hexdigest()!=digest:
        raise MeshError("INTEGRITY_FAILED")
    name=f"{entry_index}-{index}"
    try:
        stage_fd=os.open(stage,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    except OSError as exc:
        raise MeshError("INTEGRITY_FAILED") from exc
    try:
        try:
            fd=os.open(name,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600,dir_fd=stage_fd)
        except FileExistsError:
            try:
                old_fd=os.open(name,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=stage_fd)
                with os.fdopen(old_fd,"rb") as stream:
                    if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                        raise MeshError("INTEGRITY_FAILED")
                    old=stream.read(CHUNK_SIZE+1)
                if len(old)!=len(data) or hashlib.sha256(old).hexdigest()!=digest:
                    raise MeshError("INTEGRITY_FAILED")
            except OSError as exc:
                raise MeshError("INTEGRITY_FAILED") from exc
            return "duplicate"
        try:
            with os.fdopen(fd,"wb") as stream:
                stream.write(data);stream.flush();os.fsync(stream.fileno())
        except BaseException:
            os.unlink(name,dir_fd=stage_fd)
            raise
        return "accepted"
    finally:
        os.close(stage_fd)


def _commit(root, stage, manifest, transfer_id):
    if _missing(stage,manifest):
        raise MeshError("CONFLICT")
    try:
        stage_fd=os.open(stage,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    except OSError as exc:
        raise MeshError("INTEGRITY_FAILED") from exc
    try:
        _commit_from_stage(root,stage,stage_fd,manifest,transfer_id)
    finally:
        os.close(stage_fd)


def _open_output_directory(output_fd, parts):
    current=os.dup(output_fd)
    try:
        for part in parts:
            try: os.mkdir(part,mode=0o700,dir_fd=current)
            except FileExistsError: pass
            next_fd=os.open(part,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW,dir_fd=current)
            os.close(current)
            current=next_fd
        return current
    except OSError as exc:
        os.close(current)
        raise MeshError("INTEGRITY_FAILED") from exc
    except BaseException:
        os.close(current)
        raise


def _commit_from_stage(root, stage, stage_fd, manifest, transfer_id):
    try:
        root_fd=os.open(root,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    except OSError as exc:
        raise MeshError("INTEGRITY_FAILED") from exc
    try:
        try: os.stat(transfer_id,dir_fd=root_fd,follow_symlinks=False)
        except FileNotFoundError: pass
        else: raise MeshError("CONFLICT")
        os.mkdir("output",mode=0o700,dir_fd=stage_fd)
        output_fd=os.open("output",os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW,dir_fd=stage_fd)
        try:
            try:
                for entry_index,entry in enumerate(manifest["entries"]):
                    parts=entry["path"].split("/")
                    parent_fd=_open_output_directory(output_fd,parts if entry["kind"]=="dir" else parts[:-1])
                    try:
                        if entry["kind"]=="dir": continue
                        whole=hashlib.sha256()
                        fd=os.open(parts[-1],os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600,dir_fd=parent_fd)
                        with os.fdopen(fd,"wb") as stream:
                            for index in range(len(entry["chunks"])):
                                expected=min(CHUNK_SIZE,entry["size"]-index*CHUNK_SIZE)
                                try:
                                    chunk_fd=os.open(f"{entry_index}-{index}",os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=stage_fd)
                                    with os.fdopen(chunk_fd,"rb") as chunk:
                                        info=os.fstat(chunk.fileno())
                                        if not stat.S_ISREG(info.st_mode) or info.st_size!=expected:
                                            raise MeshError("INTEGRITY_FAILED")
                                        block=chunk.read(expected+1)
                                except OSError as exc:
                                    raise MeshError("INTEGRITY_FAILED") from exc
                                if len(block)!=expected or hashlib.sha256(block).hexdigest()!=entry["chunks"][index]:
                                    raise MeshError("INTEGRITY_FAILED")
                                whole.update(block);stream.write(block)
                            stream.flush();os.fsync(stream.fileno())
                            actual_size=os.fstat(stream.fileno()).st_size
                        if whole.hexdigest()!=entry["sha256"] or actual_size!=entry["size"]:
                            raise MeshError("INTEGRITY_FAILED")
                    finally:
                        os.close(parent_fd)
                current=os.stat("output",dir_fd=stage_fd,follow_symlinks=False)
                if not stat.S_ISDIR(current.st_mode) or (current.st_dev,current.st_ino)!=(os.fstat(output_fd).st_dev,os.fstat(output_fd).st_ino):
                    raise MeshError("INTEGRITY_FAILED")
                os.rename("output",transfer_id,src_dir_fd=stage_fd,dst_dir_fd=root_fd)
                os.fsync(root_fd)
            except BaseException:
                shutil.rmtree(Path(f"/proc/self/fd/{stage_fd}/output"),ignore_errors=True)
                raise
        finally:
            os.close(output_fd)
    finally:
        os.close(root_fd)
    shutil.rmtree(stage)


async def serve_file(mesh, peer, reader, writer, offer, extensions):
    body=offer["body"]
    paged=set(body)=={"transfer_id","inbox","manifest_size","page_count","manifest_sha256"}
    if not paged and set(body)!={"transfer_id","inbox","manifest","manifest_sha256"} or "reply_to" in offer or "stream" in offer or "seq" in offer:
        raise MeshError("INVALID_FRAME")
    transfer_id,inbox,digest=(body[k] for k in ("transfer_id","inbox","manifest_sha256"))
    if not isinstance(transfer_id,str) or not _UUID.fullmatch(transfer_id) or not isinstance(inbox,str) or not _INBOX.fullmatch(inbox) or not isinstance(digest,str) or not re.fullmatch(r"[0-9a-f]{64}",digest):
        raise MeshError("INVALID_FRAME")
    if not mesh._allowed(peer,"file.offer") or not mesh._allowed(peer,"file.receive:"+inbox):
        raise MeshError("FORBIDDEN")
    configured=mesh.file_inboxes.get(inbox)
    if not configured:
        raise MeshError("NOT_FOUND")
    if paged:
        size,count=body["manifest_size"],body["page_count"]
        if extensions.get("file_pages")!=1 or type(size) is not int or not 1<=size<=MAX_MANIFEST_BYTES or type(count) is not int or count!=(size+_PAGE_BYTES-1)//_PAGE_BYTES:
            raise MeshError("INVALID_FRAME")
        pages=[]
        async with asyncio.timeout(30):
            for index in range(count):
                current=await read_frame(reader)
                part=current["body"]
                if current["type"]!="FILE_PAGE" or set(part)!={"transfer_id","index","data"} or part["transfer_id"]!=transfer_id or type(part["index"]) is not int or part["index"]!=index or not isinstance(part["data"],str) or "reply_to" in current or "stream" in current or "seq" in current:
                    raise MeshError("INVALID_FRAME")
                try:
                    data=base64.b64decode(part["data"],validate=True)
                    if base64.b64encode(data).decode()!=part["data"]: raise ValueError("base64")
                except (ValueError,TypeError) as exc: raise MeshError("INVALID_FRAME") from exc
                if len(data)!=min(_PAGE_BYTES,size-index*_PAGE_BYTES): raise MeshError("INVALID_FRAME")
                pages.append(data)
        raw=b"".join(pages)
        if hashlib.sha256(raw).hexdigest()!=digest: raise MeshError("INTEGRITY_FAILED")
        try:
            manifest=json.loads(raw.decode("utf-8"))
            validate_manifest(manifest)
            if canonical_json(manifest)!=raw: raise ValueError("noncanonical manifest")
        except (UnicodeError,ValueError,TypeError,RecursionError) as exc: raise MeshError("INVALID_ARGUMENT") from exc
    else:
        manifest=body["manifest"]
        if len(canonical_json(manifest))>512*1024: raise MeshError("RESOURCE_EXHAUSTED")
    try:
        validate_manifest(manifest)
        if manifest_digest(manifest)!=digest:
            raise MeshError("INTEGRITY_FAILED")
    except (ValueError,TypeError) as exc:
        raise MeshError("INVALID_ARGUMENT") from exc
    if (inbox,transfer_id) in mesh.file_active:
        raise MeshError("BUSY",True)
    root,accept=configured
    try:
        async with asyncio.timeout(15):
            decision=accept(peer,manifest)
            if inspect.isawaitable(decision): decision=await decision
    except TimeoutError as exc:
        raise MeshError("TIMEOUT") from exc
    if decision is not True:
        raise MeshError("FORBIDDEN")
    mesh.file_active.add((inbox,transfer_id))
    current=offer
    try:
        async with mesh.file_lock:
            stage,missing=await asyncio.to_thread(_prepare,root,peer,transfer_id,inbox,manifest,digest,
                [configured[0] for configured in mesh.file_inboxes.values()])
        await mesh._write(writer,frame("FILE_ACCEPT",{"transfer_id":transfer_id,"missing":missing,"credit_bytes":262144},reply_to=offer["id"]))
        while True:
            async with asyncio.timeout(45):
                current,size=await read_frame_sized(reader)
            if current["type"]=="FILE_CHUNK":
                if not mesh._allowed(peer,"file.offer") or not mesh._allowed(peer,"file.receive:"+inbox):
                    raise MeshError("FORBIDDEN")
                part=current["body"]
                if set(part)!={"transfer_id","path","index","data","sha256"} or part["transfer_id"]!=transfer_id or "reply_to" in current or not isinstance(part["data"],str):
                    raise MeshError("INVALID_FRAME")
                try:
                    data=base64.b64decode(part["data"],validate=True)
                    if base64.b64encode(data).decode()!=part["data"]:
                        raise ValueError("base64")
                except (ValueError,TypeError) as exc:
                    raise MeshError("INVALID_FRAME") from exc
                status=await asyncio.to_thread(_store_chunk,stage,manifest,part["path"],part["index"],data,part["sha256"])
                await mesh._write(writer,frame("ACK",{"status":status,"credit_bytes":size},reply_to=current["id"]))
            elif current["type"]=="FILE_COMMIT":
                if current["body"]!={"transfer_id":transfer_id,"manifest_sha256":digest} or not mesh._allowed(peer,"file.offer") or not mesh._allowed(peer,"file.receive:"+inbox):
                    raise MeshError("FORBIDDEN")
                async with mesh.file_lock:
                    await asyncio.to_thread(_commit,root,stage,manifest,transfer_id)
                await mesh._write(writer,frame("FILE_RESULT",{"transfer_id":transfer_id,"status":"completed","manifest_sha256":digest},reply_to=current["id"]))
                return
            elif current["type"]=="CANCEL":
                if current["body"]!={"target":offer["id"]} or "reply_to" in current:
                    raise MeshError("INVALID_FRAME")
                await mesh._write(writer,frame("ACK",{"status":"accepted"},reply_to=current["id"]))
                return
            else:
                raise MeshError("UNSUPPORTED_OPERATION")
    except MeshError as exc:
        exc.request_id=current["id"]
        raise
    finally:
        mesh.file_active.discard((inbox,transfer_id))


def _open_source(root,path):
    parts=path.split("/")
    fd=os.open(root,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:
        for part in parts[:-1]:
            next_fd=os.open(part,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW,dir_fd=fd)
            os.close(fd);fd=next_fd
        result=os.open(parts[-1],os.O_RDONLY|os.O_NOFOLLOW,dir_fd=fd)
        if not stat.S_ISREG(os.fstat(result).st_mode):
            os.close(result);raise MeshError("INVALID_ARGUMENT")
        return result
    finally:
        os.close(fd)


async def send_file(mesh,peer,root,inbox,*,endpoint=None,transfer_id=None,timeout=120,_progress=None,_cancel=None):
    if sys.platform != "linux":
        raise MeshError("UNSUPPORTED_OPERATION")
    if not isinstance(inbox,str) or not _INBOX.fullmatch(inbox):
        raise MeshError("INVALID_ARGUMENT")
    transfer_id=transfer_id or str(uuid.uuid4())
    if not isinstance(transfer_id,str) or not _UUID.fullmatch(transfer_id):
        raise MeshError("INVALID_ARGUMENT")
    manifest=await asyncio.to_thread(build_manifest,root)
    digest=manifest_digest(manifest)
    total=sum(entry["size"] for entry in manifest["entries"] if entry["kind"]=="file")
    if _progress is not None:
        _progress.update(stage="offering",total_bytes=total)
    if peer not in mesh.identity.trust or mesh.identity.trust[peer]["blocked"]:
        raise MeshError("UNAUTHENTICATED")
    host,port=endpoint or mesh.endpoints[peer]
    reader,writer=await asyncio.open_connection(host,port,ssl=mesh._context(False),server_hostname="googly-23",ssl_handshake_timeout=5)
    mesh.active.add(writer)
    try:
        async with asyncio.timeout(timeout):
            mesh._peer(writer,peer)
            extensions=await mesh._hello(reader,writer,peer)
            if extensions.get("files")!=1:
                raise MeshError("UNSUPPORTED_OPERATION")
            raw=canonical_json(manifest)
            paged=len(raw)>512*1024
            if paged and extensions.get("file_pages")!=1: raise MeshError("UNSUPPORTED_OPERATION")
            request=frame("FILE_OFFER",{"transfer_id":transfer_id,"inbox":inbox,"manifest_size":len(raw),
                                         "page_count":(len(raw)+_PAGE_BYTES-1)//_PAGE_BYTES,"manifest_sha256":digest} if paged else
                          {"transfer_id":transfer_id,"inbox":inbox,"manifest":manifest,"manifest_sha256":digest})
            await mesh._write(writer,request)
            if paged:
                for index,start in enumerate(range(0,len(raw),_PAGE_BYTES)):
                    await mesh._write(writer,frame("FILE_PAGE",{"transfer_id":transfer_id,"index":index,
                        "data":base64.b64encode(raw[start:start+_PAGE_BYTES]).decode()}))
            reply=await read_frame(reader)
            if reply.get("reply_to")!=request["id"]:
                raise MeshError("INVALID_FRAME")
            if reply["type"]=="ERROR":
                raise remote_error(reply)
            info=reply["body"]
            if reply["type"]!="FILE_ACCEPT" or set(info)!={"transfer_id","missing","credit_bytes"} or info["transfer_id"]!=transfer_id or not isinstance(info["missing"],list) or type(info["credit_bytes"]) is not int or not 1 <= info["credit_bytes"] <= 262144:
                raise MeshError("INVALID_FRAME")
            entries={e["path"]:e for e in manifest["entries"] if e["kind"]=="file"}
            missing_bytes=0
            for item in info["missing"]:
                if isinstance(item,dict) and item.get("path") in entries and isinstance(item.get("ranges"),list):
                    entry=entries[item["path"]]
                    for pair in item["ranges"]:
                        if isinstance(pair,list) and len(pair)==2 and all(type(n) is int for n in pair) and 0<=pair[0]<=pair[1]<=len(entry["chunks"]):
                            missing_bytes+=sum(min(CHUNK_SIZE,entry["size"]-index*CHUNK_SIZE) for index in range(pair[0],pair[1]))
            if _progress is not None:
                _progress.update(stage="transferring",verified_bytes=max(0,total-missing_bytes))
            credit=info["credit_bytes"]
            async def check_cancel():
                if _cancel is not None and _cancel.is_set():
                    cancel=frame("CANCEL",{"target":request["id"]})
                    await mesh._write(writer,cancel)
                    try:
                        async with asyncio.timeout(2):
                            response=await read_frame(reader)
                        if response.get("reply_to")!=cancel["id"] or response["type"]!="ACK":
                            raise MeshError("INVALID_FRAME")
                    except (TimeoutError,asyncio.IncompleteReadError):
                        pass
                    if _progress is not None: _progress["stage"]="cancelled"
                    raise MeshError("CANCELLED")
            seen=set()
            for item in info["missing"]:
                if not isinstance(item,dict) or set(item)!={"path","ranges"} or item["path"] not in entries or item["path"] in seen or not isinstance(item["ranges"],list):
                    raise MeshError("INVALID_FRAME")
                seen.add(item["path"])
                entry=entries[item["path"]]
                previous=0
                for pair in item["ranges"]:
                    if not isinstance(pair,list) or len(pair)!=2 or any(type(n) is not int for n in pair) or not previous <= pair[0] < pair[1] <= len(entry["chunks"]):
                        raise MeshError("INVALID_FRAME")
                    previous=pair[1]
                    for index in range(pair[0],pair[1]):
                        await check_cancel()
                        fd=_open_source(root,item["path"])
                        try:
                            data=os.pread(fd,min(CHUNK_SIZE,entry["size"]-index*CHUNK_SIZE),index*CHUNK_SIZE)
                        finally:
                            os.close(fd)
                        digest_chunk=hashlib.sha256(data).hexdigest()
                        if digest_chunk!=entry["chunks"][index]:
                            raise MeshError("INTEGRITY_FAILED")
                        chunk=frame("FILE_CHUNK",{"transfer_id":transfer_id,"path":item["path"],"index":index,"data":base64.b64encode(data).decode(),"sha256":digest_chunk})
                        size=len(encode(chunk))-4
                        if size>credit:
                            raise MeshError("RESOURCE_EXHAUSTED")
                        credit-=size
                        await mesh._write(writer,chunk)
                        ack=await read_frame(reader)
                        if ack.get("reply_to")!=chunk["id"]:
                            raise MeshError("INVALID_FRAME")
                        if ack["type"]=="ERROR": raise remote_error(ack)
                        if ack["type"]!="ACK" or set(ack["body"])!={"status","credit_bytes"} or ack["body"]["status"] not in ("accepted","duplicate") or ack["body"]["credit_bytes"]!=size:
                            raise MeshError("INVALID_FRAME")
                        credit+=size
                        if _progress is not None:
                            _progress["verified_bytes"]+=len(data)
            await check_cancel()
            if _progress is not None: _progress["stage"]="committing"
            commit=frame("FILE_COMMIT",{"transfer_id":transfer_id,"manifest_sha256":digest})
            await mesh._write(writer,commit)
            result=await read_frame(reader)
            if result.get("reply_to")!=commit["id"]: raise MeshError("INVALID_FRAME")
            if result["type"]=="ERROR": raise remote_error(result)
            if result["type"]!="FILE_RESULT" or result["body"]!={"transfer_id":transfer_id,"status":"completed","manifest_sha256":digest}:
                raise MeshError("INVALID_FRAME")
            if _progress is not None:
                _progress.update(stage="completed",verified_bytes=total)
            return result["body"]
    except TimeoutError as exc:
        raise MeshError("TIMEOUT") from exc
    finally:
        mesh.active.discard(writer)
        writer.close()
        try: await writer.wait_closed()
        except Exception: pass
