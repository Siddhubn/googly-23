"""Optional bounded task offer/start/status/cancel transport for registered work."""
from __future__ import annotations

import asyncio
import re
import stat
import uuid
import hashlib
import json
import math
import os
import time
from pathlib import Path
from .files import canonical_json
from .mesh import MeshError, EVENT_ID

_TYPE=re.compile(r"[a-z0-9_-]+(?:\.[a-z0-9_-]+)*\Z")
_TERMINAL={"COMPLETED","FAILED","CANCELLED","EXPIRED"}
_MAX_GENERATION=2


def _generation(value):
    return type(value) is int and 0<=value<=_MAX_GENERATION


def _schema(value, schema, depth=0):
    """Validate the deliberately small schema subset accepted by task cards."""
    if depth>16 or not isinstance(schema,dict) or set(schema)-{"type","properties","required","additionalProperties","items","maxLength","maxItems","minimum","maximum"}:
        raise MeshError("INVALID_ARGUMENT")
    kind=schema.get("type")
    if kind=="object":
        if not isinstance(value,dict) or not isinstance(schema.get("properties",{}),dict) or not isinstance(schema.get("required",[]),list):
            raise MeshError("INVALID_ARGUMENT")
        props=schema.get("properties",{})
        if any(not isinstance(key,str) for key in props) or any(key not in value for key in schema.get("required",[])):
            raise MeshError("INVALID_ARGUMENT")
        if schema.get("additionalProperties",False) is not True and set(value)-set(props):
            raise MeshError("INVALID_ARGUMENT")
        for key,item in value.items():
            if key in props: _schema(item,props[key],depth+1)
    elif kind=="array":
        if not isinstance(value,list) or len(value)>schema.get("maxItems",128):
            raise MeshError("INVALID_ARGUMENT")
        for item in value: _schema(item,schema.get("items",{}),depth+1)
    elif kind=="string":
        if not isinstance(value,str) or len(value)>schema.get("maxLength",16384):
            raise MeshError("INVALID_ARGUMENT")
    elif kind=="integer":
        if type(value) is not int or value<schema.get("minimum",-9007199254740991) or value>schema.get("maximum",9007199254740991):
            raise MeshError("INVALID_ARGUMENT")
    elif kind=="boolean":
        if type(value) is not bool: raise MeshError("INVALID_ARGUMENT")
    elif kind=="null":
        if value is not None: raise MeshError("INVALID_ARGUMENT")
    else:
        raise MeshError("INVALID_ARGUMENT")


class TaskContext:
    def __init__(self, record):
        self.record=record
    @property
    def cancelled(self):
        return self.record["state"] in _TERMINAL
    @property
    def lease_valid(self):
        return self.record["state"]=="RUNNING" and time.monotonic()<self.record["lease_expires"]
    def report_progress(self, progress):
        if type(progress) not in (int,float) or not 0<=progress<=1 or self.cancelled:
            raise MeshError("INVALID_ARGUMENT")
        self.record["progress"]=progress


class TaskHandle:
    def __init__(self, tasks, peer, endpoint, identifiers, task_type):
        self.tasks,self.peer,self.endpoint,self.ids,self.task_type=tasks,peer,endpoint,identifiers,task_type
    async def status(self):
        owner=self.tasks.owner_records.get(self.ids["task_id"])
        if owner is None or any(owner[key]!=self.ids[key] for key in self.ids):
            raise MeshError("CONFLICT")
        state=await self.tasks.mesh.invoke(self.peer,"googly-23.tasks.status",self.ids,endpoint=self.endpoint)
        self.tasks._owner_update(self.ids["task_id"],state)
        return state
    async def wait(self, timeout=30):
        async with asyncio.timeout(timeout):
            while True:
                state=await self.status()
                if state["state"] in _TERMINAL:
                    return state
                await asyncio.sleep(.2)
    async def cancel(self):
        owner=self.tasks.owner_records.get(self.ids["task_id"])
        if owner is None or any(owner[key]!=self.ids[key] for key in self.ids):
            raise MeshError("CONFLICT")
        result=await self.tasks.mesh.invoke(self.peer,"googly-23.tasks.cancel",{**self.ids,"reason":"caller cancelled"},endpoint=self.endpoint)
        if result=={"accepted":True}:
            try: await self.status()
            except Exception: pass  # cancel acknowledgement is not a terminal status
        return result


class Tasks:
    def __init__(self,mesh, *, journal_path=None):
        self.mesh=mesh
        self.workers={}
        self.records={}
        self.idempotency={}
        self.owner_records={}
        self.journal_path=Path(journal_path) if journal_path is not None else None
        if self.journal_path is not None:
            self._load_journal()
        mesh.register_rpc("googly-23.tasks.offer",self._offer)
        mesh.register_rpc("googly-23.tasks.start",self._start)
        mesh.register_rpc("googly-23.tasks.status",self._status)
        mesh.register_rpc("googly-23.tasks.snapshot",self._snapshot)
        mesh.register_rpc("googly-23.tasks.cancel",self._cancel)
        mesh.register_rpc("googly-23.tasks.complete",self._complete)
        mesh.register_rpc("googly-23.tasks.heartbeat",self._heartbeat)

    def _load_journal(self):
        try:
            fd=os.open(self.journal_path,os.O_RDONLY | getattr(os,"O_NOFOLLOW",0))
        except FileNotFoundError:
            return
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            os.close(fd)
            raise MeshError("INVALID_ARGUMENT")
        with os.fdopen(fd,"rb") as stream:
            raw=stream.read(2_000_001)
        if len(raw)>2_000_000: raise MeshError("RESOURCE_EXHAUSTED")
        try:
            data=json.loads(raw)
            if data.get("version") not in (1,2) or not isinstance(data.get("records"),list) or len(data["records"])>128:
                raise ValueError("invalid journal")
            for entry in data["records"]:
                if not isinstance(entry,dict) or not all(isinstance(entry.get(k),str) for k in ("task_id","attempt_id","owner","type","digest","idempotency_key","state")):
                    raise ValueError("invalid record")
                if not EVENT_ID.fullmatch(entry["task_id"]) or not EVENT_ID.fullmatch(entry["attempt_id"]) or not _generation(entry.get("generation")) or entry["state"] not in _TERMINAL|{"ACCEPTED","RUNNING"}:
                    raise ValueError("invalid record")
                if entry["task_id"] in self.records: raise ValueError("duplicate record")
                record={**entry,"running":None,"expires":time.monotonic()}
                if record["state"] not in _TERMINAL:
                    record["state"]="FAILED";record["error"]="RECOVERY_UNCERTAIN"
                self.records[record["task_id"]]=record
                key=(record["owner"],record["type"],record["idempotency_key"])
                if key in self.idempotency: raise ValueError("duplicate idempotency key")
                self.idempotency[key]=(record["task_id"],record["digest"])
            owners=data.get("owners",[]) if data["version"]==2 else []
            if not isinstance(owners,list) or len(owners)>128: raise ValueError("invalid owner journal")
            for entry in owners:
                if not isinstance(entry,dict) or not all(isinstance(entry.get(k),str) for k in ("task_id","attempt_id","peer","type","state")) or not EVENT_ID.fullmatch(entry["task_id"]) or not EVENT_ID.fullmatch(entry["attempt_id"]) or not _generation(entry.get("generation")) or not _TYPE.fullmatch(entry["type"]) or type(entry.get("updated")) not in (int,float) or not 0<=entry["updated"]<10**15 or entry["state"] not in _TERMINAL|{"CREATED","ACCEPTED","RUNNING"} or ("lease_ms" in entry and (type(entry["lease_ms"]) is not int or not 1<=entry["lease_ms"]<=30000)) or ("deadline_at" in entry and (type(entry["deadline_at"]) is not int or not 0<=entry["deadline_at"]<10**15)):
                    raise ValueError("invalid owner record")
                if (("digest" in entry and (not isinstance(entry["digest"],str) or not re.fullmatch(r"[0-9a-f]{64}",entry["digest"]))) or
                        ("idempotency_key" in entry and (not isinstance(entry["idempotency_key"],str) or not 1<=len(entry["idempotency_key"])<=128)) or
                        ("agent_id" in entry and entry["agent_id"] is not None and not isinstance(entry["agent_id"],str))):
                    raise ValueError("invalid retry metadata")
                if entry["task_id"] in self.owner_records: raise ValueError("duplicate owner record")
                record=dict(entry)
                if record["state"] not in _TERMINAL:
                    record["state"]="FAILED";record["error"]="RECOVERY_UNCERTAIN"
                self.owner_records[record["task_id"]]=record
        except (ValueError,TypeError,KeyError) as exc:
            raise MeshError("INVALID_ARGUMENT") from exc
        self._persist()

    def _persist(self):
        if self.journal_path is None: return
        records=[{k:v for k,v in record.items() if k not in {"running","expires","lease_expires"}}
                 for record in self.records.values()]
        raw=json.dumps({"version":2,"records":records,"owners":list(self.owner_records.values())},sort_keys=True,separators=(",",":"),allow_nan=False).encode()
        if len(raw)>2_000_000: raise MeshError("RESOURCE_EXHAUSTED")
        parent=self.journal_path.parent
        parent.mkdir(mode=0o700,parents=True,exist_ok=True)
        temporary=parent/(self.journal_path.name+"."+uuid.uuid4().hex+".tmp")
        fd=os.open(temporary,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        try:
            with os.fdopen(fd,"wb") as stream:
                stream.write(raw);stream.flush();os.fsync(stream.fileno())
            os.replace(temporary,self.journal_path)
            directory_fd=os.open(parent,os.O_RDONLY)
            try: os.fsync(directory_fd)
            finally: os.close(directory_fd)
        finally:
            if temporary.exists(): temporary.unlink()

    def register_worker(self, task_type, handler, input_schema, output_schema, *, idempotent=False, agent_id=None):
        if not isinstance(task_type,str) or not 1<=len(task_type)<=128 or not _TYPE.fullmatch(task_type) or task_type in self.workers or not callable(handler) or type(idempotent) is not bool:
            raise MeshError("INVALID_ARGUMENT")
        _schema({}, {"type":"object"})
        if not isinstance(input_schema,dict) or not isinstance(output_schema,dict):
            raise MeshError("INVALID_ARGUMENT")
        self.workers[task_type]=(handler,input_schema,output_schema,idempotent,agent_id)
        self.mesh.advertise({"name":"tasks."+task_type,"version":"1","streaming":False,"available":True,
                             "metadata":{"idempotent":idempotent}})

    def owner_status(self,task_id):
        """Read a local owner snapshot; recovered uncertain work is never replayed."""
        record=self.owner_records.get(task_id)
        if not record: raise MeshError("NOT_FOUND")
        return dict(record)

    async def reconcile(self,task_id,*,endpoint=None):
        """Recover a confirmed terminal outcome without renewing or replaying work."""
        record=self.owner_records.get(task_id)
        if record is None: raise MeshError("NOT_FOUND")
        if record["state"]!="FAILED" or record.get("error")!="RECOVERY_UNCERTAIN":
            return dict(record)
        ids={key:record[key] for key in ("task_id","attempt_id","generation")}
        state=await self.mesh.invoke(record["peer"],"googly-23.tasks.snapshot",ids,endpoint=endpoint)
        if (not isinstance(state,dict) or set(state)-{"state","progress","result","error"} or
                not isinstance(state.get("state"),str) or state["state"] not in _TERMINAL|{"ACCEPTED","RUNNING"} or
                ("progress" in state and (type(state["progress"]) not in (int,float) or not math.isfinite(state["progress"]) or not 0<=state["progress"]<=1)) or
                ("error" in state and (not isinstance(state["error"],str) or len(state["error"])>128)) or
                ("result" in state and "error" in state)):
            raise MeshError("INVALID_FRAME")
        if state["state"] not in _TERMINAL or state.get("error")=="RECOVERY_UNCERTAIN":
            return dict(record)
        confirmed={k:v for k,v in record.items() if k not in {"state","result","error","progress"}}
        confirmed.update(state)
        confirmed["updated"]=int(time.time()*1000)
        self.owner_records[task_id]=confirmed
        try: self._persist()
        except Exception:
            self.owner_records[task_id]=record
            raise
        return dict(confirmed)

    def _owner_update(self,task_id,state):
        record=self.owner_records.get(task_id)
        if record is None: return
        if not isinstance(state,dict) or not isinstance(state.get("state"),str) or state["state"] not in _TERMINAL|{"ACCEPTED","RUNNING"}:
            raise MeshError("INVALID_FRAME")
        if ("progress" in state and (type(state["progress"]) not in (int,float) or not math.isfinite(state["progress"]) or not 0<=state["progress"]<=1)) or ("error" in state and (not isinstance(state["error"],str) or len(state["error"])>128)) or ("result" in state and "error" in state):
            raise MeshError("INVALID_FRAME")
        if record["state"] in _TERMINAL:
            return
        if record["state"]=="RUNNING" and state["state"]=="ACCEPTED":
            raise MeshError("INVALID_FRAME")
        for key in ("result","error","progress"):
            record.pop(key,None)
            if key in state: record[key]=state[key]
        record["state"]=state["state"]
        record["updated"]=int(time.time()*1000)
        self._persist()

    async def _complete(self,peer,value):
        """Accept an authenticated terminal result for the selected attempt."""
        if not isinstance(value,dict) or set(value)-{"task_id","attempt_id","generation","state","progress","result","error"} or not {"task_id","attempt_id","generation","state"}<=set(value):
            raise MeshError("INVALID_ARGUMENT")
        record=self.owner_records.get(value["task_id"]) if isinstance(value["task_id"],str) else None
        if (record is None or record["peer"]!=peer or record["attempt_id"]!=value["attempt_id"] or
                type(value["generation"]) is not int or record["generation"]!=value["generation"]):
            raise MeshError("NOT_FOUND")
        if not self.mesh._allowed(peer,"tasks.callback:"+record["type"]):
            raise MeshError("FORBIDDEN")
        if value["state"] not in _TERMINAL:
            raise MeshError("INVALID_ARGUMENT")
        if record["state"] in _TERMINAL:
            return {"accepted":record["state"]==value["state"] and record.get("result")==value.get("result") and record.get("error")==value.get("error")}
        if record["state"] not in {"ACCEPTED","RUNNING"}:
            raise MeshError("CONFLICT")
        self._owner_update(value["task_id"],{k:v for k,v in value.items() if k in {"state","progress","result","error"}})
        return {"accepted":True}

    async def _heartbeat(self,peer,value):
        if not isinstance(value,dict) or set(value)!={"task_id","attempt_id","generation","progress"}:
            raise MeshError("INVALID_ARGUMENT")
        record=self.owner_records.get(value["task_id"]) if isinstance(value["task_id"],str) else None
        if (record is None or record["peer"]!=peer or record["attempt_id"]!=value["attempt_id"] or
                type(value["generation"]) is not int or record["generation"]!=value["generation"]):
            raise MeshError("NOT_FOUND")
        if not self.mesh._allowed(peer,"tasks.callback:"+record["type"]):
            raise MeshError("FORBIDDEN")
        if type(value["progress"]) not in (int,float) or not math.isfinite(value["progress"]) or not 0<=value["progress"]<=1:
            raise MeshError("INVALID_ARGUMENT")
        if record["state"] not in {"ACCEPTED","RUNNING"} or int(time.time()*1000)>=record.get("deadline_at",0):
            return {"renewed":False}
        self._owner_update(value["task_id"],{"state":"RUNNING","progress":value["progress"]})
        return {"renewed":True,"lease_ms":record["lease_ms"]}

    def _record(self, peer, value, action):
        if not isinstance(value,dict) or not {"task_id","attempt_id","generation"} <= set(value):
            raise MeshError("INVALID_ARGUMENT")
        for key in ("task_id","attempt_id"):
            if not isinstance(value[key],str) or not EVENT_ID.fullmatch(value[key]):
                raise MeshError("INVALID_ARGUMENT")
        if not _generation(value["generation"]):
            raise MeshError("INVALID_ARGUMENT")
        record=self.records.get(value["task_id"])
        if not record or record["owner"]!=peer or any(record[k]!=value[k] for k in ("attempt_id","generation")):
            raise MeshError("NOT_FOUND")
        if not self.mesh._allowed(peer,"tasks."+action+":"+record["type"]):
            raise MeshError("FORBIDDEN")
        if record["state"]=="ACCEPTED" and asyncio.get_running_loop().time()>record["expires"]:
            record["state"]="EXPIRED";self._persist()
        return record

    def _prune(self):
        now=asyncio.get_running_loop().time()
        for task_id,record in list(self.records.items()):
            if record["state"]=="ACCEPTED" and now>record["expires"]:
                record["state"]="EXPIRED"
            if record["state"] in _TERMINAL and now-record["expires"]>3600:
                del self.records[task_id]
                key=(record["owner"],record["type"],record["idempotency_key"])
                if self.idempotency.get(key,(None,))[0]==task_id:
                    del self.idempotency[key]
        self._persist()

    async def _offer(self, peer, value):
        expected={"task_id","attempt_id","generation","type","payload","deadline_ms","lease_ms","idempotency_key"}
        if not isinstance(value,dict) or set(value)-{"agent_id"}!=expected:
            raise MeshError("INVALID_ARGUMENT")
        for key in ("task_id","attempt_id"):
            if not isinstance(value[key],str) or not EVENT_ID.fullmatch(value[key]): raise MeshError("INVALID_ARGUMENT")
        if not _generation(value["generation"]) or type(value["deadline_ms"]) is not int or not 1<=value["deadline_ms"]<=300000 or type(value["lease_ms"]) is not int or not 1<=value["lease_ms"]<=30000 or not isinstance(value["idempotency_key"],str) or not 1<=len(value["idempotency_key"])<=128:
            raise MeshError("INVALID_ARGUMENT")
        task_type=value["type"]
        if not isinstance(task_type,str) or task_type not in self.workers: raise MeshError("NOT_FOUND")
        if not self.mesh._allowed(peer,"tasks.submit:"+task_type): raise MeshError("FORBIDDEN")
        worker=self.workers[task_type]
        if value.get("agent_id")!=worker[4] or (worker[4] and not self.mesh._allowed(peer,"agents.delegate:"+task_type)):
            raise MeshError("FORBIDDEN")
        _schema(value["payload"],worker[1])
        try:
            encoded=canonical_json(value["payload"])
            if len(encoded)>65536: raise MeshError("RESOURCE_EXHAUSTED")
            payload_digest=hashlib.sha256(encoded).hexdigest()
        except (ValueError,UnicodeError) as exc: raise MeshError("INVALID_ARGUMENT") from exc
        self._prune()
        key=(peer,task_type,value["idempotency_key"])
        existing=self.idempotency.get(key)
        if existing and existing!=(value["task_id"],payload_digest): raise MeshError("CONFLICT")
        previous=self.records.get(value["task_id"])
        if previous:
            if previous["owner"]!=peer or previous["type"]!=task_type or previous["digest"]!=payload_digest or previous["idempotency_key"]!=value["idempotency_key"] or previous.get("agent_id")!=value.get("agent_id"):
                raise MeshError("CONFLICT")
            if previous["generation"]==value["generation"] and previous["attempt_id"]==value["attempt_id"]:
                return {"accepted":previous["state"] not in {"FAILED","EXPIRED","CANCELLED"}}
            if (value["generation"]!=previous["generation"]+1 or value["attempt_id"]==previous["attempt_id"] or
                    previous["state"] not in {"FAILED","EXPIRED","CANCELLED"} or not worker[3]):
                raise MeshError("CONFLICT")
            if previous.get("running") is not None and not previous["running"].done():
                raise MeshError("BUSY",True)
        elif value["generation"]!=0:
            raise MeshError("NOT_FOUND")
        if (not previous and len(self.records)>=128) or sum(r["owner"]==peer and r["state"] not in _TERMINAL for r in self.records.values())>=32:
            raise MeshError("BUSY",True)
        now=asyncio.get_running_loop().time()
        record={**value,"owner":peer,"digest":payload_digest,"state":"ACCEPTED","progress":0,
                "expires":now+value["deadline_ms"]/1000,"lease_expires":now+value["lease_ms"]/1000,"running":None}
        self.records[value["task_id"]]=record;self.idempotency[key]=(value["task_id"],payload_digest)
        try: self._persist()
        except Exception:
            if previous: self.records[value["task_id"]]=previous
            else:
                del self.records[value["task_id"]];del self.idempotency[key]
            raise
        return {"accepted":True}

    async def _run(self,record):
        worker=self.workers[record["type"]]
        heartbeat=asyncio.create_task(self._heartbeat_loop(record))
        try:
            if not self.mesh._allowed(record["owner"],"tasks.submit:"+record["type"]): raise MeshError("FORBIDDEN")
            async with asyncio.timeout_at(record["expires"]):
                result=await worker[0](record["payload"],TaskContext(record))
            _schema(result,worker[2])
            if record["state"]=="RUNNING": record["result"]=result;record["state"]="COMPLETED";record["progress"]=1
        except asyncio.CancelledError:
            if record["state"]=="RUNNING": record["state"]="CANCELLED"
        except TimeoutError:
            if record["state"]=="RUNNING": record["state"]="EXPIRED";record["error"]="TIMEOUT"
        except MeshError as exc:
            if record["state"]=="RUNNING": record["state"]="FAILED";record["error"]=exc.code
        except Exception:
            if record["state"]=="RUNNING": record["state"]="FAILED";record["error"]="INTERNAL"
        finally:
            heartbeat.cancel()
            try: await heartbeat
            except asyncio.CancelledError: pass
            self._persist()
            if record["state"] in _TERMINAL:
                callback={k:record[k] for k in ("task_id","attempt_id","generation","state","progress","result","error") if k in record}
                try:
                    await self.mesh.invoke(record["owner"],"googly-23.tasks.complete",callback,timeout=2)
                except Exception:
                    pass  # owner polling remains available when callbacks cannot be delivered

    async def _heartbeat_loop(self,record):
        interval=max(.1,min(10,record["lease_ms"]/3000))
        while record["state"]=="RUNNING":
            await asyncio.sleep(interval)
            if record["state"]!="RUNNING" or asyncio.get_running_loop().time()>=record["lease_expires"]:
                return
            callback={k:record[k] for k in ("task_id","attempt_id","generation","progress")}
            try:
                response=await self.mesh.invoke(record["owner"],"googly-23.tasks.heartbeat",callback,timeout=2)
                lease=response.get("lease_ms") if isinstance(response,dict) and response.get("renewed") is True else None
                if type(lease) is int and 1<=lease<=30000 and record["state"]=="RUNNING" and asyncio.get_running_loop().time()<record["lease_expires"]:
                    record["lease_expires"]=min(record["expires"],asyncio.get_running_loop().time()+lease/1000)
            except Exception:
                pass  # lease expiry remains authoritative if owner cannot be reached

    async def _watch_lease(self,record):
        while record["state"]=="RUNNING":
            remaining=min(record["expires"],record["lease_expires"])-asyncio.get_running_loop().time()
            if remaining<=0:
                record["state"]="EXPIRED"
                record["error"]="LEASE_EXPIRED" if record["lease_expires"]<=record["expires"] else "TIMEOUT"
                self._persist()
                record["running"].cancel()
                return
            await asyncio.sleep(min(remaining,.5))

    async def _start(self,peer,value):
        if not isinstance(value,dict) or set(value)!={"task_id","attempt_id","generation"}: raise MeshError("INVALID_ARGUMENT")
        record=self._record(peer,value,"submit")
        if record["state"]=="ACCEPTED":
            if asyncio.get_running_loop().time()>record["expires"]:
                record["state"]="EXPIRED";self._persist();raise MeshError("TIMEOUT")
            if sum(r["state"]=="RUNNING" for r in self.records.values())>=4: raise MeshError("BUSY",True)
            record["state"]="RUNNING";self._persist();record["running"]=asyncio.create_task(self._run(record))
            asyncio.create_task(self._watch_lease(record))
        return {"started":record["state"] in {"RUNNING","COMPLETED"}}

    async def _status(self,peer,value):
        if not isinstance(value,dict) or set(value)!={"task_id","attempt_id","generation"}: raise MeshError("INVALID_ARGUMENT")
        record=self._record(peer,value,"status")
        if record["state"]=="RUNNING" and asyncio.get_running_loop().time()<record["lease_expires"]:
            record["lease_expires"]=min(record["expires"],asyncio.get_running_loop().time()+record["lease_ms"]/1000)
        result={"state":record["state"],"progress":record["progress"]}
        for key in ("result","error"):
            if key in record: result[key]=record[key]
        return result

    async def _snapshot(self,peer,value):
        if not isinstance(value,dict) or set(value)!={"task_id","attempt_id","generation"}: raise MeshError("INVALID_ARGUMENT")
        record=self._record(peer,value,"status")
        result={"state":record["state"],"progress":record["progress"]}
        for key in ("result","error"):
            if key in record: result[key]=record[key]
        return result

    async def _cancel(self,peer,value):
        if not isinstance(value,dict) or set(value)!={"task_id","attempt_id","generation","reason"} or not isinstance(value["reason"],str) or len(value["reason"])>128: raise MeshError("INVALID_ARGUMENT")
        record=self._record(peer,value,"cancel")
        if record["state"] not in _TERMINAL:
            record["state"]="CANCELLED"
            self._persist()
            if record["running"]: record["running"].cancel()
        return {"accepted":True}

    async def submit(self,peer,task_type,payload,*,endpoint=None,deadline_ms=10000,lease_ms=30000,agent_id=None,idempotency_key=None):
        if not isinstance(task_type,str) or not _TYPE.fullmatch(task_type) or type(deadline_ms) is not int or not 1<=deadline_ms<=300000 or type(lease_ms) is not int or not 1<=lease_ms<=30000:
            raise MeshError("INVALID_ARGUMENT")
        ids={"task_id":str(uuid.uuid4()),"attempt_id":str(uuid.uuid4()),"generation":0}
        key=idempotency_key if idempotency_key is not None else ids["task_id"]
        if not isinstance(key,str) or not 1<=len(key)<=128: raise MeshError("INVALID_ARGUMENT")
        try:
            encoded=canonical_json(payload)
        except (ValueError,UnicodeError) as exc: raise MeshError("INVALID_ARGUMENT") from exc
        if len(encoded)>65536: raise MeshError("RESOURCE_EXHAUSTED")
        digest=hashlib.sha256(encoded).hexdigest()
        offer={**ids,"type":task_type,"payload":payload,"deadline_ms":deadline_ms,"lease_ms":min(deadline_ms,lease_ms),
               "idempotency_key":key}
        if agent_id is not None: offer["agent_id"]=agent_id
        if len(self.owner_records)>=128:
            for key,record in list(self.owner_records.items()):
                if record["state"] in _TERMINAL and int(time.time()*1000)-record.get("updated",0)>3600000:
                    del self.owner_records[key]
        if len(self.owner_records)>=128: raise MeshError("RESOURCE_EXHAUSTED")
        self.owner_records[ids["task_id"]]={**ids,"peer":peer,"type":task_type,"state":"CREATED","updated":int(time.time()*1000),
                                             "lease_ms":offer["lease_ms"],"deadline_at":int(time.time()*1000)+deadline_ms,
                                             "digest":digest,"idempotency_key":key,"agent_id":agent_id}
        try:
            self._persist()
            response=await self.mesh.invoke(peer,"googly-23.tasks.offer",offer,endpoint=endpoint)
            if response!={"accepted":True}: raise MeshError("INVALID_FRAME")
            self._owner_update(ids["task_id"],{"state":"ACCEPTED"})
            started=await self.mesh.invoke(peer,"googly-23.tasks.start",ids,endpoint=endpoint)
            if started!={"started":True}: raise MeshError("INVALID_FRAME")
            self._owner_update(ids["task_id"],{"state":"RUNNING"})
        except BaseException:
            self._owner_update(ids["task_id"],{"state":"FAILED","error":"RECOVERY_UNCERTAIN"})
            raise
        return TaskHandle(self,peer,endpoint,ids,task_type)

    async def retry(self,task_id,payload,*,endpoint=None,deadline_ms=10000,lease_ms=30000,allow_ambiguous=False):
        """Explicit same-worker retry, fenced by a new attempt and generation."""
        record=self.owner_records.get(task_id)
        if record is None: raise MeshError("NOT_FOUND")
        if (record["state"] not in {"FAILED","CANCELLED","EXPIRED"} or record["generation"]>=_MAX_GENERATION or
                record.get("error")=="RECOVERY_UNCERTAIN" and allow_ambiguous is not True):
            raise MeshError("CONFLICT")
        if type(deadline_ms) is not int or not 1<=deadline_ms<=300000 or type(lease_ms) is not int or not 1<=lease_ms<=30000:
            raise MeshError("INVALID_ARGUMENT")
        try: encoded=canonical_json(payload)
        except (ValueError,UnicodeError) as exc: raise MeshError("INVALID_ARGUMENT") from exc
        if len(encoded)>65536: raise MeshError("RESOURCE_EXHAUSTED")
        if hashlib.sha256(encoded).hexdigest()!=record.get("digest") or not record.get("idempotency_key"):
            raise MeshError("CONFLICT")
        ids={"task_id":task_id,"attempt_id":str(uuid.uuid4()),"generation":record["generation"]+1}
        offer={**ids,"type":record["type"],"payload":payload,"deadline_ms":deadline_ms,
               "lease_ms":min(deadline_ms,lease_ms),"idempotency_key":record["idempotency_key"]}
        if record.get("agent_id") is not None: offer["agent_id"]=record["agent_id"]
        replacement={**record,**ids,"state":"CREATED","updated":int(time.time()*1000),
                     "lease_ms":offer["lease_ms"],"deadline_at":int(time.time()*1000)+deadline_ms}
        for key in ("result","error","progress"): replacement.pop(key,None)
        self.owner_records[task_id]=replacement
        try:
            self._persist()
        except Exception:
            self.owner_records[task_id]=record
            raise
        try:
            response=await self.mesh.invoke(record["peer"],"googly-23.tasks.offer",offer,endpoint=endpoint)
        except MeshError as exc:
            if exc.code in {"CONFLICT","FORBIDDEN","NOT_FOUND","INVALID_ARGUMENT","BUSY"}:
                self.owner_records[task_id]=record
                self._persist()
            else:
                self._owner_update(task_id,{"state":"FAILED","error":"RECOVERY_UNCERTAIN"})
            raise
        except BaseException:
            self._owner_update(task_id,{"state":"FAILED","error":"RECOVERY_UNCERTAIN"})
            raise
        try:
            if response!={"accepted":True}: raise MeshError("INVALID_FRAME")
            self._owner_update(task_id,{"state":"ACCEPTED"})
            started=await self.mesh.invoke(record["peer"],"googly-23.tasks.start",ids,endpoint=endpoint)
            if started!={"started":True}: raise MeshError("INVALID_FRAME")
            self._owner_update(task_id,{"state":"RUNNING"})
        except BaseException:
            self._owner_update(task_id,{"state":"FAILED","error":"RECOVERY_UNCERTAIN"})
            raise
        return TaskHandle(self,record["peer"],endpoint,ids,record["type"])
