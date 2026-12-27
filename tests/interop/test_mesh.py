"""Real loopback TLS tests. Run with PYTHONPATH=packages/python/src python3 -m unittest discover -s tests/interop."""
import asyncio
import base64
import hashlib
import json
import os
import ssl
from pathlib import Path
import tempfile
import time
import unittest
import uuid
from googly_23 import Mesh
from googly_23.files import build_manifest, canonical_json, manifest_digest
from googly_23.mesh import MeshError, frame
from googly_23.ai import LocalAI
from googly_23.tasks import Tasks
from googly_23.agents import Agents
from googly_23.wire import decode, encode, read_frame, MAX

ROOT = Path(__file__).resolve().parents[2]
GRANTS = ["message.receive", "message.request", "capability.list", "rpc.invoke:test.echo",
          "rpc.invoke:test.slow", "event.subscribe:orders.created", "event.receive:orders.created"]

class Node:
    async def start(self, path, host=None, port=None):
        env=os.environ.copy()
        if host:
            env["GOOGLY23_TEST_HOST"]=host
        if port is not None:
            env["GOOGLY23_TEST_PORT"]=str(port)
        self.proc = await asyncio.create_subprocess_exec("node", str(ROOT/"packages/typescript/tests/worker.mjs"), str(path),
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, env=env)
        self.info = json.loads(await self.proc.stdout.readline())
        self.id, self.port = self.info["id"], self.info["port"]
        return self
    async def cmd(self, **c):
        self.proc.stdin.write(json.dumps(c).encode()+b"\n")
        await self.proc.stdin.drain()
        line = await asyncio.wait_for(self.proc.stdout.readline(), 15)
        if not line:
            raise RuntimeError("node worker exited")
        return json.loads(line)
    async def close(self):
        await self.cmd(op="close")
        self.proc.stdin.close()
        try:
            await asyncio.wait_for(self.proc.wait(), 3)
        except TimeoutError:
            self.proc.kill()
            await self.proc.wait()

class Wire(unittest.TestCase):
    def test_vectors(self):
        vectors=json.loads((ROOT/"protocol/test-vectors/frames.json").read_text())["vectors"]
        for v in vectors:
            with self.subTest(v=v["name"]):
                raw=bytes.fromhex(v["frame_hex"])
                if v["valid"]:
                    self.assertEqual(decode(raw),v["expected"])
                else:
                    with self.assertRaises((ValueError, UnicodeError)):
                        decode(raw)

class Interop(unittest.IsolatedAsyncioTestCase):
    async def test_python_maintained_session_resubscribes_after_node_restart(self):
        with tempfile.TemporaryDirectory() as tmp:
            python_peer=await Mesh(Path(tmp)/"python").start()
            node_path=Path(tmp)/"node"
            node_peer=await Node().start(node_path)
            handle=None
            events=asyncio.Queue()
            try:
                grants=["event.subscribe:orders.created","event.receive:orders.created","rpc.invoke:test.slow"]
                invitation=node_peer.info["invite"]
                python_peer.pair(invitation,verified_fingerprint=invitation["cert_sha256"],grants=grants)
                await node_peer.cmd(op="pair",invite=python_peer.export_invitation(),grants=grants)
                port=node_peer.port
                handle=python_peer.maintain(node_peer.id,topics=["orders.created"],
                    on_event=events.put_nowait,endpoint=("127.0.0.1",port))
                await handle.wait_ready()
                self.assertTrue((await node_peer.cmd(op="publish",topic="orders.created",value={"n":1}))[python_peer.id]["success"])
                self.assertEqual((await asyncio.wait_for(events.get(),3))["data"],{"n":1})
                in_flight=asyncio.create_task(python_peer.sessions[node_peer.id].invoke("test.slow",{"hold":True},timeout=5))
                await asyncio.sleep(.05)
                await node_peer.close()
                with self.assertRaises(MeshError) as lost:
                    await in_flight
                self.assertEqual(lost.exception.code,"UNAVAILABLE")
                for _ in range(40):
                    if not handle.ready.is_set(): break
                    await asyncio.sleep(.05)
                self.assertFalse(handle.ready.is_set())
                await asyncio.sleep(1.5)
                node_peer=await Node().start(node_path,port=port)
                await handle.wait_ready(10)
                self.assertTrue((await node_peer.cmd(op="publish",topic="orders.created",value={"n":2}))[python_peer.id]["success"])
                self.assertEqual((await asyncio.wait_for(events.get(),3))["data"],{"n":2})
                await python_peer.revoke(node_peer.id)
                for _ in range(40):
                    if handle.stopped: break
                    await asyncio.sleep(.05)
                self.assertTrue(handle.stopped)
            finally:
                if handle: await handle.close()
                await asyncio.gather(python_peer.close(),node_peer.close())

    async def test_node_maintained_session_resubscribes_after_python_restart(self):
        with tempfile.TemporaryDirectory() as tmp:
            python_path=Path(tmp)/"python"
            python_peer=await Mesh(python_path).start()
            node_peer=await Node().start(Path(tmp)/"node")
            try:
                grants=["event.subscribe:orders.created","event.receive:orders.created"]
                invitation=node_peer.info["invite"]
                python_peer.pair(invitation,verified_fingerprint=invitation["cert_sha256"],grants=grants)
                await node_peer.cmd(op="pair",invite=python_peer.export_invitation(),grants=grants)
                port=python_peer.port
                endpoint={"host":"127.0.0.1","port":port}
                self.assertTrue(await node_peer.cmd(op="maintain",peer=python_peer.id,
                    topics=["orders.created"],endpoint=endpoint))
                self.assertTrue(await node_peer.cmd(op="maintainReady",peer=python_peer.id))
                self.assertTrue((await python_peer.publish("orders.created",{"n":1}))[node_peer.id]["success"])
                for _ in range(30):
                    received=await node_peer.cmd(op="maintainedEvents")
                    if received: break
                    await asyncio.sleep(.05)
                self.assertEqual(received[0]["data"],{"n":1})
                await python_peer.close()
                await asyncio.sleep(1.5)
                python_peer=await Mesh(python_path,port=port).start()
                self.assertTrue(await node_peer.cmd(op="maintainReady",peer=python_peer.id,timeoutMs=10000))
                self.assertTrue((await python_peer.publish("orders.created",{"n":2}))[node_peer.id]["success"])
                for _ in range(30):
                    received=await node_peer.cmd(op="maintainedEvents")
                    if received: break
                    await asyncio.sleep(.05)
                self.assertEqual(received[0]["data"],{"n":2})
                self.assertTrue(await node_peer.cmd(op="revoke",peer=python_peer.id))
                await asyncio.sleep(.3)
                denied=await node_peer.cmd(op="maintainReady",peer=python_peer.id,timeoutMs=1000)
                self.assertEqual(denied["error"],"UNAUTHENTICATED")
                self.assertTrue(await node_peer.cmd(op="maintainClose",peer=python_peer.id))
            finally:
                await asyncio.gather(python_peer.close(),node_peer.close())

    async def test_maintained_session_close_during_outage_both_sdks(self):
        with tempfile.TemporaryDirectory() as tmp:
            python_client=await Mesh(Path(tmp)/"python-client").start()
            node_peer=await Node().start(Path(tmp)/"node-peer")
            try:
                invite=node_peer.info["invite"]
                python_client.pair(invite,verified_fingerprint=invite["cert_sha256"])
                port=node_peer.port
                await node_peer.close()
                handle=python_client.maintain(node_peer.id,endpoint=("127.0.0.1",port))
                await asyncio.sleep(.2)
                await asyncio.wait_for(handle.close(),1)
                self.assertFalse(python_client.maintained)
            finally:
                await python_client.close()

            python_peer=await Mesh(Path(tmp)/"python-peer").start()
            node_client=await Node().start(Path(tmp)/"node-client")
            try:
                await node_client.cmd(op="pair",invite=python_peer.export_invitation(),grants=[])
                port=python_peer.port
                await python_peer.close()
                self.assertTrue(await node_client.cmd(op="maintain",peer=python_peer.id,
                    endpoint={"host":"127.0.0.1","port":port},topics=[]))
                await asyncio.sleep(.2)
                self.assertTrue(await asyncio.wait_for(node_client.cmd(op="maintainClose",peer=python_peer.id),1))
            finally:
                await node_client.close()

    async def test_python_listener_caps_stalled_tls_handshakes(self):
        with tempfile.TemporaryDirectory() as tmp:
            server=await Mesh(Path(tmp)/"server").start()
            clients=[]
            peer=None
            try:
                async def open_raw():
                    try:
                        reader,writer=await asyncio.wait_for(
                            asyncio.open_connection("127.0.0.1",server.port),1)
                        clients.append(writer)
                    except (OSError,TimeoutError):
                        pass
                await asyncio.gather(*(open_raw() for _ in range(40)))
                await asyncio.sleep(.05)
                self.assertLessEqual(len(server.pending_tls),8)
                self.assertGreater(len(server.pending_tls),0)
                for writer in clients:
                    writer.close()
                await asyncio.gather(*(writer.wait_closed() for writer in clients),return_exceptions=True)
                await asyncio.sleep(.1)
                self.assertEqual(len(server.pending_tls),0)
                peer=await Mesh(Path(tmp)/"peer").start()
                server_invite=server.export_invitation()
                peer_invite=peer.export_invitation()
                server.pair(peer_invite,verified_fingerprint=peer_invite["cert_sha256"])
                peer.pair(server_invite,verified_fingerprint=server_invite["cert_sha256"])
                await peer.connect(server.id,endpoint=("127.0.0.1",server.port))
                _,stalled=await asyncio.open_connection("127.0.0.1",server.port)
                clients.append(stalled)
                await asyncio.sleep(.05)
                self.assertEqual(len(server.pending_tls),1)
                await asyncio.wait_for(server.close(),1)
                self.assertEqual(len(server.pending_tls),0)
            finally:
                for writer in clients:
                    writer.close()
                if peer:
                    await peer.close()
                await server.close()

    async def test_bounded_reconnect_after_peer_restart_in_both_directions(self):
        with tempfile.TemporaryDirectory() as tmp:
            python_path=Path(tmp)/"python";node_path=Path(tmp)/"node"
            python_peer=await Mesh(python_path).start()
            node_peer=await Node().start(node_path)
            try:
                invitation=node_peer.info["invite"]
                python_peer.pair(invitation,verified_fingerprint=invitation["cert_sha256"],grants=["message.receive"])
                await node_peer.cmd(op="pair",invite=python_peer.export_invitation(),grants=["message.receive"])
                node_id,node_port=node_peer.id,node_peer.port
                python_id,python_port=python_peer.id,python_peer.port
                await python_peer.connect(node_id,endpoint=("127.0.0.1",node_port))
                await node_peer.cmd(op="connect",peer=python_id,endpoint={"host":"127.0.0.1","port":python_port})

                await node_peer.close()
                reopening=asyncio.create_task(python_peer.reconnect(node_id,
                    endpoint=("127.0.0.1",node_port),timeout=3))
                await asyncio.sleep(.4)
                node_peer=await Node().start(node_path,port=node_port)
                self.assertEqual(node_peer.id,node_id)
                await asyncio.wait_for(reopening,3)
                self.assertEqual(await python_peer.send(node_id,"after Node restart"),{"status":"accepted"})
                self.assertEqual((await node_peer.cmd(op="receive"))["value"],"after Node restart")

                await python_peer.close()
                reopening=asyncio.create_task(node_peer.cmd(op="reconnect",peer=python_id,
                    endpoint={"host":"127.0.0.1","port":python_port},timeoutMs=3000))
                await asyncio.sleep(.4)
                python_peer=await Mesh(python_path,port=python_port).start()
                self.assertEqual(python_peer.id,python_id)
                self.assertTrue(await asyncio.wait_for(reopening,3))
                self.assertEqual(await node_peer.cmd(op="send",peer=python_id,value="after Python restart",
                    endpoint={"host":"127.0.0.1","port":python_port}),{"status":"accepted"})
                self.assertEqual((await python_peer.inbox.get())[1],"after Python restart")

                self.assertTrue(await node_peer.cmd(op="revoke",peer=python_id))
                denied_node=await node_peer.cmd(op="reconnect",peer=python_id,
                    endpoint={"host":"127.0.0.1","port":python_port},timeoutMs=3000)
                self.assertEqual(denied_node["error"],"UNAUTHENTICATED")
                await python_peer.revoke(node_id)
                with self.assertRaises(MeshError) as denied:
                    await python_peer.reconnect(node_id,endpoint=("127.0.0.1",node_port),timeout=3)
                self.assertEqual(denied.exception.code,"UNAUTHENTICATED")
            finally:
                await asyncio.gather(python_peer.close(),node_peer.close())

    async def test_idempotent_retry_generation_cross_language(self):
        task_grants=["rpc.invoke:googly-23.tasks.offer","rpc.invoke:googly-23.tasks.start",
                     "rpc.invoke:googly-23.tasks.status","rpc.invoke:googly-23.tasks.complete",
                     "rpc.invoke:googly-23.tasks.heartbeat","tasks.submit:demo.retry",
                     "tasks.status:demo.retry","tasks.callback:demo.retry"]
        schema={"type":"object","properties":{"text":{"type":"string"}},"required":["text"]}
        with tempfile.TemporaryDirectory() as tmp:
            python_peer=await Mesh(Path(tmp)/"python").start()
            node_peer=await Node().start(Path(tmp)/"node")
            tasks=Tasks(python_peer)
            calls=[]
            async def retryable(payload,_context):
                calls.append(payload)
                if len(calls)==1: raise RuntimeError("test attempt failure")
                return payload
            tasks.register_worker("demo.retry",retryable,schema,schema,idempotent=True)
            try:
                invitation=node_peer.info["invite"]
                python_peer.pair(invitation,verified_fingerprint=invitation["cert_sha256"],grants=task_grants)
                await node_peer.cmd(op="pair",invite=python_peer.export_invitation(),grants=task_grants)
                python_peer.endpoints[node_peer.id]=("127.0.0.1",node_peer.port)
                node_endpoint={"host":"127.0.0.1","port":python_peer.port}
                await node_peer.cmd(op="connect",peer=python_peer.id,endpoint=node_endpoint)
                first=await tasks.submit(node_peer.id,"demo.retry",{"text":"Python owner"},
                                         endpoint=("127.0.0.1",node_peer.port))
                self.assertEqual((await first.wait())["state"],"FAILED")
                second=await tasks.retry(first.ids["task_id"],{"text":"Python owner"},
                                         endpoint=("127.0.0.1",node_peer.port))
                self.assertEqual(second.ids["generation"],1)
                self.assertEqual((await second.wait())["result"],{"text":"Python owner"})
                self.assertTrue(await node_peer.cmd(op="taskSubmit",key="retry",peer=python_peer.id,
                                                    payload={"text":"Node owner"},endpoint=node_endpoint))
                self.assertEqual((await node_peer.cmd(op="taskWait",key="retry"))["state"],"FAILED")
                old_ids=await node_peer.cmd(op="taskIds",key="retry")
                await tasks.records[old_ids["task_id"]]["running"]
                new_ids=await node_peer.cmd(op="taskRetry",key="retry",payload={"text":"Node owner"},endpoint=node_endpoint)
                self.assertEqual(new_ids.get("generation"),1,new_ids)
                self.assertEqual((await node_peer.cmd(op="taskWait",key="retry"))["result"],{"text":"Node owner"})
                self.assertEqual(len(calls),2)
            finally:
                await asyncio.gather(python_peer.close(),node_peer.close())

    async def test_repeated_session_connect_close_releases_resources(self):
        with tempfile.TemporaryDirectory() as tmp:
            python_peer=await Mesh(Path(tmp)/"python").start()
            node_peer=await Node().start(Path(tmp)/"node")
            try:
                invitation=node_peer.info["invite"]
                python_peer.pair(invitation,verified_fingerprint=invitation["cert_sha256"])
                await node_peer.cmd(op="pair",invite=python_peer.export_invitation(),grants=[])
                for _ in range(100):
                    await python_peer.connect(node_peer.id,endpoint=("127.0.0.1",node_peer.port))
                    await python_peer.disconnect(node_peer.id)
                    await node_peer.cmd(op="connect",peer=python_peer.id,
                                        endpoint={"host":"127.0.0.1","port":python_peer.port})
                    await node_peer.cmd(op="disconnect",peer=python_peer.id)
                for _ in range(100):
                    if (not python_peer.active and not python_peer.inbound_sessions and
                            await node_peer.cmd(op="sessionCount")==0 and await node_peer.cmd(op="socketCount")==0):
                        break
                    await asyncio.sleep(.02)
                self.assertFalse(python_peer.active)
                self.assertFalse(python_peer.inbound_sessions)
                self.assertEqual(await node_peer.cmd(op="sessionCount"),0)
                self.assertEqual(await node_peer.cmd(op="socketCount"),0)
            finally:
                await asyncio.gather(python_peer.close(),node_peer.close())

    async def test_close_with_live_bidirectional_sessions(self):
        with tempfile.TemporaryDirectory() as tmp:
            python_peer=await Mesh(Path(tmp)/"python").start()
            node_peer=await Node().start(Path(tmp)/"node")
            try:
                invitation=node_peer.info["invite"]
                python_peer.pair(invitation,verified_fingerprint=invitation["cert_sha256"],grants=["message.receive"])
                await node_peer.cmd(op="pair",invite=python_peer.export_invitation(),grants=["message.receive"])
                await python_peer.connect(node_peer.id,endpoint=("127.0.0.1",node_peer.port))
                await node_peer.cmd(op="connect",peer=python_peer.id,endpoint={"host":"127.0.0.1","port":python_peer.port})
                await asyncio.wait_for(python_peer.close(),3)
            finally:
                await node_peer.close()

    @unittest.skipUnless(os.environ.get("GOOGLY23_HEARTBEAT_TEST"),"45-second heartbeat test not requested")
    async def test_automatic_session_heartbeat(self):
        with tempfile.TemporaryDirectory() as tmp:
            python_peer=await Mesh(Path(tmp)/"python").start()
            node_peer=await Node().start(Path(tmp)/"node")
            try:
                invitation=node_peer.info["invite"]
                python_peer.pair(invitation,verified_fingerprint=invitation["cert_sha256"],grants=["message.receive"])
                await node_peer.cmd(op="pair",invite=python_peer.export_invitation(),grants=["message.receive"])
                await python_peer.connect(node_peer.id,endpoint=("127.0.0.1",node_peer.port))
                await node_peer.cmd(op="connect",peer=python_peer.id,endpoint={"host":"127.0.0.1","port":python_peer.port})
                await asyncio.sleep(47)
                self.assertEqual(await node_peer.cmd(op="sessionCount"),1)
                self.assertEqual(len(python_peer.inbound_sessions),1)
                self.assertEqual(await python_peer.send(node_peer.id,"alive"),{"status":"accepted"})
                self.assertEqual(await node_peer.cmd(op="send",peer=python_peer.id,value="alive",endpoint={"host":"127.0.0.1","port":python_peer.port}),{"status":"accepted"})
            finally:
                await asyncio.gather(python_peer.close(),node_peer.close())

    async def test_file_cancel_progress_and_resume(self):
        with tempfile.TemporaryDirectory() as tmp:
            source=Path(tmp)/"source";source.mkdir()
            content=b"lifecycle"*18000
            (source/"data.bin").write_bytes(content)
            python_peer=await Mesh(Path(tmp)/"python").start()
            node_peer=await Node().start(Path(tmp)/"node")
            python_root=Path(tmp)/"python-inbox";node_root=Path(tmp)/"node-inbox"
            async def accept(_peer,_manifest):
                await asyncio.sleep(.2)
                return True
            python_peer.configure_inbox("shared",python_root,accept)
            try:
                await node_peer.cmd(op="configureInbox",name="shared",root=str(node_root))
                invitation=node_peer.info["invite"]
                python_peer.pair(invitation,verified_fingerprint=invitation["cert_sha256"],grants=["file.offer","file.receive:shared"])
                await node_peer.cmd(op="pair",invite=python_peer.export_invitation(),grants=["file.offer","file.receive:shared"])
                python_handle=python_peer.start_file_transfer(node_peer.id,source,"shared",endpoint=("127.0.0.1",node_peer.port))
                await python_handle.cancel()
                self.assertEqual(python_handle.progress()["stage"],"cancelled")
                self.assertFalse((node_root/python_handle.transfer_id).exists())
                completed=await python_peer.send_file(node_peer.id,source,"shared",endpoint=("127.0.0.1",node_peer.port),transfer_id=python_handle.transfer_id)
                self.assertEqual(completed["status"],"completed")
                node_id=str(uuid.uuid4())
                endpoint={"host":"127.0.0.1","port":python_peer.port}
                self.assertTrue(await node_peer.cmd(op="startFile",key="node",peer=python_peer.id,root=str(source),inbox="shared",endpoint=endpoint,transferId=node_id))
                self.assertTrue(await node_peer.cmd(op="fileCancel",key="node"))
                self.assertEqual((await node_peer.cmd(op="fileProgress",key="node"))["stage"],"cancelled")
                self.assertFalse((python_root/node_id).exists())
                self.assertEqual((await node_peer.cmd(op="sendFile",peer=python_peer.id,root=str(source),inbox="shared",endpoint=endpoint,transferId=node_id))["status"],"completed")
                self.assertTrue(await node_peer.cmd(op="startFile",key="node-complete",peer=python_peer.id,root=str(source),inbox="shared",endpoint=endpoint))
                self.assertEqual((await node_peer.cmd(op="fileWait",key="node-complete"))["status"],"completed")
                node_progress=await node_peer.cmd(op="fileProgress",key="node-complete")
                self.assertEqual((node_progress["stage"],node_progress["verifiedBytes"]),("completed",len(content)))
                second=python_peer.start_file_transfer(node_peer.id,source,"shared",endpoint=("127.0.0.1",node_peer.port))
                await second.wait()
                self.assertEqual(second.progress()["verified_bytes"],len(content))
                self.assertEqual(second.progress()["stage"],"completed")
                for root in (python_root,node_root):
                    stale=root/".googly23-staging"/str(uuid.uuid4())
                    stale.mkdir()
                    os.utime(stale,(time.time()-90000,time.time()-90000))
                    if root==python_root:
                        python_peer.configure_inbox("shared",root,accept)
                    else:
                        await node_peer.cmd(op="configureInbox",name="shared",root=str(root))
                    self.assertFalse(stale.exists())
            finally:
                await asyncio.gather(python_peer.close(),node_peer.close())

    async def test_agent_task_delegation(self):
        task_type="demo.echo"
        grants=["rpc.invoke:googly-23.agents.list","rpc.invoke:googly-23.tasks.offer",
                "rpc.invoke:googly-23.tasks.start","rpc.invoke:googly-23.tasks.status",
                "rpc.invoke:googly-23.tasks.cancel","rpc.invoke:googly-23.tasks.complete",
                "rpc.invoke:googly-23.tasks.heartbeat","rpc.invoke:googly-23.tasks.snapshot"]
        for kind in ("demo.echo","demo.slow"):
            grants.extend(["agents.delegate:"+kind,"tasks.submit:"+kind,"tasks.status:"+kind,"tasks.cancel:"+kind,"tasks.callback:"+kind])
        schema={"type":"object","properties":{"text":{"type":"string","maxLength":1024}},
                "required":["text"],"additionalProperties":False}
        with tempfile.TemporaryDirectory() as tmp:
            python_peer=await Mesh(Path(tmp)/"python").start()
            node_peer=await Node().start(Path(tmp)/"node")
            tasks=Tasks(python_peer)
            agents=Agents(python_peer,tasks)
            async def echo(payload,context):
                context.report_progress(.5)
                return payload
            async def slow(payload,context):
                await asyncio.sleep(2)
                return payload
            agents.register_agent({"agent_id":"echo-agent","name":"Echo Agent","description":"Returns approved text",
                                   "version":"1","task_types":[{"name":kind,"input_schema":schema,"output_schema":schema,
                                                                    "streaming":False} for kind in ("demo.echo","demo.slow")],
                                   "available":True,"slots":1},{"demo.echo":echo,"demo.slow":slow})
            try:
                invitation=node_peer.info["invite"]
                python_peer.pair(invitation,verified_fingerprint=invitation["cert_sha256"],grants=grants)
                await node_peer.cmd(op="pair",invite=python_peer.export_invitation(),grants=grants)
                python_peer.endpoints[node_peer.id]=("127.0.0.1",node_peer.port)
                endpoint=("127.0.0.1",node_peer.port)
                node_endpoint={"host":"127.0.0.1","port":python_peer.port}
                await node_peer.cmd(op="connect",peer=python_peer.id,endpoint=node_endpoint)
                self.assertEqual((await agents.list(node_peer.id,endpoint=endpoint))[0]["agent_id"],"echo-agent")
                handle=await agents.delegate(node_peer.id,task_type,{"text":"from Python"},endpoint=endpoint)
                for _ in range(40):
                    snapshot=tasks.owner_status(handle.ids["task_id"])
                    if snapshot["state"]=="COMPLETED": break
                    await asyncio.sleep(.01)
                self.assertEqual(snapshot["result"],{"text":"from Python"})
                self.assertEqual((await handle.wait())["result"],{"text":"from Python"})
                self.assertEqual((await python_peer.invoke(node_peer.id,"googly-23.tasks.snapshot",handle.ids,endpoint=endpoint))["result"],{"text":"from Python"})
                conflict_offer={**handle.ids,"type":task_type,"payload":{"text":"changed"},
                                "deadline_ms":10000,"lease_ms":10000,"idempotency_key":handle.ids["task_id"],
                                "agent_id":"echo-agent"}
                with self.assertRaises(MeshError) as conflict:
                    await python_peer.invoke(node_peer.id,"googly-23.tasks.offer",conflict_offer,endpoint=endpoint)
                self.assertEqual(conflict.exception.code,"CONFLICT")
                self.assertEqual((await node_peer.cmd(op="agentList",peer=python_peer.id,endpoint=node_endpoint))[0]["agent_id"],"echo-agent")
                self.assertTrue(await node_peer.cmd(op="delegate",key="task",peer=python_peer.id,payload={"text":"from Node"},endpoint=node_endpoint))
                for _ in range(40):
                    snapshot=await node_peer.cmd(op="taskSnapshot",key="task")
                    if snapshot["state"]=="COMPLETED": break
                    await asyncio.sleep(.01)
                self.assertEqual(snapshot["result"],{"text":"from Node"})
                self.assertEqual((await node_peer.cmd(op="taskWait",key="task"))["result"],{"text":"from Node"})
                node_ids=await node_peer.cmd(op="taskIds",key="task")
                self.assertEqual((await node_peer.cmd(op="invoke",peer=python_peer.id,method="googly-23.tasks.snapshot",value=node_ids,endpoint=node_endpoint))["result"],{"text":"from Node"})
                long_python=await tasks.submit(node_peer.id,"demo.slow",{"text":"renewed Node"},endpoint=endpoint,
                                               deadline_ms=3000,lease_ms=500,agent_id="echo-agent")
                await asyncio.sleep(.8)
                self.assertEqual(tasks.owner_status(long_python.ids["task_id"])["state"],"RUNNING")
                await asyncio.sleep(1.4)
                self.assertEqual(tasks.owner_status(long_python.ids["task_id"])["result"],{"text":"renewed Node"})
                self.assertTrue(await node_peer.cmd(op="delegate",key="heartbeat",type="demo.slow",peer=python_peer.id,
                                                    payload={"text":"renewed Python"},endpoint=node_endpoint,
                                                    deadlineMs=3000,leaseMs=500))
                await asyncio.sleep(.8)
                self.assertEqual((await node_peer.cmd(op="taskSnapshot",key="heartbeat"))["state"],"RUNNING")
                await asyncio.sleep(1.4)
                self.assertEqual((await node_peer.cmd(op="taskSnapshot",key="heartbeat"))["result"],{"text":"renewed Python"})
                slow_handle=await agents.delegate(node_peer.id,"demo.slow",{"text":"cancelled"},endpoint=endpoint)
                self.assertEqual((await slow_handle.cancel())["accepted"],True)
                self.assertEqual((await slow_handle.wait())["state"],"CANCELLED")
                self.assertTrue(await node_peer.cmd(op="delegate",key="slow",type="demo.slow",peer=python_peer.id,payload={"text":"cancelled"},endpoint=node_endpoint))
                self.assertEqual((await node_peer.cmd(op="taskCancel",key="slow"))["accepted"],True)
                self.assertEqual((await node_peer.cmd(op="taskWait",key="slow"))["state"],"CANCELLED")
                with self.assertRaises(MeshError) as invalid:
                    await agents.delegate(node_peer.id,task_type,{"unexpected":"value"},endpoint=endpoint)
                self.assertEqual(invalid.exception.code,"INVALID_ARGUMENT")
                python_peer.grant(node_peer.id,[grant for grant in grants if not grant.startswith("agents.delegate:")])
                denied=await node_peer.cmd(op="delegate",key="deny",peer=python_peer.id,payload={"text":"blocked"},endpoint=node_endpoint)
                self.assertEqual(denied["error"],"NOT_FOUND")
            finally:
                await asyncio.gather(python_peer.close(),node_peer.close())

    @unittest.skipUnless(os.environ.get("GOOGLY23_PRIVATE_IFACE"),"private interface not supplied")
    async def test_private_interface_transport(self):
        host=os.environ["GOOGLY23_PRIVATE_IFACE"]
        with tempfile.TemporaryDirectory() as tmp:
            python_peer=await Mesh(Path(tmp)/"python",host=host,lan=True).start()
            node_peer=await Node().start(Path(tmp)/"node",host=host)
            try:
                invitation=node_peer.info["invite"]
                python_peer.pair(invitation,verified_fingerprint=invitation["cert_sha256"],grants=["message.receive"])
                await node_peer.cmd(op="pair",invite=python_peer.export_invitation(),grants=["message.receive"])
                self.assertEqual((await python_peer.send(node_peer.id,{"iface":host},endpoint=(host,node_peer.port)))["status"],"accepted")
                self.assertEqual((await node_peer.cmd(op="receive"))["value"],{"iface":host})
                self.assertEqual(await node_peer.cmd(op="send",peer=python_peer.id,value={"iface":host},endpoint={"host":host,"port":python_peer.port}),{"status":"accepted"})
                self.assertEqual((await python_peer.inbox.get())[1],{"iface":host})
                discovered=await python_peer.discover(timeout=2)
                self.assertTrue(any(item["id"]==node_peer.id for item in discovered))
                node_discovered=await node_peer.cmd(op="discover",timeoutMs=2000)
                self.assertTrue(any(item["id"]==python_peer.id for item in node_discovered),node_discovered)
            finally:
                await asyncio.gather(python_peer.close(),node_peer.close())

    async def test_file_transfer_node(self):
        with tempfile.TemporaryDirectory() as tmp:
            source=Path(tmp)/"source";source.mkdir()
            (source/"item.txt").write_text("Node transfer")
            sender=await Node().start(Path(tmp)/"sender")
            receiver=await Node().start(Path(tmp)/"receiver")
            root=Path(tmp)/"inbox"
            try:
                self.assertTrue(await receiver.cmd(op="configureInbox",name="shared",root=str(root)))
                await sender.cmd(op="pair",invite=receiver.info["invite"],grants=[])
                await receiver.cmd(op="pair",invite=sender.info["invite"],grants=["file.offer","file.receive:shared"])
                result=await sender.cmd(op="sendFile",peer=receiver.id,root=str(source),inbox="shared",endpoint={"host":"127.0.0.1","port":receiver.port})
                self.assertEqual(result["status"],"completed")
                self.assertEqual((root/result["transfer_id"]/"item.txt").read_text(),"Node transfer")
            finally:
                await asyncio.gather(sender.close(),receiver.close())

    async def test_file_resume_python_receiver_node_owner(self):
        with tempfile.TemporaryDirectory() as tmp:
            source=Path(tmp)/"source";source.mkdir()
            content=b"other-way"*20000
            (source/"data.bin").write_bytes(content)
            python_path=Path(tmp)/"python"
            receiver=await Mesh(python_path).start()
            node_path=Path(tmp)/"node"
            node_peer=await Node().start(node_path)
            root=Path(tmp)/"inbox"
            receiver.configure_inbox("shared",root,lambda _peer,_manifest: True)
            transfer_id=str(uuid.uuid4())
            try:
                invitation=node_peer.info["invite"]
                receiver.pair(invitation,verified_fingerprint=invitation["cert_sha256"],grants=["file.offer","file.receive:shared"])
                await node_peer.cmd(op="pair",invite=receiver.export_invitation(),grants=[])
                context=ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
                context.minimum_version=context.maximum_version=ssl.TLSVersion.TLSv1_3
                context.check_hostname=False;context.verify_mode=ssl.CERT_REQUIRED
                context.load_cert_chain(str(node_path/"identity.pem"))
                context.load_verify_locations(cadata=receiver.export_invitation()["certificate_pem"])
                context.set_alpn_protocols(["googly-23/1"])
                reader,writer=await asyncio.open_connection("127.0.0.1",receiver.port,ssl=context,server_hostname="googly-23")
                hello=frame("HELLO",{"peer_id":node_peer.id,"min_version":1,"max_version":1,"extensions":{"files":1},"max_frame":MAX})
                writer.write(encode(hello));await writer.drain()
                server_hello=await read_frame(reader)
                ack=frame("HELLO_ACK",{"version":1,"extensions":{"files":1},"max_frame":MAX},reply_to=server_hello["id"])
                writer.write(encode(ack));await writer.drain()
                self.assertEqual((await read_frame(reader))["reply_to"],hello["id"])
                manifest=build_manifest(source);digest=manifest_digest(manifest)
                offer=frame("FILE_OFFER",{"transfer_id":transfer_id,"inbox":"shared","manifest":manifest,"manifest_sha256":digest})
                writer.write(encode(offer));await writer.drain()
                self.assertEqual((await read_frame(reader))["type"],"FILE_ACCEPT")
                first=content[:65536]
                chunk=frame("FILE_CHUNK",{"transfer_id":transfer_id,"path":"data.bin","index":0,"data":base64.b64encode(first).decode(),"sha256":hashlib.sha256(first).hexdigest()})
                writer.write(encode(chunk));await writer.drain()
                self.assertEqual((await read_frame(reader))["type"],"ACK")
                corrupt=frame("FILE_CHUNK",{"transfer_id":transfer_id,"path":"data.bin","index":1,"data":base64.b64encode(content[65536:131072]).decode(),"sha256":"0"*64})
                writer.write(encode(corrupt));await writer.drain()
                failure=await read_frame(reader)
                self.assertEqual(failure["body"]["code"],"INTEGRITY_FAILED")
                self.assertEqual(failure["reply_to"],corrupt["id"])
                writer.close()
                try: await writer.wait_closed()
                except ConnectionResetError: pass
                await receiver.close()
                receiver=await Mesh(python_path).start()
                receiver.configure_inbox("shared",root,lambda _peer,_manifest: True)
                result=await node_peer.cmd(op="sendFile",peer=receiver.id,root=str(source),inbox="shared",transferId=transfer_id,endpoint={"host":"127.0.0.1","port":receiver.port})
                self.assertEqual(result["status"],"completed")
                self.assertEqual((root/transfer_id/"data.bin").read_bytes(),content)
            finally:
                await asyncio.gather(receiver.close(),node_peer.close())

    async def test_file_resume_after_receiver_restart(self):
        with tempfile.TemporaryDirectory() as tmp:
            source=Path(tmp)/"source";source.mkdir()
            content=b"resume"*24000
            (source/"data.bin").write_bytes(content)
            sender=await Mesh(Path(tmp)/"sender").start()
            node_path=Path(tmp)/"node"
            node_peer=await Node().start(node_path)
            node_root=Path(tmp)/"node-inbox"
            transfer_id=str(uuid.uuid4())
            try:
                self.assertTrue(await node_peer.cmd(op="configureInbox",name="shared",root=str(node_root)))
                invitation=node_peer.info["invite"]
                sender.pair(invitation,verified_fingerprint=invitation["cert_sha256"])
                await node_peer.cmd(op="pair",invite=sender.export_invitation(),grants=["file.offer","file.receive:shared"])
                manifest=build_manifest(source)
                digest=manifest_digest(manifest)
                reader,writer=await asyncio.open_connection("127.0.0.1",node_peer.port,ssl=sender._context(False),server_hostname="googly-23")
                sender._peer(writer,node_peer.id)
                await sender._hello(reader,writer,node_peer.id)
                offer=frame("FILE_OFFER",{"transfer_id":transfer_id,"inbox":"shared","manifest":manifest,"manifest_sha256":digest})
                await sender._write(writer,offer)
                accepted=await read_frame(reader)
                self.assertEqual(accepted["type"],"FILE_ACCEPT")
                first=content[:65536]
                part=frame("FILE_CHUNK",{"transfer_id":transfer_id,"path":"data.bin","index":0,"data":base64.b64encode(first).decode(),"sha256":hashlib.sha256(first).hexdigest()})
                await sender._write(writer,part)
                self.assertEqual((await read_frame(reader))["type"],"ACK")
                corrupt=frame("FILE_CHUNK",{"transfer_id":transfer_id,"path":"data.bin","index":1,"data":base64.b64encode(content[65536:131072]).decode(),"sha256":"0"*64})
                await sender._write(writer,corrupt)
                failure=await read_frame(reader)
                self.assertEqual(failure["body"]["code"],"INTEGRITY_FAILED")
                self.assertEqual(failure["reply_to"],corrupt["id"])
                writer.close()
                try: await writer.wait_closed()
                except ConnectionResetError: pass
                other=await Mesh(Path(tmp)/"other").start()
                try:
                    other.pair(node_peer.info["invite"],verified_fingerprint=node_peer.info["invite"]["cert_sha256"])
                    await node_peer.cmd(op="pair",invite=other.export_invitation(),grants=["file.offer","file.receive:shared"])
                    with self.assertRaises(MeshError) as owner_conflict:
                        await other.send_file(node_peer.id,source,"shared",endpoint=("127.0.0.1",node_peer.port),transfer_id=transfer_id)
                    self.assertEqual(owner_conflict.exception.code,"CONFLICT")
                finally:
                    await other.close()
                await node_peer.close()
                node_peer=await Node().start(node_path)
                self.assertTrue(await node_peer.cmd(op="configureInbox",name="shared",root=str(node_root)))
                result=await sender.send_file(node_peer.id,source,"shared",endpoint=("127.0.0.1",node_peer.port),transfer_id=transfer_id)
                self.assertEqual(result["status"],"completed")
                self.assertEqual((node_root/transfer_id/"data.bin").read_bytes(),content)
            finally:
                await asyncio.gather(sender.close(),node_peer.close())

    async def test_file_transfer_cross_language(self):
        with tempfile.TemporaryDirectory() as tmp:
            source=Path(tmp)/"source";source.mkdir()
            content=b"transfer"*16000
            (source/"data.bin").write_bytes(content)
            python_peer=await Mesh(Path(tmp)/"python").start()
            node_peer=await Node().start(Path(tmp)/"node")
            python_root=Path(tmp)/"python-inbox"
            node_root=Path(tmp)/"node-inbox"
            python_peer.configure_inbox("shared",python_root,lambda _peer,_manifest: True)
            try:
                self.assertTrue(await node_peer.cmd(op="configureInbox",name="shared",root=str(node_root)))
                invitation=node_peer.info["invite"]
                python_peer.pair(invitation,verified_fingerprint=invitation["cert_sha256"],grants=["file.offer","file.receive:shared"])
                await node_peer.cmd(op="pair",invite=python_peer.export_invitation(),grants=["file.offer","file.receive:shared"])
                sent=await python_peer.send_file(node_peer.id,source,"shared",endpoint=("127.0.0.1",node_peer.port))
                self.assertEqual((node_root/sent["transfer_id"]/"data.bin").read_bytes(),content)
                received=await node_peer.cmd(op="sendFile",peer=python_peer.id,root=str(source),inbox="shared",endpoint={"host":"127.0.0.1","port":python_peer.port})
                self.assertEqual(received["status"],"completed")
                self.assertEqual((python_root/received["transfer_id"]/"data.bin").read_bytes(),content)
                python_peer.grant(node_peer.id,[])
                denied=await node_peer.cmd(op="sendFile",peer=python_peer.id,root=str(source),inbox="shared",endpoint={"host":"127.0.0.1","port":python_peer.port})
                self.assertEqual(denied["error"],"FORBIDDEN")
            finally:
                await asyncio.gather(python_peer.close(),node_peer.close())

    async def test_file_offer_does_not_block_persistent_session(self):
        with tempfile.TemporaryDirectory() as tmp:
            source=Path(tmp)/"source";source.mkdir()
            content=b"session file isolation"*20000
            (source/"data.bin").write_bytes(content)
            python_peer=await Mesh(Path(tmp)/"python").start()
            node_peer=await Node().start(Path(tmp)/"node")
            offered=asyncio.Event();release=asyncio.Event()
            async def accept(_peer,_manifest):
                offered.set()
                await release.wait()
                return True
            python_peer.configure_inbox("shared",Path(tmp)/"python-inbox",accept)
            grants=["file.offer","file.receive:shared","message.receive","rpc.invoke:test.echo"]
            try:
                await node_peer.cmd(op="configureInbox",name="shared",root=str(Path(tmp)/"node-inbox"))
                invitation=node_peer.info["invite"]
                python_peer.pair(invitation,verified_fingerprint=invitation["cert_sha256"],grants=grants)
                await node_peer.cmd(op="pair",invite=python_peer.export_invitation(),grants=grants)
                endpoint=("127.0.0.1",node_peer.port)
                node_endpoint={"host":"127.0.0.1","port":python_peer.port}
                await python_peer.connect(node_peer.id,endpoint=endpoint)
                await node_peer.cmd(op="connect",peer=python_peer.id,endpoint=node_endpoint)
                sending=asyncio.create_task(node_peer.cmd(op="sendFile",peer=python_peer.id,
                    root=str(source),inbox="shared",endpoint=node_endpoint))
                await asyncio.wait_for(offered.wait(),5)
                self.assertEqual(await python_peer.invoke(node_peer.id,"test.echo",{"during":"offer"}),{"during":"offer"})
                self.assertEqual(await python_peer.send(node_peer.id,"during offer"),{"status":"accepted"})
                await python_peer.sessions[node_peer.id].ping()
                release.set()
                result=await asyncio.wait_for(sending,10)
                self.assertEqual(result["status"],"completed")
                self.assertEqual((Path(tmp)/"python-inbox"/result["transfer_id"]/'data.bin').read_bytes(),content)
                self.assertEqual((await node_peer.cmd(op="receive"))["value"],"during offer")
                reverse=await python_peer.send_file(node_peer.id,source,"shared",endpoint=endpoint)
                self.assertEqual(reverse["status"],"completed")
                self.assertEqual((Path(tmp)/"node-inbox"/reverse["transfer_id"]/'data.bin').read_bytes(),content)
                self.assertEqual(await python_peer.invoke(node_peer.id,"test.echo",{"after":"file"}),{"after":"file"})
            finally:
                release.set()
                await asyncio.gather(python_peer.close(),node_peer.close())

    async def test_file_manifest_pages_cross_language(self):
        with tempfile.TemporaryDirectory() as tmp:
            source=Path(tmp)/"source";source.mkdir()
            for index in range(4096):
                (source/(f"directory-{index:04d}-"+"x"*104)).mkdir()
            manifest=build_manifest(source)
            self.assertGreater(len(canonical_json(manifest)),512*1024)
            python_peer=await Mesh(Path(tmp)/"python").start()
            node_peer=await Node().start(Path(tmp)/"node")
            python_root=Path(tmp)/"python-inbox";node_root=Path(tmp)/"node-inbox"
            python_peer.configure_inbox("shared",python_root,lambda _peer,_manifest: True)
            try:
                await node_peer.cmd(op="configureInbox",name="shared",root=str(node_root))
                invitation=node_peer.info["invite"]
                python_peer.pair(invitation,verified_fingerprint=invitation["cert_sha256"],grants=["file.offer","file.receive:shared"])
                await node_peer.cmd(op="pair",invite=python_peer.export_invitation(),grants=["file.offer","file.receive:shared"])
                sent=await python_peer.send_file(node_peer.id,source,"shared",endpoint=("127.0.0.1",node_peer.port))
                self.assertEqual(len(list((node_root/sent["transfer_id"]).iterdir())),4096)
                received=await node_peer.cmd(op="sendFile",peer=python_peer.id,root=str(source),inbox="shared",endpoint={"host":"127.0.0.1","port":python_peer.port})
                self.assertEqual(received["status"],"completed")
                self.assertEqual(len(list((python_root/received["transfer_id"]).iterdir())),4096)
            finally:
                await asyncio.gather(python_peer.close(),node_peer.close())

    async def test_file_manifest_page_digest_denial(self):
        with tempfile.TemporaryDirectory() as tmp:
            sender=await Mesh(Path(tmp)/"sender").start()
            receiver=await Mesh(Path(tmp)/"receiver").start()
            receiver.configure_inbox("shared",Path(tmp)/"inbox",lambda _peer,_manifest: True)
            try:
                invitation=receiver.export_invitation()
                sender.pair(invitation,verified_fingerprint=invitation["cert_sha256"])
                receiver.pair(sender.export_invitation(),verified_fingerprint=sender.export_invitation()["cert_sha256"],grants=["file.offer","file.receive:shared"])
                reader,writer=await asyncio.open_connection("127.0.0.1",receiver.port,ssl=sender._context(False),server_hostname="googly-23")
                sender._peer(writer,receiver.id)
                extensions=await sender._hello(reader,writer,receiver.id)
                self.assertEqual(extensions["file_pages"],1)
                raw=canonical_json({"entries":[],"version":1})
                offer=frame("FILE_OFFER",{"transfer_id":str(uuid.uuid4()),"inbox":"shared","manifest_size":len(raw),"page_count":1,"manifest_sha256":"0"*64})
                await sender._write(writer,offer)
                await sender._write(writer,frame("FILE_PAGE",{"transfer_id":offer["body"]["transfer_id"],"index":0,"data":base64.b64encode(raw).decode()}))
                denied=await read_frame(reader)
                self.assertEqual(denied["type"],"ERROR")
                self.assertEqual(denied["body"]["code"],"INTEGRITY_FAILED")
                writer.close();await writer.wait_closed()
            finally:
                await asyncio.gather(sender.close(),receiver.close())

    async def test_aggregate_file_quota_cross_language(self):
        with tempfile.TemporaryDirectory() as tmp:
            source=Path(tmp)/"source";source.mkdir()
            (source/"small.bin").write_bytes(b"x"*2048)
            python_peer=await Mesh(Path(tmp)/"python").start()
            node_peer=await Node().start(Path(tmp)/"node")
            python_first=Path(tmp)/"python-first";python_shared=Path(tmp)/"python-shared"
            node_first=Path(tmp)/"node-first";node_shared=Path(tmp)/"node-shared"
            try:
                python_peer.configure_inbox("first",python_first,lambda _peer,_manifest: True)
                python_peer.configure_inbox("shared",python_shared,lambda _peer,_manifest: True)
                await node_peer.cmd(op="configureInbox",name="first",root=str(node_first))
                await node_peer.cmd(op="configureInbox",name="shared",root=str(node_shared))
                committed=python_first/str(uuid.uuid4());committed.mkdir()
                with (committed/"large.bin").open("wb") as stream:
                    stream.truncate(1024**3-1024)
                staged_id=str(uuid.uuid4())
                staged=node_first/".googly23-staging"/staged_id;staged.mkdir()
                (staged/"meta.json").write_text(json.dumps({"owner":"other","transfer_id":staged_id,
                    "manifest_sha256":"0"*64,"inbox":"first","total":1024**3-1024}))
                invitation=node_peer.info["invite"]
                python_peer.pair(invitation,verified_fingerprint=invitation["cert_sha256"],grants=["file.offer","file.receive:shared"])
                await node_peer.cmd(op="pair",invite=python_peer.export_invitation(),grants=["file.offer","file.receive:shared"])
                with self.assertRaises(MeshError) as rejected:
                    await python_peer.send_file(node_peer.id,source,"shared",endpoint=("127.0.0.1",node_peer.port))
                self.assertEqual(rejected.exception.code,"RESOURCE_EXHAUSTED")
                result=await node_peer.cmd(op="sendFile",peer=python_peer.id,root=str(source),inbox="shared",endpoint={"host":"127.0.0.1","port":python_peer.port})
                self.assertEqual(result["error"],"RESOURCE_EXHAUSTED")
            finally:
                await asyncio.gather(python_peer.close(),node_peer.close())

    async def test_file_transfer_python(self):
        with tempfile.TemporaryDirectory() as tmp:
            source=Path(tmp)/"source"
            source.mkdir()
            (source/"empty.txt").write_bytes(b"")
            (source/"café").mkdir()
            content=b"abcdef"*20000
            (source/"café"/"data.bin").write_bytes(content)
            sender=await Mesh(Path(tmp)/"sender").start()
            receiver=await Mesh(Path(tmp)/"receiver").start()
            root=Path(tmp)/"inbox"
            receiver.configure_inbox("shared",root,lambda _peer,_manifest: True)
            try:
                invitation=receiver.export_invitation()
                sender.pair(invitation,verified_fingerprint=invitation["cert_sha256"])
                invitation=sender.export_invitation()
                receiver.pair(invitation,verified_fingerprint=invitation["cert_sha256"],grants=["file.offer","file.receive:shared"])
                result=await sender.send_file(receiver.id,source,"shared",endpoint=("127.0.0.1",receiver.port))
                self.assertEqual(result["status"],"completed")
                self.assertEqual((root/result["transfer_id"]/"café"/"data.bin").read_bytes(),content)
                self.assertEqual((root/result["transfer_id"]/"empty.txt").read_bytes(),b"")
            finally:
                await asyncio.gather(sender.close(),receiver.close())

    async def test_local_ai_provider_transport(self):
        grants=["rpc.invoke:googly-23.ai.models","rpc.invoke:googly-23.ai.generate",
                "rpc.invoke:googly-23.ai.generate_stream","ai.infer:local.echo"]
        with tempfile.TemporaryDirectory() as tmp:
            python_peer=await Mesh(Path(tmp)/"python").start()
            node_peer=await Node().start(Path(tmp)/"node")
            ai=LocalAI(python_peer)
            async def generate(_model,messages,_options):
                return {"text":messages[-1]["content"],"finish_reason":"stop"}
            async def stream(_model,messages,_options):
                for word in messages[-1]["content"].split(" "):
                    yield {"delta":word}
            ai.register_provider("local.echo",[{"id":"echo.v1","modalities":["text"],"streaming":True}],generate,stream)
            messages=[{"role":"user","content":"hello world"}]
            try:
                invitation=node_peer.info["invite"]
                python_peer.pair(invitation,verified_fingerprint=invitation["cert_sha256"],grants=grants)
                await node_peer.cmd(op="pair",invite=python_peer.export_invitation(),grants=grants)
                endpoint=("127.0.0.1",node_peer.port)
                models=await ai.discover_models(node_peer.id,endpoint=endpoint)
                self.assertEqual(models[0]["id"],"echo.v1")
                self.assertEqual((await ai.generate(node_peer.id,"local.echo","echo.v1",messages,endpoint=endpoint))["text"],"hello world")
                async with await ai.generate_stream(node_peer.id,"local.echo","echo.v1",messages,endpoint=endpoint) as response:
                    self.assertEqual([part["delta"] async for part in response],["hello","world"])
                node_endpoint={"host":"127.0.0.1","port":python_peer.port}
                self.assertEqual((await node_peer.cmd(op="aiModels",peer=python_peer.id,endpoint=node_endpoint))[0]["id"],"echo.v1")
                self.assertEqual((await node_peer.cmd(op="aiGenerate",peer=python_peer.id,provider="local.echo",model="echo.v1",messages=messages,endpoint=node_endpoint))["text"],"hello world")
                self.assertTrue(await node_peer.cmd(op="aiStreamOpen",key="ai",peer=python_peer.id,provider="local.echo",model="echo.v1",messages=messages,endpoint=node_endpoint))
                self.assertEqual([(await node_peer.cmd(op="streamNext",key="ai"))["value"]["delta"] for _ in range(2)],["hello","world"])
                self.assertEqual(await node_peer.cmd(op="streamNext",key="ai"),{"done":True})
                with self.assertRaises(MeshError) as wrong:
                    await ai.generate(node_peer.id,"local.echo","missing",messages,endpoint=endpoint)
                self.assertEqual(wrong.exception.code,"NOT_FOUND")
                python_peer.grant(node_peer.id,grants[:-1])
                self.assertEqual((await node_peer.cmd(op="aiGenerate",peer=python_peer.id,provider="local.echo",model="echo.v1",messages=messages,endpoint=node_endpoint))["error"],"FORBIDDEN")
            finally:
                await asyncio.gather(python_peer.close(),node_peer.close())

    async def test_local_embedding_transport(self):
        grants=["rpc.invoke:googly-23.ai.models","rpc.invoke:googly-23.ai.embed","ai.embed:local.embed"]
        with tempfile.TemporaryDirectory() as tmp:
            python_peer=await Mesh(Path(tmp)/"python").start()
            node_peer=await Node().start(Path(tmp)/"node")
            ai=LocalAI(python_peer)
            async def embed(model,texts):
                return {"model_id":model,"vectors":[[len(text),len(text.split(" "))] for text in texts]}
            ai.register_embedding_provider("local.embed",[{"id":"embed.v1","modalities":["embedding"],"streaming":False}],embed)
            try:
                invitation=node_peer.info["invite"]
                python_peer.pair(invitation,verified_fingerprint=invitation["cert_sha256"],grants=grants)
                await node_peer.cmd(op="pair",invite=python_peer.export_invitation(),grants=grants)
                endpoint=("127.0.0.1",node_peer.port)
                self.assertIn({"provider_id":"local.embed","id":"embed.v1","modalities":["embedding"],"streaming":False},await ai.discover_models(node_peer.id,endpoint=endpoint))
                self.assertEqual((await ai.embed(node_peer.id,"local.embed","embed.v1",["hello world"],endpoint=endpoint))["vectors"],[[11,2]])
                node_endpoint={"host":"127.0.0.1","port":python_peer.port}
                self.assertEqual((await node_peer.cmd(op="aiEmbed",peer=python_peer.id,provider="local.embed",model="embed.v1",texts=["hi"],endpoint=node_endpoint))["vectors"],[[2,1]])
                python_peer.grant(node_peer.id,["rpc.invoke:googly-23.ai.embed"])
                self.assertEqual((await node_peer.cmd(op="aiEmbed",peer=python_peer.id,provider="local.embed",model="embed.v1",texts=["blocked"],endpoint=node_endpoint))["error"],"FORBIDDEN")
                with self.assertRaises(MeshError) as invalid:
                    await ai.embed(node_peer.id,"local.embed","embed.v1",["x"*16385],endpoint=endpoint)
                self.assertEqual(invalid.exception.code,"INVALID_ARGUMENT")
            finally:
                await asyncio.gather(python_peer.close(),node_peer.close())

    async def test_streaming_rpc(self):
        with tempfile.TemporaryDirectory() as tmp:
            python_peer=await Mesh(Path(tmp)/"python").start()
            node_peer=await Node().start(Path(tmp)/"node")
            async def generate(_peer, value):
                for index in range(value["count"]):
                    yield {"index":index,"text":"x"*(index*500)} if value.get("vary") else {"index":index}
            async def echo(_peer,value): return value
            python_peer.register_rpc_stream("test.stream",generate)
            python_peer.register_rpc("test.echo",echo)
            try:
                invitation=node_peer.info["invite"]
                python_peer.pair(invitation,verified_fingerprint=invitation["cert_sha256"],grants=["rpc.invoke:test.stream","rpc.invoke:test.echo"])
                await node_peer.cmd(op="pair",invite=python_peer.export_invitation(),grants=["rpc.invoke:test.stream","rpc.invoke:test.echo"])
                async with await python_peer.invoke_stream(node_peer.id,"test.stream",{"count":3},endpoint=("127.0.0.1",node_peer.port)) as stream:
                    self.assertEqual([item async for item in stream],[{"index":0},{"index":1},{"index":2}])
                async with await python_peer.invoke_stream(node_peer.id,"test.stream",{"count":3,"vary":True},endpoint=("127.0.0.1",node_peer.port)) as stream:
                    self.assertEqual([len(item["text"]) async for item in stream],[0,500,1000])
                async with await python_peer.invoke_stream(node_peer.id,"test.stream",{"count":0},endpoint=("127.0.0.1",node_peer.port)) as stream:
                    self.assertEqual([item async for item in stream],[])
                stream=await python_peer.invoke_stream(node_peer.id,"test.stream",{"count":100},endpoint=("127.0.0.1",node_peer.port))
                self.assertEqual(await anext(stream),{"index":0})
                await stream.close()
                self.assertEqual(await node_peer.cmd(op="activeHandlers"),0)
                stream=await python_peer.invoke_stream(node_peer.id,"test.stream",{"count":3},endpoint=("127.0.0.1",node_peer.port))
                self.assertEqual(await anext(stream),{"index":0})
                self.assertTrue(await node_peer.cmd(op="grant",peer=python_peer.id,grants=[]))
                with self.assertRaises(MeshError) as denied_stream:
                    await anext(stream)
                self.assertEqual(denied_stream.exception.code,"FORBIDDEN")
                self.assertTrue(await node_peer.cmd(op="grant",peer=python_peer.id,grants=["rpc.invoke:test.stream","rpc.invoke:test.echo"]))
                endpoint={"host":"127.0.0.1","port":python_peer.port}
                self.assertTrue(await node_peer.cmd(op="streamOpen",key="one",peer=python_peer.id,value={"count":3},endpoint=endpoint))
                for index in range(3):
                    self.assertEqual(await node_peer.cmd(op="streamNext",key="one"),{"done":False,"value":{"index":index}})
                self.assertEqual(await node_peer.cmd(op="streamNext",key="one"),{"done":True})
                self.assertTrue(await node_peer.cmd(op="streamOpen",key="vary",peer=python_peer.id,value={"count":3,"vary":True},endpoint=endpoint))
                self.assertEqual([len((await node_peer.cmd(op="streamNext",key="vary"))["value"]["text"]) for _ in range(3)],[0,500,1000])
                self.assertEqual(await node_peer.cmd(op="streamNext",key="vary"),{"done":True})
                self.assertTrue(await node_peer.cmd(op="streamOpen",key="cancel",peer=python_peer.id,value={"count":100},endpoint=endpoint))
                self.assertEqual((await node_peer.cmd(op="streamNext",key="cancel"))["value"],{"index":0})
                self.assertTrue(await node_peer.cmd(op="streamClose",key="cancel"))
                await python_peer.connect(node_peer.id,endpoint=("127.0.0.1",node_peer.port))
                first=await python_peer.invoke_stream(node_peer.id,"test.stream",{"count":3})
                second=await python_peer.invoke_stream(node_peer.id,"test.stream",{"count":2,"vary":True})
                self.assertEqual(await anext(first),{"index":0})
                await python_peer.sessions[node_peer.id].ping()
                self.assertEqual(await python_peer.invoke(node_peer.id,"test.echo",{"during":"stream"}),{"during":"stream"})
                self.assertEqual((await anext(second))["text"],"")
                self.assertEqual([item async for item in first],[{"index":1},{"index":2}])
                self.assertEqual([item["index"] async for item in second],[1])
                self.assertFalse(python_peer.sessions[node_peer.id].closed)
                self.assertTrue(await node_peer.cmd(op="connect",peer=python_peer.id,endpoint=endpoint))
                self.assertTrue(await node_peer.cmd(op="streamOpen",key="session",peer=python_peer.id,value={"count":3},endpoint=endpoint))
                self.assertEqual((await node_peer.cmd(op="streamNext",key="session"))["value"],{"index":0})
                self.assertTrue(await node_peer.cmd(op="ping",peer=python_peer.id))
                self.assertEqual(await node_peer.cmd(op="invoke",peer=python_peer.id,method="test.echo",value={"during":"stream"},endpoint=endpoint),{"during":"stream"})
                self.assertEqual((await node_peer.cmd(op="streamNext",key="session"))["value"],{"index":1})
                self.assertTrue(await node_peer.cmd(op="streamClose",key="session"))
                self.assertTrue(await node_peer.cmd(op="streamOpen",key="session-again",peer=python_peer.id,value={"count":1},endpoint=endpoint))
                self.assertEqual((await node_peer.cmd(op="streamNext",key="session-again"))["value"],{"index":0})
                self.assertEqual(await node_peer.cmd(op="streamNext",key="session-again"),{"done":True})
                self.assertTrue(await node_peer.cmd(op="streamOpen",key="session-revoke",peer=python_peer.id,value={"count":3},endpoint=endpoint))
                self.assertEqual((await node_peer.cmd(op="streamNext",key="session-revoke"))["value"],{"index":0})
                python_peer.grant(node_peer.id,[])
                self.assertEqual((await node_peer.cmd(op="streamNext",key="session-revoke"))["error"],"FORBIDDEN")
                self.assertTrue(await node_peer.cmd(op="ping",peer=python_peer.id))
                python_peer.grant(node_peer.id,["rpc.invoke:test.stream","rpc.invoke:test.echo"])
                self.assertTrue(await node_peer.cmd(op="streamOpen",key="revoke",peer=python_peer.id,value={"count":3},endpoint=endpoint))
                self.assertEqual((await node_peer.cmd(op="streamNext",key="revoke"))["value"],{"index":0})
                python_peer.grant(node_peer.id,[])
                self.assertEqual((await node_peer.cmd(op="streamNext",key="revoke"))["error"],"FORBIDDEN")
                denied=await node_peer.cmd(op="streamOpen",key="deny",peer=python_peer.id,value={"count":1},endpoint=endpoint)
                self.assertEqual(denied["error"],"FORBIDDEN")
            finally:
                await asyncio.gather(python_peer.close(),node_peer.close())

    async def test_session_stream_python_and_node_pairings(self):
        with tempfile.TemporaryDirectory() as tmp:
            first=await Mesh(Path(tmp)/"python-first").start()
            second=await Mesh(Path(tmp)/"python-second").start()
            async def generate(_peer,value):
                for index in range(value["count"]): yield {"index":index}
            second.register_rpc_stream("test.stream",generate)
            try:
                invitation=second.export_invitation()
                first.pair(invitation,verified_fingerprint=invitation["cert_sha256"],grants=[])
                invitation=first.export_invitation()
                second.pair(invitation,verified_fingerprint=invitation["cert_sha256"],grants=["rpc.invoke:test.stream"])
                await first.connect(second.id,endpoint=("127.0.0.1",second.port))
                streams=[await first.invoke_stream(second.id,"test.stream",{"count":20}) for _ in range(4)]
                with self.assertRaises(MeshError) as full:
                    await first.invoke_stream(second.id,"test.stream",{"count":1})
                self.assertEqual(full.exception.code,"BUSY")
                self.assertEqual([await anext(stream) for stream in streams],[{"index":0}]*4)
                await first.sessions[second.id].ping()
                await asyncio.gather(*(stream.close() for stream in streams))
                async with await first.invoke_stream(second.id,"test.stream",{"count":1}) as stream:
                    self.assertEqual([item async for item in stream],[{"index":0}])
                self.assertFalse(first.sessions[second.id].closed)
                lost=await first.invoke_stream(second.id,"test.stream",{"count":20})
                self.assertEqual(await anext(lost),{"index":0})
                await first.disconnect(second.id)
                with self.assertRaises(MeshError) as disconnected:
                    await anext(lost)
                self.assertEqual(disconnected.exception.code,"UNAVAILABLE")
            finally:
                await asyncio.gather(first.close(),second.close())
            left=await Node().start(Path(tmp)/"node-left")
            right=await Node().start(Path(tmp)/"node-right")
            try:
                self.assertTrue(await left.cmd(op="pair",invite=right.info["invite"],grants=[]))
                self.assertTrue(await right.cmd(op="pair",invite=left.info["invite"],grants=["rpc.invoke:test.stream"]))
                endpoint={"host":"127.0.0.1","port":right.port}
                self.assertTrue(await left.cmd(op="connect",peer=right.id,endpoint=endpoint))
                self.assertTrue(await left.cmd(op="streamOpen",key="a",peer=right.id,value={"count":3},endpoint=endpoint))
                self.assertTrue(await left.cmd(op="streamOpen",key="b",peer=right.id,value={"count":2},endpoint=endpoint))
                self.assertTrue(await left.cmd(op="streamOpen",key="c",peer=right.id,value={"count":2},endpoint=endpoint))
                self.assertTrue(await left.cmd(op="streamOpen",key="d",peer=right.id,value={"count":2},endpoint=endpoint))
                self.assertEqual((await left.cmd(op="streamOpen",key="overflow",peer=right.id,value={"count":1},endpoint=endpoint))["error"],"BUSY")
                self.assertEqual((await left.cmd(op="streamNext",key="a"))["value"],{"index":0})
                self.assertTrue(await left.cmd(op="ping",peer=right.id))
                self.assertEqual((await left.cmd(op="streamNext",key="b"))["value"],{"index":0})
                self.assertTrue(await left.cmd(op="streamClose",key="a"))
                self.assertTrue(await left.cmd(op="streamClose",key="c"))
                self.assertTrue(await left.cmd(op="streamClose",key="d"))
                self.assertEqual((await left.cmd(op="streamNext",key="b"))["value"],{"index":1})
                self.assertEqual(await left.cmd(op="streamNext",key="b"),{"done":True})
                self.assertTrue(await left.cmd(op="streamOpen",key="lost",peer=right.id,value={"count":20},endpoint=endpoint))
                self.assertEqual((await left.cmd(op="streamNext",key="lost"))["value"],{"index":0})
                self.assertTrue(await left.cmd(op="disconnect",peer=right.id))
                self.assertEqual((await left.cmd(op="streamNext",key="lost"))["error"],"UNAVAILABLE")
            finally:
                await asyncio.gather(left.close(),right.close())

    async def test_persistent_message_sessions(self):
        with tempfile.TemporaryDirectory() as tmp:
            python_peer=await Mesh(Path(tmp)/"python").start()
            node_peer=await Node().start(Path(tmp)/"node")
            try:
                invitation=node_peer.info["invite"]
                python_peer.pair(invitation,verified_fingerprint=invitation["cert_sha256"],grants=["message.receive"])
                self.assertEqual(await node_peer.cmd(op="pair",invite=python_peer.export_invitation(),grants=["message.receive"]),python_peer.id)
                sessions=await asyncio.gather(*(python_peer.connect(node_peer.id,endpoint=("127.0.0.1",node_peer.port)) for _ in range(8)))
                session=sessions[0]
                self.assertTrue(all(item is session for item in sessions))
                for number in (1,2):
                    self.assertEqual(await python_peer.send(node_peer.id,{"number":number}),{"status":"accepted"})
                self.assertEqual(await node_peer.cmd(op="sessionCount"),1)
                await session.ping()
                self.assertEqual((await node_peer.cmd(op="receive"))["value"],{"number":1})
                self.assertEqual((await node_peer.cmd(op="receive"))["value"],{"number":2})
                await session.close()
                self.assertEqual(await node_peer.cmd(op="sessionCount"),0)
                reopened=await python_peer.reconnect(node_peer.id,endpoint=("127.0.0.1",node_peer.port))
                self.assertIsNot(reopened,session)
                self.assertEqual(await python_peer.send(node_peer.id,{"number":"reconnected"}),{"status":"accepted"})
                self.assertEqual((await node_peer.cmd(op="receive"))["value"],{"number":"reconnected"})
                await python_peer.disconnect(node_peer.id)
                endpoint={"host":"127.0.0.1","port":python_peer.port}
                self.assertTrue(await node_peer.cmd(op="connectMany",peer=python_peer.id,endpoint=endpoint))
                for number in (3,4):
                    self.assertEqual(await node_peer.cmd(op="send",peer=python_peer.id,value={"number":number},endpoint=endpoint),{"status":"accepted"})
                self.assertEqual(len(python_peer.inbound_sessions),1)
                self.assertTrue(await node_peer.cmd(op="ping",peer=python_peer.id))
                self.assertEqual((await python_peer.inbox.get())[1],{"number":3})
                self.assertEqual((await python_peer.inbox.get())[1],{"number":4})
                python_peer.grant(node_peer.id,[])
                denied=await node_peer.cmd(op="sendDetailed",peer=python_peer.id,value="denied",endpoint=endpoint)
                self.assertEqual(denied["code"],"FORBIDDEN")
                python_peer.grant(node_peer.id,["message.receive"])
                self.assertEqual(await node_peer.cmd(op="send",peer=python_peer.id,value="restored",endpoint=endpoint),{"status":"accepted"})
                self.assertTrue(await node_peer.cmd(op="disconnect",peer=python_peer.id))
                for _ in range(20):
                    if not python_peer.inbound_sessions:
                        break
                    await asyncio.sleep(.01)
                self.assertFalse(python_peer.inbound_sessions)
                self.assertTrue(await node_peer.cmd(op="reconnect",peer=python_peer.id,endpoint=endpoint))
                self.assertEqual(await node_peer.cmd(op="send",peer=python_peer.id,value="after reconnect",endpoint=endpoint),{"status":"accepted"})
                self.assertEqual((await python_peer.inbox.get())[1],"restored")
                self.assertEqual((await python_peer.inbox.get())[1],"after reconnect")
            finally:
                await asyncio.gather(python_peer.close(),node_peer.close())

    async def test_session_rpc_multiplex_cross_language(self):
        with tempfile.TemporaryDirectory() as tmp:
            python_peer=await Mesh(Path(tmp)/"python").start()
            node_peer=await Node().start(Path(tmp)/"node")
            try:
                grants=["message.receive","message.request","capability.list","rpc.invoke:test.echo","rpc.invoke:test.slow"]
                invitation=node_peer.info["invite"]
                python_peer.pair(invitation,verified_fingerprint=invitation["cert_sha256"],grants=grants)
                await node_peer.cmd(op="pair",invite=python_peer.export_invitation(),grants=grants)
                await python_peer.connect(node_peer.id,endpoint=("127.0.0.1",node_peer.port))
                slow=asyncio.create_task(python_peer.invoke(node_peer.id,"test.slow",{"hold":False}))
                fast=await asyncio.wait_for(python_peer.invoke(node_peer.id,"test.echo",{"order":"fast"}),.5)
                self.assertEqual(fast,{"order":"fast"})
                self.assertEqual(await slow,"late")
                self.assertEqual(await python_peer.request(node_peer.id,{"via":"session"}),{"via":"session"})
                self.assertTrue(any(item["name"]=="test.echo" for item in await python_peer.capabilities(node_peer.id)))
                self.assertEqual(await node_peer.cmd(op="sessionCount"),1)
                python_peer.register_rpc("test.echo",lambda _peer,value: asyncio.sleep(0,result=value))
                python_peer.handler=lambda _peer,value: asyncio.sleep(0,result=value)
                await node_peer.cmd(op="connect",peer=python_peer.id,endpoint={"host":"127.0.0.1","port":python_peer.port})
                result=await node_peer.cmd(op="invokeMany",peer=python_peer.id,endpoint={"host":"127.0.0.1","port":python_peer.port},items=[
                    {"method":"test.echo","value":{"n":1}},{"method":"test.echo","value":{"n":2}}])
                self.assertEqual(result,[{"n":1},{"n":2}])
                self.assertEqual(await node_peer.cmd(op="request",peer=python_peer.id,value={"from":"node"}),{"from":"node"})
                self.assertTrue(any(item["name"]=="test.echo" for item in await node_peer.cmd(op="capabilities",peer=python_peer.id)))
                self.assertEqual(len(python_peer.inbound_sessions),1)
                python_peer.grant(node_peer.id,["message.receive"])
                denied=await node_peer.cmd(op="invoke",peer=python_peer.id,method="test.echo",value={"denied":True})
                self.assertEqual(denied["error"],"FORBIDDEN")
                python_peer.grant(node_peer.id,grants)
                self.assertEqual(await node_peer.cmd(op="invoke",peer=python_peer.id,method="test.echo",value={"again":True}),{"again":True})
                pending=asyncio.create_task(python_peer.invoke(node_peer.id,"test.slow",{"hold":True}))
                await asyncio.sleep(.05)
                await python_peer.disconnect(node_peer.id)
                with self.assertRaises(MeshError) as stopped:
                    await pending
                self.assertEqual(stopped.exception.code,"UNAVAILABLE")
            finally:
                await asyncio.gather(python_peer.close(),node_peer.close())

    async def test_session_events_cross_language(self):
        with tempfile.TemporaryDirectory() as tmp:
            python_peer=await Mesh(Path(tmp)/"python").start()
            node_peer=await Node().start(Path(tmp)/"node")
            try:
                grants=["event.subscribe:orders.created","event.receive:orders.created","rpc.invoke:test.echo"]
                invitation=node_peer.info["invite"]
                python_peer.pair(invitation,verified_fingerprint=invitation["cert_sha256"],grants=grants)
                await node_peer.cmd(op="pair",invite=python_peer.export_invitation(),grants=grants)
                endpoint=("127.0.0.1",node_peer.port)
                node_endpoint={"host":"127.0.0.1","port":python_peer.port}
                await python_peer.connect(node_peer.id,endpoint=endpoint)
                async with await python_peer.subscribe(node_peer.id,"orders.created") as subscription:
                    self.assertEqual(await node_peer.cmd(op="sessionCount"),1)
                    self.assertTrue((await node_peer.cmd(op="publish",topic="orders.created",value={"n":1}))[python_peer.id]["success"])
                    self.assertEqual((await asyncio.wait_for(anext(subscription),3))["data"],{"n":1})
                    self.assertEqual(await python_peer.invoke(node_peer.id,"test.echo",{"still":"live"}),{"still":"live"})
                self.assertEqual(await node_peer.cmd(op="subscriptionCount"),0)
                await node_peer.cmd(op="connect",peer=python_peer.id,endpoint=node_endpoint)
                self.assertTrue(await node_peer.cmd(op="subscribe",peer=python_peer.id,topic="orders.created",endpoint=node_endpoint))
                self.assertEqual(len(python_peer.inbound_sessions),1)
                self.assertTrue((await python_peer.publish("orders.created",{"n":2}))[node_peer.id]["success"])
                self.assertEqual((await node_peer.cmd(op="eventNext",peer=python_peer.id,topic="orders.created"))["data"],{"n":2})
                self.assertTrue(await node_peer.cmd(op="unsubscribe",peer=python_peer.id,topic="orders.created"))
                self.assertFalse(python_peer.subscriptions)
                python_peer.grant(node_peer.id,["event.receive:orders.created","rpc.invoke:test.echo"])
                denied=await node_peer.cmd(op="subscribe",peer=python_peer.id,topic="orders.created",endpoint=node_endpoint)
                self.assertEqual(denied["error"],"FORBIDDEN")
                self.assertEqual(len(python_peer.inbound_sessions),1)
            finally:
                await asyncio.gather(python_peer.close(),node_peer.close())

    async def test_message_iterators(self):
        with tempfile.TemporaryDirectory() as tmp:
            python_peer=await Mesh(Path(tmp)/"python").start()
            node_peer=await Node().start(Path(tmp)/"node")
            try:
                invitation=node_peer.info["invite"]
                python_peer.pair(invitation,verified_fingerprint=invitation["cert_sha256"],grants=["message.receive"])
                self.assertEqual(await node_peer.cmd(op="pair",invite=python_peer.export_invitation(),grants=["message.receive"]),python_peer.id)
                self.assertEqual((await python_peer.send(node_peer.id,{"from":"python"},endpoint=("127.0.0.1",node_peer.port)))["status"],"accepted")
                self.assertEqual(await node_peer.cmd(op="nextMessage"),{"peer":python_peer.id,"value":{"from":"python"}})
                self.assertEqual(await node_peer.cmd(op="send",peer=python_peer.id,value={"from":"node"},
                    endpoint={"host":"127.0.0.1","port":python_peer.port}),{"status":"accepted"})
                iterator=python_peer.messages()
                self.assertEqual(await asyncio.wait_for(anext(iterator),3),(node_peer.id,{"from":"node"}))
                await iterator.aclose()
                waiting=python_peer.messages()
                pending=asyncio.create_task(anext(waiting))
                await asyncio.sleep(0)
                await python_peer.close()
                with self.assertRaises(StopAsyncIteration):
                    await asyncio.wait_for(pending,3)
                await waiting.aclose()
            finally:
                await asyncio.gather(python_peer.close(),node_peer.close())

    async def test_matrix(self):
        with tempfile.TemporaryDirectory() as tmp:
            a=await Mesh(Path(tmp)/"a").start()
            b=await Mesh(Path(tmp)/"b").start()
            n=await Node().start(Path(tmp)/"n")
            m=await Node().start(Path(tmp)/"m")
            async def echo(peer,v): return v
            a.handler=b.handler=echo
            a.register_rpc("test.echo",echo)
            b.register_rpc("test.echo",echo)
            async def slow(_peer,_value):
                await asyncio.sleep(2.5 if isinstance(_value,dict) and _value.get("hold") else 1)
                return "late"
            a.register_rpc("test.slow",slow)
            b.register_rpc("test.slow",slow)
            a.advertise({"name":"sensor.temperature","version":"1.0","streaming":False,
                         "available":True,"metadata":{"unit":"celsius"}})
            b.advertise({"name":"sensor.temperature","version":"1.0","streaming":False,
                         "available":False,"metadata":{"unit":"celsius"}})
            peers=[a,b,n,m]
            try:
                for node in (n,m):
                    self.assertTrue(await node.cmd(op="advertise",capability={
                        "name":"sensor.temperature","version":"1.0","streaming":False,
                        "available":True,"metadata":{"unit":"celsius"}}))
                for x in peers:
                    for y in peers:
                        if x is y: continue
                        inv=y.export_invitation() if isinstance(y,Mesh) else y.info["invite"]
                        if isinstance(x,Mesh):
                            x.pair(inv,verified_fingerprint=inv["cert_sha256"],grants=GRANTS)
                        else:
                            self.assertEqual(await x.cmd(op="pair",invite=inv,grants=GRANTS),y.id)
                for x in peers:
                    for y in peers:
                        if x is y: continue
                        endpoint={"host":"127.0.0.1","port":y.port}
                        value={"hello":"ನಮಸ್ಕಾರ"}
                        if isinstance(x,Mesh):
                            ack=await x.send(y.id,value,endpoint=("127.0.0.1",y.port))
                            reply=await x.request(y.id,value,endpoint=("127.0.0.1",y.port))
                        else:
                            ack=await x.cmd(op="send",peer=y.id,value=value,endpoint=endpoint)
                            reply=await x.cmd(op="request",peer=y.id,value=value,endpoint=endpoint)
                        self.assertEqual(ack,{"status":"accepted"}, (x.id,y.id,ack))
                        self.assertEqual(reply,value,(x.id,y.id,reply))
                        if isinstance(x,Mesh):
                            caps=await x.capabilities(y.id,endpoint=("127.0.0.1",y.port))
                            rpc=await x.invoke(y.id,"test.echo",value,endpoint=("127.0.0.1",y.port))
                        else:
                            caps=await x.cmd(op="capabilities",peer=y.id,endpoint=endpoint)
                            rpc=await x.cmd(op="invoke",peer=y.id,method="test.echo",value=value,endpoint=endpoint)
                        self.assertTrue(any(c["name"]=="test.echo" for c in caps))
                        self.assertTrue(any(c["name"]=="sensor.temperature" for c in caps))
                        self.assertEqual(len([c for c in caps if c["name"]=="sensor.temperature"]),1)
                        self.assertEqual(rpc,value)
                with self.assertRaises(Exception):
                    a.advertise({"name":"bad.*","version":"1","streaming":False,"available":True})
                rejected=await n.cmd(op="advertise",capability={"name":"bad.*","version":"1","streaming":False,"available":True})
                self.assertEqual(rejected["error"],"INVALID_ARGUMENT")
                with self.assertRaises(Exception):
                    a.advertise({"name":"too.large","version":"1","streaming":False,"available":True,
                                 "metadata":{"blob":"x"*17000}})
                rejected=await n.cmd(op="advertise",capability={"name":"too.large","version":"1","streaming":False,"available":True,
                                                             "metadata":{"blob":"x"*17000}})
                self.assertEqual(rejected["error"],"INVALID_ARGUMENT")
                self.assertEqual([c["name"] for c in await a.capabilities(n.id,endpoint=("127.0.0.1",n.port),filter="sensor.")],
                                 ["sensor.temperature"])
                self.assertEqual([c["name"] for c in await n.cmd(op="capabilities",peer=a.id,
                    endpoint={"host":"127.0.0.1","port":a.port},filter="sensor.")],["sensor.temperature"])
                binary=bytes(range(256))*4
                self.assertEqual(await a.request(n.id,binary,endpoint=("127.0.0.1",n.port)),binary)
                import base64
                encoded=base64.b64encode(binary).decode()
                self.assertEqual(await n.cmd(op="binary",peer=a.id,value=encoded,endpoint={"host":"127.0.0.1","port":a.port}),encoded)
                fanout=await a.broadcast({"group":"hello"},[b.id,n.id],endpoints={
                    b.id:("127.0.0.1",b.port),n.id:("127.0.0.1",n.port)})
                self.assertEqual({peer:outcome["result"] for peer,outcome in fanout.items()},
                                 {b.id:{"status":"accepted"},n.id:{"status":"accepted"}})
                node_fanout=await n.cmd(op="broadcast",value={"group":"from node"},peers=[a.id,m.id],endpoints={
                    a.id:{"host":"127.0.0.1","port":a.port},m.id:{"host":"127.0.0.1","port":m.port}})
                self.assertEqual({peer:outcome["result"] for peer,outcome in node_fanout.items()},
                                 {a.id:{"status":"accepted"},m.id:{"status":"accepted"}})
                partial=await a.broadcast("partial",[b.id,n.id],endpoints={
                    b.id:("127.0.0.1",b.port),n.id:("127.0.0.1",b.port)})
                self.assertTrue(partial[b.id]["success"])
                self.assertFalse(partial[n.id]["success"])
                unauthorized=await a.broadcast("trusted only",["0"*64])
                self.assertEqual(unauthorized["0"*64],{"success":False,"error":"UNAUTHENTICATED"})
                with self.assertRaises(Exception):
                    await a.broadcast("duplicate",[b.id,b.id])
                rejected=await n.cmd(op="broadcast",value="duplicate",peers=[a.id,a.id])
                self.assertEqual(rejected["error"],"INVALID_ARGUMENT")
                # An exact-topic subscription remains open across multiple event frames.
                self.assertTrue(await n.cmd(op="subscribe",peer=a.id,topic="orders.created",
                                            endpoint={"host":"127.0.0.1","port":a.port}))
                published=await a.publish("orders.created",{"order":1})
                self.assertTrue(published[n.id]["success"])
                received=await n.cmd(op="eventNext",peer=a.id,topic="orders.created")
                self.assertEqual(received["data"],{"order":1})
                self.assertEqual(received["peer"],a.id)
                self.assertTrue(await n.cmd(op="unsubscribe",peer=a.id,topic="orders.created"))
                self.assertFalse(a.subscriptions)
                async with await a.subscribe(n.id,"orders.created",endpoint=("127.0.0.1",n.port)) as subscription:
                    published=await n.cmd(op="publish",topic="orders.created",value={"order":2})
                    self.assertTrue(published[a.id]["success"])
                    event=await asyncio.wait_for(anext(subscription),3)
                    self.assertEqual(event["data"],{"order":2})
                    self.assertEqual(event["peer"],n.id)
                self.assertEqual(await n.cmd(op="subscriptionCount"),0)
                async with await b.subscribe(a.id,"orders.created",endpoint=("127.0.0.1",a.port)) as subscription:
                    self.assertTrue((await a.publish("orders.created",{"order":3}))[b.id]["success"])
                    self.assertEqual((await asyncio.wait_for(anext(subscription),3))["data"],{"order":3})
                self.assertTrue(await m.cmd(op="subscribe",peer=n.id,topic="orders.created",
                                            endpoint={"host":"127.0.0.1","port":n.port}))
                self.assertTrue((await n.cmd(op="publish",topic="orders.created",value={"order":4}))[m.id]["success"])
                self.assertEqual((await m.cmd(op="eventNext",peer=n.id,topic="orders.created"))["data"],{"order":4})
                self.assertTrue(await m.cmd(op="unsubscribe",peer=n.id,topic="orders.created"))
                for receiver in (b,n):
                    with self.assertRaises(MeshError) as deadline:
                        await a._exchange(receiver.id,("127.0.0.1",receiver.port),
                            frame("RPC_REQUEST",{"method":"test.slow","params":None,"timeout_ms":50,"streaming":False}),2)
                    self.assertEqual(deadline.exception.code,"TIMEOUT")
                    self.assertFalse(deadline.exception.retryable)
                    self.assertIsNotNone(deadline.exception.request_id)
                    pending=[asyncio.create_task(a._exchange(receiver.id,("127.0.0.1",receiver.port),
                        frame("RPC_REQUEST",{"method":"test.slow","params":{"hold":True},"timeout_ms":1200,"streaming":False}),3))
                        for _ in range(8)]
                    try:
                        for _ in range(50):
                            count=receiver.active_handlers if isinstance(receiver,Mesh) else await receiver.cmd(op="activeHandlers")
                            if count==8:
                                break
                            await asyncio.sleep(.02)
                        self.assertEqual(count,8)
                        with self.assertRaises(MeshError) as busy:
                            await a._exchange(receiver.id,("127.0.0.1",receiver.port),
                                frame("RPC_REQUEST",{"method":"test.slow","params":None,"timeout_ms":1200,"streaming":False}),3)
                        self.assertEqual(busy.exception.code,"BUSY")
                        self.assertTrue(busy.exception.retryable)
                        self.assertIsNotNone(busy.exception.request_id)
                    finally:
                        await asyncio.gather(*pending,return_exceptions=True)
                b.handler=slow
                for receiver in (b,n):
                    with self.assertRaises(MeshError) as deadline:
                        await a._exchange(receiver.id,("127.0.0.1",receiver.port),
                            frame("REQUEST",{"kind":"json","data":{"slow":True},"timeout_ms":50}),2)
                    self.assertEqual(deadline.exception.code,"TIMEOUT")
                    self.assertFalse(deadline.exception.retryable)
                    self.assertIsNotNone(deadline.exception.request_id)
                with self.assertRaises(Exception):
                    await a.subscribe(n.id,"orders.*",endpoint=("127.0.0.1",n.port))
                self.assertEqual(await n.cmd(op="subscribe",peer=a.id,topic="orders.*",
                                             endpoint={"host":"127.0.0.1","port":a.port}),
                                 {"error":"INVALID_ARGUMENT"})
                with self.assertRaises(Exception):
                    await a.send(n.id,"wrong endpoint",endpoint=("127.0.0.1",b.port),timeout=3)
                with self.assertRaises(ValueError):
                    a.pair(n.info["invite"],verified_fingerprint="0"*64)
                self.assertTrue(await n.cmd(op="subscribe",peer=a.id,topic="orders.created",
                                            endpoint={"host":"127.0.0.1","port":a.port}))
                a.grant(n.id,[])
                self.assertEqual((await a.publish("orders.created",{"order":"denied"}))[n.id],
                                 {"success":False,"error":"FORBIDDEN"})
                self.assertIsNone(await n.cmd(op="eventNext",peer=a.id,topic="orders.created"))
                denied_sub=await n.cmd(op="subscribe",peer=a.id,topic="orders.created",
                                       endpoint={"host":"127.0.0.1","port":a.port})
                self.assertEqual(denied_sub["error"],"FORBIDDEN")
                denied=await n.cmd(op="send",peer=a.id,value="denied",endpoint={"host":"127.0.0.1","port":a.port})
                self.assertEqual(denied["error"],"FORBIDDEN")
                detailed=await n.cmd(op="sendDetailed",peer=a.id,value="denied",endpoint={"host":"127.0.0.1","port":a.port})
                self.assertEqual(detailed["code"],"FORBIDDEN")
                self.assertFalse(detailed["retryable"])
                self.assertIsInstance(detailed["requestId"],str)
                await a.block(b.id)
                self.assertTrue(a.identity.trust[b.id]["blocked"])
                with self.assertRaises(Exception):
                    await b.send(a.id,"blocked",endpoint=("127.0.0.1",a.port),timeout=3)
                a.pair(b.export_invitation(),verified_fingerprint=b.export_invitation()["cert_sha256"],grants=GRANTS)
                self.assertFalse(a.identity.trust[b.id]["blocked"])
                self.assertEqual(await b.send(a.id,"repaired",endpoint=("127.0.0.1",a.port)),{"status":"accepted"})
                self.assertTrue(await n.cmd(op="block",peer=m.id))
                blocked=await m.cmd(op="send",peer=n.id,value="blocked",endpoint={"host":"127.0.0.1","port":n.port})
                self.assertIn("error",blocked)
                self.assertEqual(await n.cmd(op="pair",invite=m.info["invite"],grants=GRANTS),m.id)
                self.assertEqual(await m.cmd(op="send",peer=n.id,value="repaired",endpoint={"host":"127.0.0.1","port":n.port}),{"status":"accepted"})
                await a.revoke(n.id)
                denied=await n.cmd(op="send",peer=a.id,value="denied",endpoint={"host":"127.0.0.1","port":a.port})
                self.assertIn("error",denied)
            finally:
                await asyncio.gather(a.close(),b.close(),n.close(),m.close())
