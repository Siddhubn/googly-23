"""Worker journal recovery must never repeat an ambiguous handler effect."""
import asyncio
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
import uuid

from googly_23.tasks import Tasks
from googly_23.mesh import MeshError


class FakeMesh:
    def __init__(self):
        self.handlers={}
        self.remote=None
        self.caller="owner"
        self.denied=set()
    def register_rpc(self, name, handler): self.handlers[name]=handler
    def advertise(self, card): pass
    def _allowed(self, peer, grant): return grant not in self.denied
    async def invoke(self,peer,method,params,*,endpoint=None,timeout=10):
        return await self.remote.handlers[method](self.caller,params)


SCHEMA={"type":"object","properties":{"text":{"type":"string"}},"required":["text"]}


class JournalTests(unittest.IsolatedAsyncioTestCase):
    async def test_shared_retry_generation_vectors(self):
        vectors=json.loads((Path(__file__).resolve().parents[2]/"protocol/test-vectors/tasks.json").read_text())
        tasks=Tasks(FakeMesh())
        async def echo(payload,_ctx): return payload
        tasks.register_worker(vectors["type"],echo,SCHEMA,SCHEMA,idempotent=True)
        attempts=[]
        for generation,attempt_id in zip(vectors["generations"],vectors["attempt_ids"]):
            ids={"task_id":vectors["task_id"],"attempt_id":attempt_id,"generation":generation}
            offer={**ids,"type":vectors["type"],"payload":vectors["payload"],"deadline_ms":10000,
                   "lease_ms":10000,"idempotency_key":vectors["idempotency_key"]}
            self.assertEqual(await tasks._offer("owner",offer),{"accepted":True})
            attempts.append(ids)
            if generation:
                with self.assertRaises(MeshError) as stale:
                    await tasks._snapshot("owner",attempts[-2])
                self.assertEqual(stale.exception.code,"NOT_FOUND")
            await tasks._cancel("owner",{**ids,"reason":"advance vector"})
        with self.assertRaises(MeshError) as beyond:
            await tasks._offer("owner",{**offer,"generation":3})
        self.assertEqual(beyond.exception.code,"INVALID_ARGUMENT")

    async def test_explicit_idempotent_retry_fences_old_attempt(self):
        with tempfile.TemporaryDirectory() as root:
            worker_mesh=FakeMesh();worker=Tasks(worker_mesh,journal_path=Path(root)/"worker.json")
            calls=[]
            async def retryable(payload,_ctx):
                calls.append(payload)
                if len(calls)<3: raise RuntimeError("test failure")
                return payload
            worker.register_worker("demo.retry",retryable,SCHEMA,SCHEMA,idempotent=True)
            owner_mesh=FakeMesh();owner_mesh.remote=worker_mesh
            owner=Tasks(owner_mesh,journal_path=Path(root)/"owner.json")
            first=await owner.submit("worker","demo.retry",{"text":"same"})
            self.assertEqual((await first.wait())["state"],"FAILED")
            await worker.records[first.ids["task_id"]]["running"]
            with self.assertRaises(MeshError): await owner.retry(first.ids["task_id"],{"text":"changed"})
            second=await owner.retry(first.ids["task_id"],{"text":"same"})
            self.assertEqual(second.ids["generation"],1)
            self.assertNotEqual(second.ids["attempt_id"],first.ids["attempt_id"])
            with self.assertRaises(MeshError): await first.status()
            with self.assertRaises(MeshError): await worker._snapshot("owner",first.ids)
            with self.assertRaises(MeshError):
                await owner._complete("worker",{**first.ids,"state":"COMPLETED","result":{"text":"stale"}})
            self.assertEqual((await second.wait())["state"],"FAILED")
            await worker.records[first.ids["task_id"]]["running"]
            restored_worker_mesh=FakeMesh();restored_worker=Tasks(restored_worker_mesh,journal_path=Path(root)/"worker.json")
            restored_worker.register_worker("demo.retry",retryable,SCHEMA,SCHEMA,idempotent=True)
            restored_owner_mesh=FakeMesh();restored_owner_mesh.remote=restored_worker_mesh
            restored_owner=Tasks(restored_owner_mesh,journal_path=Path(root)/"owner.json")
            third=await restored_owner.retry(first.ids["task_id"],{"text":"same"})
            self.assertEqual(third.ids["generation"],2)
            self.assertEqual((await third.wait())["result"],{"text":"same"})
            with self.assertRaises(MeshError): await restored_owner.retry(first.ids["task_id"],{"text":"same"})
            self.assertEqual(len(calls),3)

    async def test_retry_rejects_non_idempotent_worker(self):
        worker_mesh=FakeMesh();worker=Tasks(worker_mesh)
        async def fail(_payload,_ctx): raise RuntimeError("failed")
        worker.register_worker("demo.unsafe",fail,SCHEMA,SCHEMA)
        owner_mesh=FakeMesh();owner_mesh.remote=worker_mesh
        owner=Tasks(owner_mesh)
        first=await owner.submit("worker","demo.unsafe",{"text":"same"})
        self.assertEqual((await first.wait())["state"],"FAILED")
        await worker.records[first.ids["task_id"]]["running"]
        with self.assertRaises(MeshError) as denied:
            await owner.retry(first.ids["task_id"],{"text":"same"})
        self.assertEqual(denied.exception.code,"CONFLICT")
        self.assertEqual(worker.records[first.ids["task_id"]]["generation"],0)
        self.assertEqual(owner.owner_status(first.ids["task_id"])["generation"],0)

    async def test_corrupt_retry_metadata_is_rejected(self):
        with tempfile.TemporaryDirectory() as root:
            path=Path(root)/"owner.json"
            owner=Tasks(FakeMesh(),journal_path=path)
            record={"task_id":str(uuid.uuid4()),"attempt_id":str(uuid.uuid4()),"generation":1,
                    "peer":"worker","type":"demo.retry","state":"FAILED","updated":1000,
                    "digest":"not-a-digest","idempotency_key":"same"}
            owner.owner_records[record["task_id"]]=record
            owner._persist()
            with self.assertRaises(MeshError) as invalid:
                Tasks(FakeMesh(),journal_path=path)
            self.assertEqual(invalid.exception.code,"INVALID_ARGUMENT")

    async def test_owner_reconciles_confirmed_result_after_both_journals_restart(self):
        with tempfile.TemporaryDirectory() as root:
            worker_path=Path(root)/"worker.json";owner_path=Path(root)/"owner.json"
            worker_mesh=FakeMesh();worker=Tasks(worker_mesh,journal_path=worker_path)
            calls=[]
            async def echo(payload, _ctx):
                calls.append(1)
                return payload
            worker.register_worker("demo.echo",echo,SCHEMA,SCHEMA)
            owner_mesh=FakeMesh();owner_mesh.remote=worker_mesh
            owner=Tasks(owner_mesh,journal_path=owner_path)
            handle=await owner.submit("worker","demo.echo",{"text":"recovered"})
            await worker.records[handle.ids["task_id"]]["running"]
            worker_mesh=FakeMesh();restored_worker=Tasks(worker_mesh,journal_path=worker_path)
            restored_mesh=FakeMesh();restored_mesh.remote=worker_mesh
            restored=Tasks(restored_mesh,journal_path=owner_path)
            task_id=handle.ids["task_id"]
            self.assertEqual(restored.owner_status(task_id)["error"],"RECOVERY_UNCERTAIN")
            worker_mesh.denied.add("tasks.status:demo.echo")
            with self.assertRaises(MeshError) as denied:
                await restored.reconcile(task_id)
            self.assertEqual(denied.exception.code,"FORBIDDEN")
            worker_mesh.denied.clear()
            snapshot=worker_mesh.handlers["googly-23.tasks.snapshot"]
            async def malformed(_peer,_value): return {"state":"COMPLETED","progress":2}
            worker_mesh.handlers["googly-23.tasks.snapshot"]=malformed
            with self.assertRaises(MeshError) as invalid:
                await restored.reconcile(task_id)
            self.assertEqual(invalid.exception.code,"INVALID_FRAME")
            self.assertEqual(restored.owner_status(task_id)["error"],"RECOVERY_UNCERTAIN")
            worker_mesh.handlers["googly-23.tasks.snapshot"]=snapshot
            self.assertEqual((await restored.reconcile(task_id))["result"],{"text":"recovered"})
            self.assertEqual(len(calls),1)
            restored_mesh.remote=None
            self.assertEqual((await restored.reconcile(task_id))["state"],"COMPLETED")

    async def test_reconcile_does_not_renew_running_worker(self):
        with tempfile.TemporaryDirectory() as root:
            worker_mesh=FakeMesh();worker=Tasks(worker_mesh)
            async def slow(payload, _ctx):
                await asyncio.sleep(.25)
                return payload
            worker.register_worker("demo.slow",slow,SCHEMA,SCHEMA)
            owner_mesh=FakeMesh();owner_mesh.remote=worker_mesh
            path=Path(root)/"owner.json";owner=Tasks(owner_mesh,journal_path=path)
            handle=await owner.submit("worker","demo.slow",{"text":"unsafe"},deadline_ms=500,lease_ms=80)
            recovered=Tasks(owner_mesh,journal_path=path)
            task_id=handle.ids["task_id"]
            before=worker.records[task_id]["lease_expires"]
            self.assertEqual((await recovered.reconcile(task_id))["error"],"RECOVERY_UNCERTAIN")
            self.assertEqual(worker.records[task_id]["lease_expires"],before)
            await asyncio.sleep(.14)
            self.assertEqual((await recovered.reconcile(task_id))["state"],"EXPIRED")

    async def test_cancel_ack_after_completion_preserves_owner_result(self):
        worker_mesh=FakeMesh();owner_mesh=FakeMesh();owner_mesh.remote=worker_mesh
        worker=Tasks(worker_mesh);owner=Tasks(owner_mesh)
        async def echo(payload, _ctx): return payload
        worker.register_worker("demo.echo",echo,SCHEMA,SCHEMA)
        handle=await owner.submit("worker","demo.echo",{"text":"already done"})
        await worker.records[handle.ids["task_id"]]["running"]
        self.assertEqual(owner.owner_status(handle.ids["task_id"])["state"],"RUNNING")
        self.assertEqual(await handle.cancel(),{"accepted":True})
        self.assertEqual(owner.owner_status(handle.ids["task_id"])["state"],"COMPLETED")
        self.assertEqual(owner.owner_status(handle.ids["task_id"])["result"],{"text":"already done"})

    async def test_heartbeat_renews_short_lease_and_reports_progress(self):
        worker_mesh=FakeMesh();owner_mesh=FakeMesh()
        worker_mesh.remote=owner_mesh;worker_mesh.caller="worker"
        owner_mesh.remote=worker_mesh
        worker=Tasks(worker_mesh);owner=Tasks(owner_mesh)
        async def slow(payload, ctx):
            ctx.report_progress(.5)
            await asyncio.sleep(.65)
            return payload
        worker.register_worker("demo.slow",slow,SCHEMA,SCHEMA)
        handle=await owner.submit("worker","demo.slow",{"text":"renewed"},deadline_ms=1500,lease_ms=300)
        await asyncio.sleep(.42)
        self.assertEqual(owner.owner_status(handle.ids["task_id"])["progress"],.5)
        await worker.records[handle.ids["task_id"]]["running"]
        self.assertEqual(owner.owner_status(handle.ids["task_id"])["state"],"COMPLETED")
        stale={**handle.ids,"progress":.8}
        self.assertEqual(await owner._heartbeat("worker",stale),{"renewed":False})
        with self.assertRaises(MeshError) as wrong:
            await owner._heartbeat("worker",{**stale,"attempt_id":str(uuid.uuid4())})
        self.assertEqual(wrong.exception.code,"NOT_FOUND")
        owner_mesh.denied.add("tasks.callback:demo.slow")
        with self.assertRaises(MeshError) as denied:
            await owner._heartbeat("worker",stale)
        self.assertEqual(denied.exception.code,"FORBIDDEN")

    async def test_completion_callback_binds_worker_attempt_and_grant(self):
        worker_mesh=FakeMesh();owner_mesh=FakeMesh()
        worker_mesh.remote=owner_mesh;worker_mesh.caller="worker"
        owner_mesh.remote=worker_mesh
        worker=Tasks(worker_mesh);owner=Tasks(owner_mesh)
        async def echo(payload, _ctx): return payload
        worker.register_worker("demo.echo",echo,SCHEMA,SCHEMA)
        handle=await owner.submit("worker","demo.echo",{"text":"callback"})
        await worker.records[handle.ids["task_id"]]["running"]
        self.assertEqual(owner.owner_status(handle.ids["task_id"])["result"],{"text":"callback"})
        callback={**handle.ids,"state":"COMPLETED","result":{"text":"callback"},"progress":1}
        self.assertEqual(await owner._complete("worker",callback),{"accepted":True})
        self.assertEqual(await owner._complete("worker",{**callback,"result":{"text":"changed"}}),{"accepted":False})
        with self.assertRaises(MeshError) as stale:
            await owner._complete("worker",{**callback,"attempt_id":str(uuid.uuid4())})
        self.assertEqual(stale.exception.code,"NOT_FOUND")
        premature={**callback,"task_id":str(uuid.uuid4()),"attempt_id":str(uuid.uuid4())}
        owner.owner_records[premature["task_id"]]={**premature,"peer":"worker","type":"demo.echo","state":"CREATED","updated":0}
        with self.assertRaises(MeshError) as early:
            await owner._complete("worker",premature)
        self.assertEqual(early.exception.code,"CONFLICT")
        owner_mesh.denied.add("tasks.callback:demo.echo")
        with self.assertRaises(MeshError) as denied:
            await owner._complete("worker",callback)
        self.assertEqual(denied.exception.code,"FORBIDDEN")

    async def test_owner_journal_interchanges_with_node(self):
        root_dir=Path(__file__).resolve().parents[2]
        with tempfile.TemporaryDirectory() as root:
            path=Path(root)/"python-owner.json"
            worker_mesh=FakeMesh();worker=Tasks(worker_mesh)
            async def echo(payload, _ctx): return payload
            worker.register_worker("demo.echo",echo,SCHEMA,SCHEMA)
            owner_mesh=FakeMesh();owner_mesh.remote=worker_mesh
            owner=Tasks(owner_mesh,journal_path=path)
            handle=await owner.submit("worker","demo.echo",{"text":"from python"})
            await handle.wait()
            read_script="""import { Tasks } from './packages/typescript/dist/tasks.js';
const mesh={registerRpc(){}};
const task=new Tasks(mesh,process.argv[1]);
console.log(JSON.stringify(task.ownerStatus(process.argv[2])));"""
            result=subprocess.run(["node","--input-type=module","-e",read_script,str(path),handle.ids["task_id"]],cwd=root_dir,capture_output=True,text=True,check=True)
            self.assertEqual(json.loads(result.stdout)["result"],{"text":"from python"})

            node_path=Path(root)/"node-owner.json"
            write_script="""import { Tasks } from './packages/typescript/dist/tasks.js';
const mesh={registerRpc(){},invoke(_peer,method){return method.endsWith('offer')?{accepted:true}:{started:true};}};
const task=new Tasks(mesh,process.argv[1]);
const handle=await task.submit('worker','demo.echo',{text:'from node'});
console.log(handle.ids.task_id);"""
            result=subprocess.run(["node","--input-type=module","-e",write_script,str(node_path)],cwd=root_dir,capture_output=True,text=True,check=True)
            restored=Tasks(FakeMesh(),journal_path=node_path)
            self.assertEqual(restored.owner_status(result.stdout.strip())["error"],"RECOVERY_UNCERTAIN")

    async def test_generation_one_owner_journal_interchanges_with_node(self):
        root_dir=Path(__file__).resolve().parents[2]
        with tempfile.TemporaryDirectory() as root:
            path=Path(root)/"python-owner.json"
            worker_mesh=FakeMesh();worker=Tasks(worker_mesh)
            calls=0
            async def retryable(payload,_ctx):
                nonlocal calls
                calls+=1
                if calls==1: raise RuntimeError("test failure")
                return payload
            worker.register_worker("demo.retry",retryable,SCHEMA,SCHEMA,idempotent=True)
            owner_mesh=FakeMesh();owner_mesh.remote=worker_mesh
            owner=Tasks(owner_mesh,journal_path=path)
            first=await owner.submit("worker","demo.retry",{"text":"python"})
            await first.wait()
            await worker.records[first.ids["task_id"]]["running"]
            second=await owner.retry(first.ids["task_id"],{"text":"python"})
            await second.wait()
            read_script="""import { Tasks } from './packages/typescript/dist/tasks.js';
const task=new Tasks({registerRpc(){}},process.argv[1]);
console.log(JSON.stringify(task.ownerStatus(process.argv[2])));"""
            result=subprocess.run(["node","--input-type=module","-e",read_script,str(path),first.ids["task_id"]],
                                  cwd=root_dir,capture_output=True,text=True,check=True)
            self.assertEqual(json.loads(result.stdout)["generation"],1)

            node_path=Path(root)/"node-owner.json"
            write_script="""import { Tasks } from './packages/typescript/dist/tasks.js';
const mesh={registerRpc(){},invoke(_peer,method){return method.endsWith('offer')?{accepted:true}:{started:true};}};
const task=new Tasks(mesh,process.argv[1]);
const first=await task.submit('worker','demo.retry',{text:'node'});
task.updateOwner(first.ids.task_id,{state:'FAILED',error:'INTERNAL'});
await task.retry(first.ids.task_id,{text:'node'});
console.log(first.ids.task_id);"""
            result=subprocess.run(["node","--input-type=module","-e",write_script,str(node_path)],
                                  cwd=root_dir,capture_output=True,text=True,check=True)
            restored=Tasks(FakeMesh(),journal_path=node_path)
            self.assertEqual(restored.owner_status(result.stdout.strip())["generation"],1)

    async def test_owner_result_and_uncertain_restart_are_durable(self):
        with tempfile.TemporaryDirectory() as root:
            worker_mesh=FakeMesh();worker=Tasks(worker_mesh)
            async def echo(payload, _ctx): return payload
            worker.register_worker("demo.echo",echo,SCHEMA,SCHEMA)
            owner_mesh=FakeMesh();owner_mesh.remote=worker_mesh
            path=Path(root)/"owner.json"
            owner=Tasks(owner_mesh,journal_path=path)
            handle=await owner.submit("worker","demo.echo",{"text":"complete"})
            self.assertEqual((await handle.wait())["state"],"COMPLETED")
            restored=Tasks(FakeMesh(),journal_path=path)
            self.assertEqual(restored.owner_status(handle.ids["task_id"])["result"],{"text":"complete"})
            pending=await owner.submit("worker","demo.echo",{"text":"uncertain"})
            recovered=Tasks(FakeMesh(),journal_path=path)
            self.assertEqual(recovered.owner_status(pending.ids["task_id"])["error"],"RECOVERY_UNCERTAIN")

    async def test_owner_rejects_bad_status_and_preserves_terminal_result(self):
        with tempfile.TemporaryDirectory() as root:
            worker_mesh=FakeMesh();worker=Tasks(worker_mesh)
            async def echo(payload, _ctx): return payload
            worker.register_worker("demo.echo",echo,SCHEMA,SCHEMA)
            owner_mesh=FakeMesh();owner_mesh.remote=worker_mesh
            owner=Tasks(owner_mesh,journal_path=Path(root)/"tasks.json")
            handle=await owner.submit("worker","demo.echo",{"text":"complete"})
            await handle.wait()
            task_id=handle.ids["task_id"]
            with self.assertRaises(MeshError):
                owner._owner_update(task_id,{"state":"RUNNING","progress":2})
            owner._owner_update(task_id,{"state":"RUNNING"})
            self.assertEqual(owner.owner_status(task_id)["result"],{"text":"complete"})

    async def test_lease_loss_fences_result_and_status_renews(self):
        with tempfile.TemporaryDirectory() as root:
            tasks=Tasks(FakeMesh(),journal_path=Path(root)/"tasks.json")
            async def slow(payload, _ctx):
                try: await asyncio.sleep(.18)
                except asyncio.CancelledError: raise MeshError("INVALID_ARGUMENT")
                return payload
            tasks.register_worker("demo.slow",slow,SCHEMA,SCHEMA)
            async def create(lease_ms=40):
                ids={"task_id":str(uuid.uuid4()),"attempt_id":str(uuid.uuid4()),"generation":0}
                offer={**ids,"type":"demo.slow","payload":{"text":"done"},"deadline_ms":1000,
                       "lease_ms":lease_ms,"idempotency_key":ids["task_id"]}
                await tasks._offer("peer",offer)
                await tasks._start("peer",ids)
                return ids
            lost=await create()
            await asyncio.sleep(.10)
            self.assertEqual((await tasks._status("peer",lost))["error"],"LEASE_EXPIRED")
            self.assertEqual((await tasks._status("peer",lost))["state"],"EXPIRED")
            renewed=await create(lease_ms=120)
            for _ in range(30):
                await asyncio.sleep(.025)
                status=await tasks._status("peer",renewed)
                if status["state"]=="COMPLETED":
                    break
            self.assertEqual(status["state"],"COMPLETED")

    async def test_completed_result_and_idempotency_survive_restart(self):
        with tempfile.TemporaryDirectory() as root:
            path=Path(root)/"tasks.json"
            tasks=Tasks(FakeMesh(),journal_path=path)
            calls=[]
            async def echo(payload, _ctx):
                calls.append(1)
                return payload
            tasks.register_worker("demo.echo",echo,SCHEMA,SCHEMA)
            ids={"task_id":str(uuid.uuid4()),"attempt_id":str(uuid.uuid4()),"generation":0}
            offer={**ids,"type":"demo.echo","payload":{"text":"hello"},"deadline_ms":10000,
                   "lease_ms":10000,"idempotency_key":"same"}
            self.assertEqual(await tasks._offer("peer",offer),{"accepted":True})
            self.assertEqual(os.stat(path).st_mode & 0o777,0o600)
            await tasks._start("peer",ids)
            await tasks.records[ids["task_id"]]["running"]
            restored=Tasks(FakeMesh(),journal_path=path)
            restored.register_worker("demo.echo",echo,SCHEMA,SCHEMA)
            self.assertEqual((await restored._status("peer",ids))["result"],{"text":"hello"})
            self.assertEqual(await restored._offer("peer",offer),{"accepted":True})
            self.assertEqual(await restored._start("peer",ids),{"started":True})
            self.assertEqual(len(calls),1)
            with self.assertRaises(MeshError) as conflict:
                await restored._offer("peer",{**offer,"payload":{"text":"changed"}})
            self.assertEqual(conflict.exception.code,"CONFLICT")

    async def test_running_job_recovers_as_uncertain_without_reexecution(self):
        with tempfile.TemporaryDirectory() as root:
            path=Path(root)/"tasks.json"
            tasks=Tasks(FakeMesh(),journal_path=path)
            async def echo(payload, _ctx): return payload
            tasks.register_worker("demo.echo",echo,SCHEMA,SCHEMA)
            ids={"task_id":str(uuid.uuid4()),"attempt_id":str(uuid.uuid4()),"generation":0}
            offer={**ids,"type":"demo.echo","payload":{"text":"side effect"},"deadline_ms":10000,
                   "lease_ms":10000,"idempotency_key":"unsafe"}
            await tasks._offer("peer",offer)
            restored=Tasks(FakeMesh(),journal_path=path)
            restored.register_worker("demo.echo",echo,SCHEMA,SCHEMA)
            self.assertEqual((await restored._status("peer",ids))["error"],"RECOVERY_UNCERTAIN")
            self.assertEqual(await restored._offer("peer",offer),{"accepted":False})
            self.assertEqual(await restored._start("peer",ids),{"started":False})
