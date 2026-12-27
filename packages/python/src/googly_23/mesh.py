"""Authenticated local TCP peer with bounded operation and message sessions."""
import asyncio
import base64
import ssl
import uuid
import re
import json
import copy
import secrets
from collections import OrderedDict
from cryptography import x509
from cryptography.hazmat.primitives import serialization
from .identity import Identity, digest
from .discovery import Discovery
from .admission import SourceRateLimiter
from .wire import encode, read_frame, read_frame_sized, MAX

class MeshError(Exception):
    def __init__(self, code, retryable=False, request_id=None):
        super().__init__(code)
        self.code = code
        self.retryable = retryable
        self.request_id = request_id

ERROR_CODES = frozenset("INVALID_ARGUMENT INVALID_FRAME UNSUPPORTED_VERSION UNSUPPORTED_OPERATION UNAUTHENTICATED FORBIDDEN NOT_FOUND TIMEOUT CANCELLED BUSY RESOURCE_EXHAUSTED CONFLICT INTEGRITY_FAILED UNAVAILABLE INTERNAL".split())

def remote_error(reply):
    body = reply["body"]
    if (set(body) != {"code","message","retryable"} or not isinstance(body["code"],str) or body["code"] not in ERROR_CODES
            or not isinstance(body["message"],str) or len(body["message"]) > 512
            or type(body["retryable"]) is not bool):
        raise MeshError("INVALID_FRAME")
    return MeshError(body["code"],body["retryable"],reply.get("reply_to"))

TOPIC = re.compile(r"[a-z0-9_-]+(?:\.[a-z0-9_-]+)*\Z")
EVENT_ID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}\Z")
CAPABILITY_NAME = re.compile(r"[a-z0-9_-]+(?:\.[a-z0-9_-]+)*\Z")

def validate_capability(item):
    if not isinstance(item, dict) or not {"name","version","streaming","available"} <= item.keys() or set(item) - {"name","version","description","input_schema","output_schema","streaming","metadata","available"}:
        raise MeshError("INVALID_ARGUMENT")
    name = item["name"]
    if not isinstance(name,str) or not 1 <= len(name) <= 128 or not CAPABILITY_NAME.fullmatch(name):
        raise MeshError("INVALID_ARGUMENT")
    if not isinstance(item["version"],str) or not 1 <= len(item["version"]) <= 64 or not item["version"].isascii():
        raise MeshError("INVALID_ARGUMENT")
    if type(item["streaming"]) is not bool or type(item["available"]) is not bool:
        raise MeshError("INVALID_ARGUMENT")
    if "description" in item and (not isinstance(item["description"],str) or len(item["description"]) > 512):
        raise MeshError("INVALID_ARGUMENT")
    for key in ("input_schema","output_schema","metadata"):
        if key in item and not isinstance(item[key],dict):
            raise MeshError("INVALID_ARGUMENT")
    try:
        if "metadata" in item and len(json.dumps(item["metadata"],ensure_ascii=False,allow_nan=False).encode()) > 16384:
            raise MeshError("INVALID_ARGUMENT")
        encode(frame("CAP_RESULT",{"items":[item]}))
    except (ValueError, TypeError, UnicodeError) as exc:
        raise MeshError("INVALID_ARGUMENT") from exc
    return item

class EventSubscription:
    def __init__(self, mesh, peer, topic, reader, writer):
        self.mesh, self.peer, self.topic = mesh, peer, topic
        self.reader, self.writer = reader, writer
        self._reading = False
        self._closed = False
    def __aiter__(self):
        return self
    async def __anext__(self):
        if self.writer.is_closing():
            raise StopAsyncIteration
        self._reading = True
        try:
            while True:
                event = await read_frame(self.reader)
                if event["type"] != "EVENT" or set(event["body"]) != {"topic","event_id","data"} or event["body"]["topic"] != self.topic or not isinstance(event["body"]["event_id"], str) or not EVENT_ID.fullmatch(event["body"]["event_id"]):
                    raise MeshError("INVALID_FRAME")
                if not self.mesh._allowed(self.peer, "event.receive:" + self.topic):
                    raise MeshError("FORBIDDEN")
                return {"peer": self.peer, **event["body"]}
        except (EOFError, asyncio.IncompleteReadError):
            await self.close()
            raise StopAsyncIteration from None
        except BaseException:
            await self.close()
            raise
        finally:
            self._reading = False
    async def close(self):
        if self._closed:
            return
        self._closed = True
        try:
            if not self.writer.is_closing() and not self._reading:
                async with asyncio.timeout(2):
                    request = frame("UNSUBSCRIBE",{"topic":self.topic})
                    await self.mesh._write(self.writer,request)
                    while True:
                        reply = await read_frame(self.reader)
                        if reply.get("reply_to") == request["id"]:
                            break
                        if reply["type"] != "EVENT":
                            break
        except Exception:
            pass
        finally:
            self.writer.close()
        try:
            await self.writer.wait_closed()
        except Exception:
            pass
        self.mesh.active.discard(self.writer)
    async def __aenter__(self):
        return self
    async def __aexit__(self, *_):
        await self.close()

class SessionEventSubscription:
    """Bounded event queue owned by an authenticated persistent session."""
    def __init__(self, session, topic):
        self.session,self.topic=session,topic
        self.queue=asyncio.Queue(maxsize=32)
        self.closed=False
    def __aiter__(self): return self
    async def __anext__(self):
        if self.closed and self.queue.empty(): raise StopAsyncIteration
        item=await self.queue.get()
        if item is None: raise StopAsyncIteration
        return item
    def _feed(self, event):
        if self.closed: return
        body=event["body"]
        if set(body)!={"topic","event_id","data"} or body["topic"]!=self.topic or not isinstance(body["event_id"],str) or not EVENT_ID.fullmatch(body["event_id"]):
            raise MeshError("INVALID_FRAME")
        if not self.session.mesh._allowed(self.session.peer,"event.receive:"+self.topic):
            raise MeshError("FORBIDDEN")
        try: self.queue.put_nowait({"peer":self.session.peer,**body})
        except asyncio.QueueFull as exc: raise MeshError("RESOURCE_EXHAUSTED") from exc
    def _stop(self):
        if self.closed: return
        self.closed=True
        if self.queue.full(): self.queue.get_nowait()
        self.queue.put_nowait(None)
    async def close(self):
        if self.closed: return
        try:
            if not self.session.closed:
                reply=await self.session._roundtrip(frame("UNSUBSCRIBE",{"topic":self.topic}),"ACK",2)
                if reply["body"]!={"status":"accepted"}: raise MeshError("INVALID_FRAME")
        finally:
            if self.session.subscriptions.get(self.topic) is self:
                del self.session.subscriptions[self.topic]
            self._stop()
    async def __aenter__(self): return self
    async def __aexit__(self,*_): await self.close()

def frame(kind, body, **extra):
    return dict(v=1, id=str(uuid.uuid4()), type=kind, body=body, **extra)

def payload(value):
    if isinstance(value, bytes):
        return {"kind":"binary","data":base64.b64encode(value).decode()}
    return {"kind":"json","data":value}

def unpack(body):
    if body.get("kind") == "binary":
        s = body["data"]
        b = base64.b64decode(s, validate=True)
        if len(b) > 65536 or base64.b64encode(b).decode() != s:
            raise ValueError("base64")
        return b
    if body.get("kind") != "json" or "data" not in body:
        raise ValueError("payload")
    return body["data"]

class MessageSession:
    """One authenticated connection with correlated concurrent replies."""
    def __init__(self, mesh, peer, reader, writer):
        self.mesh, self.peer, self.reader, self.writer = mesh, peer, reader, writer
        self.lock = asyncio.Lock()
        self.pending = {}
        self.streams = {}
        self.subscriptions={}
        self.closed = False
        self.closed_event = asyncio.Event()
        self.reader_task = asyncio.create_task(self._read_replies())
        self.heartbeat = asyncio.create_task(self._heartbeat())

    async def _roundtrip(self, request, expected, timeout):
        if self.closed or self.writer.is_closing() or self.peer not in self.mesh.identity.trust or self.mesh.identity.trust[self.peer]["blocked"]:
            raise MeshError("UNAVAILABLE")
        if len(self.pending)>=32: raise MeshError("BUSY",True)
        future=asyncio.get_running_loop().create_future()
        self.pending[request["id"]]=future
        try:
            async with asyncio.timeout(timeout):
                async with self.lock:
                    await self.mesh._write(self.writer, request)
                reply=await future
            if reply["type"]=="ERROR": raise remote_error(reply)
            if reply["type"]!=expected: raise MeshError("INVALID_FRAME")
            return reply
        except MeshError as exc:
            if exc.code not in ("FORBIDDEN","BUSY"): await self._abort()
            raise
        except TimeoutError as exc:
            await self._abort();raise MeshError("TIMEOUT") from exc
        except (OSError,asyncio.IncompleteReadError) as exc:
            await self._abort();raise MeshError("UNAVAILABLE") from exc
        finally:
            self.pending.pop(request["id"],None)
            if not future.done(): future.cancel()

    async def _read_replies(self):
        try:
            while not self.closed:
                reply,size=await read_frame_sized(self.reader)
                if reply["type"]=="EVENT" and "reply_to" not in reply:
                    topic=reply["body"].get("topic")
                    subscription=self.subscriptions.get(topic)
                    if not subscription: raise MeshError("INVALID_FRAME")
                    subscription._feed(reply)
                    continue
                if reply["type"] in {"STREAM_DATA","STREAM_END"}:
                    stream=self.streams.get(reply.get("stream"))
                    if not stream: raise MeshError("INVALID_FRAME")
                    stream._feed(reply,size)
                    continue
                target=reply.get("reply_to")
                future=self.pending.get(target)
                if not future or future.done(): raise MeshError("INVALID_FRAME")
                future.set_result(reply)
        except (Exception,asyncio.CancelledError):
            await self._abort()

    async def ping(self, timeout=10):
        nonce = str(uuid.uuid4())
        reply = await self._roundtrip(frame("PING",{"nonce":nonce}),"PONG",timeout)
        if reply["body"] != {"nonce":nonce}:
            await self._abort()
            raise MeshError("INVALID_FRAME")

    async def send(self, value, *, ack=True, timeout=10):
        if type(ack) is not bool or not ack:
            raise MeshError("INVALID_ARGUMENT")
        reply = await self._roundtrip(frame("MESSAGE",dict(**payload(value),ack=True)),"ACK",timeout)
        if reply["body"].get("status") not in ("accepted","duplicate"):
            await self._abort()
            raise MeshError("INVALID_FRAME")
        return reply["body"]

    async def invoke(self, method, params, *, timeout=10):
        ms=min(120000,max(1,int(timeout*1000)))
        reply=await self._roundtrip(frame("RPC_REQUEST",dict(method=method,params=params,timeout_ms=ms,streaming=False)),"RPC_RESULT",timeout)
        if set(reply["body"])!={"value"}:
            await self._abort();raise MeshError("INVALID_FRAME")
        return reply["body"]["value"]

    async def invoke_stream(self, method, params, *, timeout=10):
        if len(self.streams)>=4: raise MeshError("BUSY",True)
        ms=min(120000,max(1,int(timeout*1000)))
        request=frame("RPC_REQUEST",dict(method=method,params=params,timeout_ms=ms,streaming=True))
        reply=await self._roundtrip(request,"STREAM_OPEN",timeout)
        if reply["body"]!={"kind":"json"} or not reply.get("stream") or "seq" in reply or reply["stream"] in self.streams:
            await self._abort();raise MeshError("INVALID_FRAME")
        stream=SessionRpcStream(self,request["id"],reply["stream"],timeout)
        self.streams[reply["stream"]]=stream
        try:
            async with self.lock:
                await self.mesh._write(self.writer,frame("STREAM_CREDIT",{"bytes":262144},stream=reply["stream"]))
            return stream
        except BaseException:
            self.streams.pop(reply["stream"],None)
            await self._abort()
            raise

    async def request(self,value,*,timeout=10):
        ms=min(120000,max(1,int(timeout*1000)))
        reply=await self._roundtrip(frame("REQUEST",dict(**payload(value),timeout_ms=ms)),"RESPONSE",timeout)
        return unpack(reply["body"])

    async def capabilities(self,filter=None,*,timeout=10):
        return await self._roundtrip(frame("CAP_LIST",{} if filter is None else {"filter":filter}),"CAP_RESULT",timeout)

    async def subscribe(self,topic,*,timeout=10):
        if topic in self.subscriptions or len(self.subscriptions)>=32: raise MeshError("BUSY",True)
        subscription=SessionEventSubscription(self,topic)
        self.subscriptions[topic]=subscription
        try:
            reply=await self._roundtrip(frame("SUBSCRIBE",{"topic":topic}),"ACK",timeout)
            if reply["body"]!={"status":"accepted"}: raise MeshError("INVALID_FRAME")
            return subscription
        except BaseException:
            self.subscriptions.pop(topic,None)
            subscription._stop()
            raise

    async def _heartbeat(self):
        try:
            while not self.closed:
                await asyncio.sleep(15)
                if not self.closed:
                    await self.ping()
        except (Exception, asyncio.CancelledError):
            await self._abort()

    async def _abort(self):
        if self.closed:
            return
        self.closed = True
        self.closed_event.set()
        if self.mesh.sessions.get(self.peer) is self:
            del self.mesh.sessions[self.peer]
        self.writer.close()
        self.mesh.active.discard(self.writer)
        for future in self.pending.values():
            if not future.done(): future.set_exception(MeshError("UNAVAILABLE"))
        for stream in self.streams.values(): stream._fail(MeshError("UNAVAILABLE"))
        self.streams.clear()
        for subscription in self.subscriptions.values(): subscription._stop()
        self.subscriptions.clear()
        if asyncio.current_task() is not self.reader_task:
            self.reader_task.cancel()
        if asyncio.current_task() is not self.heartbeat:
            self.heartbeat.cancel()

    async def close(self):
        if self.closed:
            return
        try:
            async with asyncio.timeout(2):
                async with self.lock:
                    await self.mesh._write(self.writer,frame("CLOSE",{"reason":"local close"}))
        except (Exception, asyncio.CancelledError):
            pass
        await self._abort()
        try:
            await self.writer.wait_closed()
        except Exception:
            pass

class SessionRpcStream:
    """One credit-controlled stream sharing an authenticated message session."""
    def __init__(self, session, request_id, stream_id, timeout):
        self.session,self.request_id,self.stream_id,self.timeout=session,request_id,stream_id,timeout
        self.queue=asyncio.Queue(maxsize=1)
        self.seq=0
        self.last_size=0
        self.closed=False
        self.reading=False
    def __aiter__(self): return self
    def _feed(self, incoming, size):
        if self.closed or incoming.get("seq")!=self.seq or "reply_to" in incoming or self.queue.full():
            raise MeshError("INVALID_FRAME")
        if incoming["type"]=="STREAM_DATA":
            if set(incoming["body"])!={"data"} or size>65536: raise MeshError("INVALID_FRAME")
            self.seq+=1
        elif incoming["type"]=="STREAM_END":
            body=incoming["body"]
            if body!={"status":"ok"} and not (set(body)=={"status","error"} and body["status"]=="error"):
                raise MeshError("INVALID_FRAME")
            if body["status"]=="error": remote_error({"body":body["error"]})
        else: raise MeshError("INVALID_FRAME")
        self.queue.put_nowait((incoming,size))
    def _fail(self, error):
        self.closed=True
        if self.queue.full(): self.queue.get_nowait()
        self.queue.put_nowait(error)
    async def __anext__(self):
        if self.session.closed: raise MeshError("UNAVAILABLE")
        if self.closed and self.queue.empty(): raise StopAsyncIteration
        if self.reading: raise MeshError("CONFLICT")
        self.reading=True
        try:
            if self.last_size:
                async with self.session.lock:
                    await self.session.mesh._write(self.session.writer,frame("STREAM_CREDIT",{"bytes":self.last_size},stream=self.stream_id))
                self.last_size=0
            async with asyncio.timeout(self.timeout): incoming=await self.queue.get()
            if isinstance(incoming,Exception): raise incoming
            item,size=incoming
            if item["type"]=="STREAM_END":
                await self.close(cancel=False)
                if item["body"]["status"]=="ok": raise StopAsyncIteration
                raise remote_error({"body":item["body"]["error"],"reply_to":self.request_id})
            self.last_size=size
            return item["body"]["data"]
        except StopAsyncIteration: raise
        except BaseException as exc:
            await self.close()
            if self.session.closed or isinstance(exc,OSError): raise MeshError("UNAVAILABLE") from exc
            raise
        finally: self.reading=False
    async def close(self, *, cancel=True):
        if self.closed: return
        self.closed=True
        if cancel and not self.session.closed:
            try:
                reply=await self.session._roundtrip(frame("CANCEL",{"target":self.request_id}),"ACK",2)
                if reply["body"]!={"status":"accepted"}: await self.session._abort()
            except Exception: pass
        self.session.streams.pop(self.stream_id,None)
        if self.queue.empty(): self.queue.put_nowait(MeshError("CANCELLED"))
    async def __aenter__(self): return self
    async def __aexit__(self, *_): await self.close()

class RpcStream:
    """A pull-driven, credit-controlled RPC response stream."""
    def __init__(self, mesh, peer, request_id, stream_id, reader, writer, timeout):
        self.mesh, self.peer, self.request_id, self.stream_id = mesh, peer, request_id, stream_id
        self.reader, self.writer, self.timeout = reader, writer, timeout
        self.seq = 0
        self.last_size = 0
        self.closed = False
        self.reading = False
    def __aiter__(self):
        return self
    async def __anext__(self):
        if self.closed:
            raise StopAsyncIteration
        if self.reading:
            raise MeshError("CONFLICT")
        self.reading = True
        try:
            if self.last_size:
                await self.mesh._write(self.writer,frame("STREAM_CREDIT",{"bytes":self.last_size},stream=self.stream_id))
                self.last_size = 0
            async with asyncio.timeout(self.timeout):
                incoming, size = await read_frame_sized(self.reader)
            if incoming.get("stream") != self.stream_id or incoming.get("seq") != self.seq or "reply_to" in incoming:
                raise MeshError("INVALID_FRAME")
            if incoming["type"] == "STREAM_END":
                body = incoming["body"]
                if body == {"status":"ok"}:
                    await self.close(cancel=False)
                    raise StopAsyncIteration
                if set(body) == {"status","error"} and body["status"] == "error":
                    error = remote_error({"body":body["error"],"reply_to":self.request_id})
                    await self.close(cancel=False)
                    raise error
                raise MeshError("INVALID_FRAME")
            if incoming["type"] != "STREAM_DATA" or set(incoming["body"]) != {"data"} or size > 262144:
                raise MeshError("INVALID_FRAME")
            self.seq += 1
            self.last_size = size
            return incoming["body"]["data"]
        except StopAsyncIteration:
            raise
        except TimeoutError as exc:
            await self.close(cancel=False)
            raise MeshError("TIMEOUT") from exc
        except BaseException:
            await self.close(cancel=False)
            raise
        finally:
            self.reading = False
    async def close(self, *, cancel=True):
        if self.closed:
            return
        self.closed = True
        if cancel and not self.reading and not self.writer.is_closing():
            try:
                async with asyncio.timeout(2):
                    await self.mesh._write(self.writer,frame("CANCEL",{"target":self.request_id}))
                    await read_frame(self.reader)
            except Exception:
                pass
        self.writer.close()
        self.mesh.active.discard(self.writer)
        try:
            await self.writer.wait_closed()
        except Exception:
            pass
    async def __aenter__(self):
        return self
    async def __aexit__(self, *_):
        await self.close()

class Mesh:
    def __init__(self, directory, *, host="127.0.0.1", port=0, lan=False):
        if not lan and host not in ("127.0.0.1", "::1"):
            raise ValueError("LAN binding requires explicit opt-in")
        if lan:
            import ipaddress
            address = ipaddress.ip_address(host)
            if address.version != 4:
                raise ValueError("DNS-SD currently requires IPv4")
            allowed = ("10.0.0.0/8","172.16.0.0/12","192.168.0.0/16","169.254.0.0/16","::1/128","fc00::/7","fe80::/10")
            if not any(address in ipaddress.ip_network(net) for net in allowed):
                raise ValueError("bind must be a private interface address")
        self.identity = Identity(directory)
        self.host, self.port = host, port
        self.lan = lan
        self.server = None
        self.inbox = asyncio.Queue(maxsize=128)
        self._closed = asyncio.Event()
        self._closed.set()
        self.handler = None
        self.capabilities_registry = {}
        self.rpc_handlers = {}
        self.rpc_stream_handlers = {}
        self.active_handlers = 0
        self.active = set()
        self.pending_tls = set()
        self.pending_tls_tasks = set()
        self.source_limiter = SourceRateLimiter()
        self.seen = OrderedDict()
        self.endpoints = {}
        self.discovery = None
        self.subscriptions = {}
        self.sessions = {}
        self.maintained = {}
        self.connecting = {}
        self.inbound_sessions = {}
        self.file_inboxes = {}
        self.file_active = set()
        self.file_lock = asyncio.Lock()
    @property
    def id(self):
        return self.identity.id
    async def discover(self, timeout=1.0, trusted_only=False):
        if not self.discovery:
            return []
        peers = await self.discovery.discover(timeout, self.identity.trust.keys() if trusted_only else None)
        for peer in peers:
            peer["trusted"] = peer["id"] in self.identity.trust and not self.identity.trust[peer["id"]]["blocked"]
            self.endpoints[peer["id"]] = (peer["host"],peer["port"])
        return peers
    def export_invitation(self):
        return self.identity.invite()
    def pair(self, invite, *, verified_fingerprint, grants=()):
        peer = self.identity.pair(invite, verified_fingerprint, grants)
        if self.server:
            self.server_context.load_verify_locations(cadata=invite["certificate_pem"])
        return peer
    def grant(self, peer, grants):
        self.identity.trust[peer]["grants"] = list(grants)
        self.identity.save()
    async def revoke(self, peer):
        self.identity.revoke(peer)
        await self._trust_changed()
    async def block(self, peer):
        """Deny a paired peer and keep a local record of the block."""
        if peer not in self.identity.trust:
            raise MeshError("NOT_FOUND")
        self.identity.trust[peer]["blocked"] = True
        self.identity.save()
        await self._trust_changed()
    async def untrust(self, peer):
        """Remove a peer's certificate and grants from local trust."""
        await self.revoke(peer)
    async def _trust_changed(self):
        for writer in list(self.active):
            writer.close()
        if self.server:
            self.server.close()
            await self._close_pending_tls()
            await self.server.wait_closed()
            self.server = None
            await self.start()
    async def _close_pending_tls(self):
        for writer in list(self.pending_tls):
            writer.close()
        for task in list(self.pending_tls_tasks):
            task.cancel()
        await asyncio.gather(*list(self.pending_tls_tasks), return_exceptions=True)
    def _incoming_tcp(self, reader, writer):
        # This callback runs during connection_made, before plaintext can be read.
        writer.transport.pause_reading()
        address = writer.get_extra_info("peername")
        source = address[0] if address else "unknown"
        if (not self.source_limiter.allow(source) or len(self.pending_tls) >= 8
                or len(self.active) + len(self.pending_tls) >= 32):
            writer.close()
            return
        self.pending_tls.add(writer)
        task = asyncio.create_task(self._accept_tls(reader, writer))
        self.pending_tls_tasks.add(task)
        task.add_done_callback(self.pending_tls_tasks.discard)
    async def _accept_tls(self, reader, writer):
        try:
            await writer.start_tls(self.server_context, ssl_handshake_timeout=5)
        except (OSError, ssl.SSLError, asyncio.TimeoutError):
            writer.close()
        finally:
            self.pending_tls.discard(writer)
        if not writer.is_closing():
            await self._accept(reader, writer)
    def _context(self, server):
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER if server else ssl.PROTOCOL_TLS_CLIENT)
        ctx.minimum_version = ctx.maximum_version = ssl.TLSVersion.TLSv1_3
        if not server:
            ctx.check_hostname = False  # identity is verified by exact certificate pin below
        ctx.verify_mode = ssl.CERT_REQUIRED
        ctx.load_cert_chain(str(self.identity.path))
        for entry in self.identity.trust.values():
            if not entry["blocked"]:
                ctx.load_verify_locations(cadata=entry["certificate_pem"])
        ctx.set_alpn_protocols(["googly-23/1"])
        ctx.options |= ssl.OP_NO_TICKET
        if server:
            ctx.num_tickets = 0
        return ctx
    async def start(self):
        if not self.server:
            self.server_context = self._context(True)
            self.server = await asyncio.start_server(self._incoming_tcp, self.host, self.port,
                limit=MAX+4,
                backlog=8, start_serving=True)
            self.port = self.server.sockets[0].getsockname()[1]
            self._closed.clear()
            if self.lan:
                try:
                    self.discovery = Discovery(self.id,self.host,self.port)
                    await self.discovery.start()
                except Exception:
                    await self.close()
                    raise
        return self
    async def close(self):
        self._closed.set()
        await asyncio.gather(*(handle.close() for handle in list(self.maintained.values())),return_exceptions=True)
        self.source_limiter.sources.clear()
        pending=list(self.connecting.values())
        for task in pending: task.cancel()
        await asyncio.gather(*pending,return_exceptions=True)
        await asyncio.gather(*(session.close() for session in list(self.sessions.values())), return_exceptions=True)
        if self.discovery:
            await self.discovery.close()
            self.discovery = None
        if self.server:
            self.server.close()
        await self._close_pending_tls()
        for w in list(self.active):
            w.close()
        await asyncio.gather(*(w.wait_closed() for w in list(self.active)), return_exceptions=True)
        if self.server:
            await self.server.wait_closed()
            self.server = None
        self.subscriptions.clear()
    async def __aenter__(self):
        return await self.start()
    async def __aexit__(self, *args):
        await self.close()
    async def messages(self):
        """Yield authenticated messages from the bounded inbox until close."""
        while True:
            if not self.inbox.empty():
                yield self.inbox.get_nowait()
                continue
            if self._closed.is_set():
                return
            incoming = asyncio.create_task(self.inbox.get())
            stopped = asyncio.create_task(self._closed.wait())
            try:
                done, _ = await asyncio.wait((incoming, stopped), return_when=asyncio.FIRST_COMPLETED)
                if incoming in done:
                    yield incoming.result()
            finally:
                for task in (incoming, stopped):
                    if not task.done():
                        task.cancel()
                await asyncio.gather(incoming, stopped, return_exceptions=True)
    def _peer(self, writer, expected=None):
        tls = writer.get_extra_info("ssl_object")
        if not tls or tls.selected_alpn_protocol() != "googly-23/1":
            raise MeshError("UNAUTHENTICATED")
        der = tls.getpeercert(binary_form=True)
        cert = x509.load_der_x509_certificate(der)
        spki = cert.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
        peer = digest(spki)
        entry = self.identity.trust.get(peer)
        if not entry or entry["blocked"] or digest(der) != entry["cert_sha256"] or expected and peer != expected:
            raise MeshError("UNAUTHENTICATED")
        return peer
    async def _write(self, w, f):
        w.write(encode(f))
        await w.drain()
    async def _hello(self, r, w, peer):
        supported = {"files":1,"file_pages":1}
        h = frame("HELLO", dict(peer_id=self.id,min_version=1,max_version=1,extensions=supported,max_frame=MAX))
        await self._write(w,h)
        other = await read_frame(r)
        b = other["body"]
        if other["type"] != "HELLO" or b.get("peer_id") != peer or b.get("min_version") != 1 or b.get("max_version") != 1 or not isinstance(b.get("extensions"),dict) or len(b["extensions"]) > 32 or any(not isinstance(k,str) or not 1 <= len(k) <= 128 or type(v) is not int or not 1 <= v <= 255 for k,v in b["extensions"].items()) or type(b.get("max_frame")) is not int or not 65536 <= b["max_frame"] <= MAX:
            raise MeshError("UNSUPPORTED_VERSION")
        common = {k:v for k,v in supported.items() if b["extensions"].get(k) == v}
        await self._write(w,frame("HELLO_ACK",dict(version=1,extensions=common,max_frame=b["max_frame"]),reply_to=other["id"]))
        ack = await read_frame(r)
        if ack["type"] != "HELLO_ACK" or ack.get("reply_to") != h["id"] or ack["body"] != dict(version=1,extensions=common,max_frame=MAX):
            raise MeshError("INVALID_FRAME")
        return common
    def _allowed(self, peer, action):
        entry = self.identity.trust.get(peer)
        return bool(entry and not entry["blocked"] and action in entry["grants"])
    async def connect(self, peer, *, endpoint=None, timeout=10):
        """Open one long-lived message session; no application data before TLS and HELLO."""
        existing = self.sessions.get(peer)
        if existing and not existing.closed:
            return existing
        if self._closed.is_set() or not self.server:
            raise MeshError("UNAVAILABLE")
        pending=self.connecting.get(peer)
        if pending is None:
            pending=asyncio.create_task(self._connect_new(peer,endpoint=endpoint,timeout=timeout))
            self.connecting[peer]=pending
            def forget(_):
                if self.connecting.get(peer) is pending:
                    del self.connecting[peer]
            pending.add_done_callback(forget)
        return await asyncio.shield(pending)
    def maintain(self, peer, *, topics=(), on_event=None, endpoint=None):
        """Keep a trusted session connected and resubscribe exact topics after loss."""
        if self._closed.is_set() or peer not in self.identity.trust or self.identity.trust[peer]["blocked"]:
            raise MeshError("UNAUTHENTICATED")
        if peer in self.maintained:
            raise MeshError("CONFLICT")
        if len(topics)>32 or any(not isinstance(topic,str) or len(topic)>128 or not TOPIC.fullmatch(topic) or
                not self._allowed(peer,"event.receive:"+topic) for topic in topics) or len(set(topics))!=len(topics):
            raise MeshError("FORBIDDEN")
        if topics and not callable(on_event):
            raise MeshError("INVALID_ARGUMENT")
        from .maintenance import MaintainedSession
        handle=MaintainedSession(self,peer,topics,on_event,endpoint)
        self.maintained[peer]=handle
        return handle
    async def disconnect(self, peer):
        pending=self.connecting.get(peer)
        if pending:
            pending.cancel()
            await asyncio.gather(pending,return_exceptions=True)
        session=self.sessions.get(peer)
        if session:
            await session.close()
    async def reconnect(self, peer, *, endpoint=None, timeout=10):
        if type(timeout) not in (int,float) or not 0<timeout<=120:
            raise MeshError("INVALID_ARGUMENT")
        await self.disconnect(peer)
        loop=asyncio.get_running_loop()
        deadline=loop.time()+timeout
        for attempt in range(5):
            remaining=deadline-loop.time()
            if remaining<=0: raise MeshError("TIMEOUT",True)
            try:
                return await self.connect(peer,endpoint=endpoint,timeout=remaining)
            except OSError as exc:
                if isinstance(exc,ssl.SSLError): raise
                if attempt==4: raise MeshError("UNAVAILABLE",True) from exc
                delay=min(10,.25*2**attempt)*(.75+secrets.randbelow(501)/1000)
                if loop.time()+delay>=deadline: raise MeshError("TIMEOUT",True) from exc
                await asyncio.sleep(delay)
        raise MeshError("UNAVAILABLE",True)
    async def _connect_new(self, peer, *, endpoint=None, timeout=10):
        if peer not in self.identity.trust or self.identity.trust[peer]["blocked"]:
            raise MeshError("UNAUTHENTICATED")
        async with asyncio.timeout(timeout):
            host, port = endpoint or self.endpoints[peer]
            reader, writer = await asyncio.open_connection(host,port,ssl=self._context(False),server_hostname="googly-23",ssl_handshake_timeout=5)
            self.active.add(writer)
            try:
                self._peer(writer,peer)
                await self._hello(reader,writer,peer)
                ping = frame("PING",{"nonce":str(uuid.uuid4())})
                await self._write(writer,ping)
                reply = await read_frame(reader)
                if reply.get("reply_to") != ping["id"] or reply["type"] != "PONG" or reply["body"] != ping["body"]:
                    raise MeshError("INVALID_FRAME")
                session = MessageSession(self,peer,reader,writer)
                self.sessions[peer] = session
                return session
            except BaseException:
                self.active.discard(writer)
                writer.close()
                raise
    async def _receive_message(self, peer, f, writer):
        if not self._allowed(peer,"message.receive"):
            await self._write(writer,frame("ERROR",{"code":"FORBIDDEN","message":"Operation denied","retryable":False},reply_to=f["id"]))
            return True
        body = f["body"]
        if set(body) != {"kind","data","ack"} or type(body["ack"]) is not bool or "reply_to" in f or "stream" in f or "seq" in f:
            raise MeshError("INVALID_FRAME")
        value = unpack(body)
        key = (peer,f["id"])
        now = asyncio.get_running_loop().time()
        while self.seen and now - next(iter(self.seen.values())) > 300:
            self.seen.popitem(last=False)
        duplicate = key in self.seen
        if not duplicate:
            if self.inbox.full():
                await self._write(writer,frame("ERROR",{"code":"BUSY","message":"Inbox full","retryable":True},reply_to=f["id"]))
                return True
            self.inbox.put_nowait((peer,value))
            self.seen[key] = now
            while sum(k[0] == peer for k in self.seen) > 4096:
                oldest = next(k for k in self.seen if k[0] == peer)
                del self.seen[oldest]
            while len(self.seen) > 32768:
                self.seen.popitem(last=False)
        if body["ack"]:
            await self._write(writer,frame("ACK",{"status":"duplicate" if duplicate else "accepted"},reply_to=f["id"]))
        return True

    async def _serve_session(self, peer, reader, writer, first):
        if peer in self.inbound_sessions:
            await self._write(writer,frame("ERROR",{"code":"BUSY","message":"Session exists","retryable":True},reply_to=first["id"]))
            return
        self.inbound_sessions[peer] = writer
        current = first
        running=set()
        streams={}
        stream_requests={}
        write_lock=asyncio.Lock()
        async def respond(kind,body,request):
            async with write_lock:
                await self._write(writer,frame(kind,body,reply_to=request["id"]))
        async def run_rpc(request,handler,ms):
            try:
                async with asyncio.timeout(ms/1000):
                    result=await handler(peer,request["body"]["params"])
                await respond("RPC_RESULT",{"value":result},request)
            except TimeoutError:
                await respond("ERROR",{"code":"TIMEOUT","message":"Handler deadline","retryable":False},request)
            except MeshError as exc:
                await respond("ERROR",{"code":exc.code,"message":"Operation failed","retryable":exc.retryable},request)
            except Exception:
                await respond("ERROR",{"code":"INTERNAL","message":"Operation failed","retryable":False},request)
        async def run_request(request,value,ms):
            try:
                async with asyncio.timeout(ms/1000):
                    result=await self.handler(peer,value)
                await respond("RESPONSE",payload(result),request)
            except TimeoutError:
                await respond("ERROR",{"code":"TIMEOUT","message":"Handler deadline","retryable":False},request)
            except Exception:
                await respond("ERROR",{"code":"INTERNAL","message":"Operation failed","retryable":False},request)
        async def run_stream(request,handler,ms,stream_id,controls):
            seq=0
            iterator=None
            try:
                async with asyncio.timeout(ms/1000):
                    iterator=handler(peer,request["body"]["params"])
                    if not hasattr(iterator,"__aiter__"): raise MeshError("INTERNAL")
                    credit=0
                    while True:
                        control=await controls.get()
                        credit+=control["body"]["bytes"]
                        if credit>262144: raise MeshError("INVALID_FRAME")
                        if not self._allowed(peer,"rpc.invoke:"+request["body"]["method"]): raise MeshError("FORBIDDEN")
                        try: value=await anext(iterator)
                        except StopAsyncIteration:
                            async with write_lock:
                                await self._write(writer,frame("STREAM_END",{"status":"ok"},stream=stream_id,seq=seq))
                            return
                        data=frame("STREAM_DATA",{"data":value},stream=stream_id,seq=seq)
                        size=len(encode(data))-4
                        if size>credit or size>65536: raise MeshError("RESOURCE_EXHAUSTED")
                        async with write_lock: await self._write(writer,data)
                        credit-=size;seq+=1
            except asyncio.CancelledError: raise
            except Exception as exc:
                code=exc.code if isinstance(exc,MeshError) else "TIMEOUT" if isinstance(exc,TimeoutError) else "INTERNAL"
                async with write_lock:
                    await self._write(writer,frame("STREAM_END",{"status":"error","error":{"code":code,"message":"Stream failed","retryable":False}},stream=stream_id,seq=seq))
            finally:
                streams.pop(stream_id,None)
                stream_requests.pop(request["id"],None)
                if iterator is not None and hasattr(iterator,"aclose"):
                    await iterator.aclose()
        def schedule(coroutine):
            self.active_handlers+=1
            task=asyncio.create_task(coroutine)
            running.add(task)
            def finished(completed):
                running.discard(completed)
                self.active_handlers-=1
                if not completed.cancelled(): completed.exception()
            task.add_done_callback(finished)
            return task
        try:
            while True:
                if peer not in self.identity.trust or self.identity.trust[peer]["blocked"]:
                    return
                kind, body = current["type"], current["body"]
                if kind == "PING":
                    nonce = body.get("nonce")
                    if set(body) != {"nonce"} or not isinstance(nonce,str) or not 1 <= len(nonce) <= 128:
                        raise MeshError("INVALID_FRAME")
                    await self._write(writer,frame("PONG",{"nonce":nonce},reply_to=current["id"]))
                elif kind == "MESSAGE":
                    if not await self._receive_message(peer,current,writer):
                        return
                elif kind == "RPC_REQUEST":
                    if set(body)!={"method","params","timeout_ms","streaming"} or type(body["streaming"]) is not bool or type(body["timeout_ms"]) is not int or not 1<=body["timeout_ms"]<=120000 or "reply_to" in current or "stream" in current or "seq" in current:
                        raise MeshError("INVALID_FRAME")
                    if not isinstance(body["method"],str) or not self._allowed(peer,"rpc.invoke:"+body["method"]):
                        await respond("ERROR",{"code":"FORBIDDEN","message":"Operation denied","retryable":False},current)
                    elif body["method"] not in (self.rpc_stream_handlers if body["streaming"] else self.rpc_handlers):
                        await respond("ERROR",{"code":"NOT_FOUND","message":"Capability unavailable","retryable":False},current)
                    elif self.active_handlers>=8:
                        await respond("ERROR",{"code":"BUSY","message":"Handler limit","retryable":True},current)
                    elif body["streaming"] and len(streams)>=4:
                        await respond("ERROR",{"code":"BUSY","message":"Stream limit","retryable":True},current)
                    elif body["streaming"]:
                        stream_id=str(uuid.uuid4())
                        controls=asyncio.Queue(maxsize=1)
                        async with write_lock:
                            await self._write(writer,frame("STREAM_OPEN",{"kind":"json"},reply_to=current["id"],stream=stream_id))
                        task=schedule(run_stream(current,self.rpc_stream_handlers[body["method"]],body["timeout_ms"],stream_id,controls))
                        streams[stream_id]=(current["id"],controls,task)
                        stream_requests[current["id"]]=stream_id
                    else:
                        schedule(run_rpc(current,self.rpc_handlers[body["method"]],body["timeout_ms"]))
                elif kind == "STREAM_CREDIT":
                    state=streams.get(current.get("stream"))
                    if not state or "reply_to" in current or "seq" in current or set(body)!={"bytes"} or type(body["bytes"]) is not int or not 1<=body["bytes"]<=262144 or state[1].full():
                        raise MeshError("INVALID_FRAME")
                    state[1].put_nowait(current)
                elif kind == "CANCEL":
                    target=body.get("target")
                    stream_id=stream_requests.get(target)
                    if set(body)!={"target"} or not stream_id or "reply_to" in current or "stream" in current or "seq" in current:
                        raise MeshError("INVALID_FRAME")
                    await respond("ACK",{"status":"accepted"},current)
                    streams[stream_id][2].cancel()
                elif kind == "CAP_LIST":
                    if set(body)-{"filter"} or "filter" in body and (not isinstance(body["filter"],str) or len(body["filter"])>128) or "reply_to" in current or "stream" in current or "seq" in current:
                        raise MeshError("INVALID_FRAME")
                    if not self._allowed(peer,"capability.list"):
                        await respond("ERROR",{"code":"FORBIDDEN","message":"Operation denied","retryable":False},current)
                    else:
                        prefix=body.get("filter","")
                        await respond("CAP_RESULT",{"items":[v for v in self.capabilities_registry.values() if v["name"].startswith(prefix)]},current)
                elif kind == "REQUEST":
                    if set(body)!={"kind","data","timeout_ms"} or type(body["timeout_ms"]) is not int or not 1<=body["timeout_ms"]<=120000 or "reply_to" in current or "stream" in current or "seq" in current:
                        raise MeshError("INVALID_FRAME")
                    try: value=unpack(body)
                    except (ValueError,TypeError): raise MeshError("INVALID_FRAME")
                    if not self._allowed(peer,"message.request"):
                        await respond("ERROR",{"code":"FORBIDDEN","message":"Operation denied","retryable":False},current)
                    elif not self.handler:
                        await respond("ERROR",{"code":"NOT_FOUND","message":"No request handler","retryable":False},current)
                    elif self.active_handlers>=8:
                        await respond("ERROR",{"code":"BUSY","message":"Handler limit","retryable":True},current)
                    else:
                        schedule(run_request(current,value,body["timeout_ms"]))
                elif kind == "SUBSCRIBE":
                    topic=body.get("topic")
                    if set(body)!={"topic"} or not isinstance(topic,str) or len(topic)>128 or not TOPIC.fullmatch(topic) or "reply_to" in current or "stream" in current or "seq" in current:
                        raise MeshError("INVALID_FRAME")
                    if not self._allowed(peer,"event.subscribe:"+topic):
                        await respond("ERROR",{"code":"FORBIDDEN","message":"Operation denied","retryable":False},current)
                    elif peer in self.subscriptions.get(topic,{}).values():
                        await respond("ERROR",{"code":"CONFLICT","message":"Already subscribed","retryable":False},current)
                    elif sum(map(len,self.subscriptions.values()))>=32:
                        await respond("ERROR",{"code":"BUSY","message":"Subscriber limit","retryable":True},current)
                    else:
                        self.subscriptions.setdefault(topic,{})[writer]=peer
                        await respond("ACK",{"status":"accepted"},current)
                elif kind == "UNSUBSCRIBE":
                    topic=body.get("topic")
                    if set(body)!={"topic"} or not isinstance(topic,str) or writer not in self.subscriptions.get(topic,{}) or "reply_to" in current or "stream" in current or "seq" in current:
                        raise MeshError("INVALID_FRAME")
                    del self.subscriptions[topic][writer]
                    if not self.subscriptions[topic]: del self.subscriptions[topic]
                    await respond("ACK",{"status":"accepted"},current)
                elif kind == "CLOSE":
                    if set(body) != {"reason"} or not isinstance(body["reason"],str) or len(body["reason"]) > 128:
                        raise MeshError("INVALID_FRAME")
                    return
                else:
                    await self._write(writer,frame("ERROR",{"code":"UNSUPPORTED_OPERATION","message":"Session operation unsupported","retryable":False},reply_to=current["id"]))
                    return
                async with asyncio.timeout(45):
                    current = await read_frame(reader)
        finally:
            for task in running: task.cancel()
            if running: await asyncio.gather(*running,return_exceptions=True)
            for topic,subscribers in list(self.subscriptions.items()):
                subscribers.pop(writer,None)
                if not subscribers: del self.subscriptions[topic]
            if self.inbound_sessions.get(peer) is writer:
                del self.inbound_sessions[peer]
    async def _serve_rpc_stream(self, peer, reader, writer, request, handler, deadline_ms):
        stream_id = str(uuid.uuid4())
        await self._write(writer,frame("STREAM_OPEN",{"kind":"json"},reply_to=request["id"],stream=stream_id))
        seq = 0
        credit_balance = 0
        try:
            async with asyncio.timeout(deadline_ms/1000):
                iterator = handler(peer, request["body"]["params"])
                if not hasattr(iterator,"__aiter__"):
                    raise MeshError("INTERNAL")
                try:
                    while True:
                        control = await read_frame(reader)
                        if control["type"] == "CANCEL" and control["body"] == {"target":request["id"]}:
                            await self._write(writer,frame("ACK",{"status":"accepted"},reply_to=control["id"]))
                            return
                        if control["type"] != "STREAM_CREDIT" or control.get("stream") != stream_id or "reply_to" in control or "seq" in control or set(control["body"]) != {"bytes"} or type(control["body"]["bytes"]) is not int or not 1 <= control["body"]["bytes"] <= 262144:
                            raise MeshError("INVALID_FRAME")
                        credit_balance += control["body"]["bytes"]
                        if credit_balance > 262144:
                            raise MeshError("INVALID_FRAME")
                        if not self._allowed(peer,"rpc.invoke:"+request["body"]["method"]):
                            raise MeshError("FORBIDDEN")
                        try:
                            value = await anext(iterator)
                        except StopAsyncIteration:
                            await self._write(writer,frame("STREAM_END",{"status":"ok"},stream=stream_id,seq=seq))
                            return
                        data = frame("STREAM_DATA",{"data":value},stream=stream_id,seq=seq)
                        size = len(encode(data))-4
                        if size > credit_balance or size > 65536:
                            raise MeshError("RESOURCE_EXHAUSTED")
                        await self._write(writer,data)
                        credit_balance -= size
                        seq += 1
                finally:
                    if hasattr(iterator,"aclose"):
                        await iterator.aclose()
        except Exception as exc:
            code = exc.code if isinstance(exc,MeshError) else "TIMEOUT" if isinstance(exc,TimeoutError) else "INVALID_ARGUMENT" if isinstance(exc,(ValueError,TypeError)) else "INTERNAL"
            await self._write(writer,frame("STREAM_END",{"status":"error","error":{"code":code,"message":"Stream failed","retryable":False}},stream=stream_id,seq=seq))
    async def _accept(self, r, w):
        if len(self.active) >= 32:
            w.close()
            return
        self.active.add(w)
        try:
            async with asyncio.timeout(15) as admission:
                peer = self._peer(w)
                async with asyncio.timeout(5):
                    extensions = await self._hello(r,w,peer)
                f = await read_frame(r)
                kind = f["type"]
                if kind == "FILE_OFFER":
                    if extensions.get("files") != 1:
                        raise MeshError("UNSUPPORTED_OPERATION")
                    from .file_transfer import serve_file
                    admission.reschedule(None)
                    try:
                        await serve_file(self,peer,r,w,f,extensions)
                    except MeshError as exc:
                        await self._write(w,frame("ERROR",{"code":exc.code,"message":"Transfer failed","retryable":exc.retryable},reply_to=exc.request_id or f["id"]))
                    return
                if kind == "PING":
                    admission.reschedule(None)
                    await self._serve_session(peer,r,w,f)
                    return
                action = {"MESSAGE":"message.receive","REQUEST":"message.request","CAP_LIST":"capability.list"}.get(kind)
                if kind == "SUBSCRIBE":
                    topic = f["body"].get("topic")
                    if set(f["body"]) != {"topic"} or not isinstance(topic, str) or not TOPIC.fullmatch(topic) or len(topic) > 128 or "reply_to" in f:
                        raise ValueError("topic")
                    if not self._allowed(peer, "event.subscribe:" + topic):
                        await self._write(w,frame("ERROR",dict(code="FORBIDDEN",message="Operation denied",retryable=False),reply_to=f["id"]))
                        return
                    if peer in self.subscriptions.get(topic,{}).values():
                        await self._write(w,frame("ERROR",dict(code="CONFLICT",message="Already subscribed",retryable=False),reply_to=f["id"]))
                        return
                    if sum(map(len,self.subscriptions.values())) >= 32:
                        await self._write(w,frame("ERROR",dict(code="BUSY",message="Subscriber limit",retryable=True),reply_to=f["id"]))
                        return
                    self.subscriptions.setdefault(topic,{})[w] = peer
                    try:
                        await self._write(w,frame("ACK",{"status":"accepted"},reply_to=f["id"]))
                        admission.reschedule(None)
                        while True:
                            control = await read_frame(r)
                            if control["type"] != "UNSUBSCRIBE" or control["body"] != {"topic":topic}:
                                raise MeshError("INVALID_FRAME")
                            await self._write(w,frame("ACK",{"status":"accepted"},reply_to=control["id"]))
                            return
                    finally:
                        self.subscriptions[topic].pop(w,None)
                        if not self.subscriptions[topic]:
                            del self.subscriptions[topic]
                if kind == "RPC_REQUEST":
                    action = "rpc.invoke:" + str(f["body"].get("method", ""))
                if not action or not self._allowed(peer,action):
                    await self._write(w,frame("ERROR",dict(code="FORBIDDEN",message="Operation denied",retryable=False),reply_to=f["id"]))
                    return
                b = f["body"]
                if kind == "CAP_LIST":
                    if set(b) - {"filter"} or ("filter" in b and (not isinstance(b["filter"],str) or len(b["filter"]) > 128)):
                        raise ValueError("body")
                    prefix=b.get("filter","")
                    items=[v for v in self.capabilities_registry.values() if v["name"].startswith(prefix)]
                    await self._write(w,frame("CAP_RESULT",dict(items=items),reply_to=f["id"]))
                    return
                if kind == "RPC_REQUEST":
                    if set(b) != {"method","params","timeout_ms","streaming"} or type(b["streaming"]) is not bool:
                        raise ValueError("body")
                    method=b["method"]; ms=b["timeout_ms"]
                    handler=(self.rpc_stream_handlers if b["streaming"] else self.rpc_handlers).get(method)
                    if type(ms) is not int or not 1 <= ms <= 120000:
                        raise ValueError("timeout")
                    if not handler:
                        await self._write(w,frame("ERROR",dict(code="NOT_FOUND",message="Capability unavailable",retryable=False),reply_to=f["id"]))
                        return
                    if self.active_handlers >= 8:
                        await self._write(w,frame("ERROR",dict(code="BUSY",message="Handler limit",retryable=True),reply_to=f["id"]))
                        return
                    admission.reschedule(asyncio.get_running_loop().time()+ms/1000+5)
                    self.active_handlers += 1
                    try:
                        if b["streaming"]:
                            await self._serve_rpc_stream(peer,r,w,f,handler,ms)
                            return
                        try:
                            async with asyncio.timeout(ms/1000):
                                result=await handler(peer,b["params"])
                        except TimeoutError:
                            await self._write(w,frame("ERROR",dict(code="TIMEOUT",message="Handler deadline",retryable=False),reply_to=f["id"]))
                            return
                        except MeshError as exc:
                            await self._write(w,frame("ERROR",dict(code=exc.code,message="Operation failed",retryable=exc.retryable),reply_to=f["id"]))
                            return
                    finally:
                        self.active_handlers -= 1
                    await self._write(w,frame("RPC_RESULT",dict(value=result),reply_to=f["id"]))
                    return
                required = {"kind","data","ack"} if kind == "MESSAGE" else {"kind","data","timeout_ms"}
                if set(b) != required or "reply_to" in f or "stream" in f or "seq" in f:
                    raise ValueError("body")
                if kind == "MESSAGE":
                    await self._receive_message(peer,f,w)
                else:
                    value = unpack(b)
                    ms = b.get("timeout_ms")
                    if type(ms) is not int or not 1 <= ms <= 120000:
                        raise ValueError("request")
                    if not self.handler:
                        await self._write(w,frame("ERROR",dict(code="NOT_FOUND",message="No request handler",retryable=False),reply_to=f["id"]))
                        return
                    if self.active_handlers >= 8:
                        await self._write(w,frame("ERROR",dict(code="BUSY",message="Handler limit",retryable=True),reply_to=f["id"]))
                        return
                    admission.reschedule(asyncio.get_running_loop().time()+ms/1000+5)
                    self.active_handlers += 1
                    try:
                        try:
                            async with asyncio.timeout(ms/1000):
                                result = await self.handler(peer,value)
                        except TimeoutError:
                            await self._write(w,frame("ERROR",dict(code="TIMEOUT",message="Handler deadline",retryable=False),reply_to=f["id"]))
                            return
                    finally:
                        self.active_handlers -= 1
                    await self._write(w,frame("RESPONSE",payload(result),reply_to=f["id"]))
        except (Exception, asyncio.CancelledError):
            pass
        finally:
            self.active.discard(w)
            w.close()
            try:
                await w.wait_closed()
            except Exception:
                pass
    async def _exchange(self, peer, endpoint, f, timeout):
        async with asyncio.timeout(timeout):
            if peer not in self.identity.trust:
                raise MeshError("UNAUTHENTICATED")
            host, port = endpoint or self.endpoints[peer]
            r,w = await asyncio.open_connection(host,port,ssl=self._context(False),server_hostname="googly-23",ssl_handshake_timeout=5)
            self.active.add(w)
            try:
                self._peer(w,peer)
                await self._hello(r,w,peer)
                await self._write(w,f)
                if f["type"] == "MESSAGE" and not f["body"]["ack"]:
                    return None
                reply = await read_frame(r)
                if reply.get("reply_to") != f["id"]:
                    raise MeshError("INVALID_FRAME")
                if reply["type"] == "ERROR":
                    raise remote_error(reply)
                return reply
            finally:
                self.active.discard(w)
                w.close()
                try:
                    await w.wait_closed()
                except Exception:
                    pass
    def register_rpc(self, method, handler, *, version="1", description=""):
        if method in self.capabilities_registry:
            raise ValueError("method")
        self.advertise({"name":method,"version":version,"description":description,
                        "streaming":False,"available":True})
        self.rpc_handlers[method]=handler
    def configure_inbox(self, name, root, accept):
        from .file_transfer import configure_inbox
        configure_inbox(self,name,root,accept)
    async def send_file(self, peer, root, inbox, *, endpoint=None, transfer_id=None, timeout=120):
        from .file_transfer import send_file
        return await send_file(self,peer,root,inbox,endpoint=endpoint,transfer_id=transfer_id,timeout=timeout)
    def start_file_transfer(self, peer, root, inbox, *, endpoint=None, transfer_id=None, timeout=120):
        from .file_transfer import FileTransfer
        return FileTransfer(self,peer,root,inbox,endpoint=endpoint,transfer_id=transfer_id,timeout=timeout)
    def register_rpc_stream(self, method, handler, *, version="1", description=""):
        if method in self.capabilities_registry:
            raise ValueError("method")
        self.advertise({"name":method,"version":version,"description":description,
                        "streaming":True,"available":True})
        self.rpc_stream_handlers[method]=handler
    def advertise(self, capability):
        """Publish bounded local metadata to peers granted capability.list."""
        item = validate_capability(capability)
        name = item["name"]
        if name in self.rpc_handlers or (name not in self.capabilities_registry and len(self.capabilities_registry) >= 128):
            raise MeshError("RESOURCE_EXHAUSTED")
        candidate = dict(self.capabilities_registry)
        candidate[name] = item
        try:
            if len(encode(frame("CAP_RESULT",{"items":list(candidate.values())}))) > 524288:
                raise MeshError("RESOURCE_EXHAUSTED")
        except ValueError as exc:
            raise MeshError("RESOURCE_EXHAUSTED") from exc
        self.capabilities_registry[name] = copy.deepcopy(item)
    async def capabilities(self, peer, *, endpoint=None, filter=None, timeout=10):
        session=self.sessions.get(peer)
        reply=await session.capabilities(filter,timeout=timeout) if session and not session.closed else await self._exchange(peer,endpoint,frame("CAP_LIST",{} if filter is None else {"filter":filter}),timeout)
        if reply["type"]!="CAP_RESULT" or set(reply["body"])!={"items"} or not isinstance(reply["body"]["items"],list) or len(reply["body"]["items"])>128:
            raise MeshError("INVALID_FRAME")
        try:
            return [validate_capability(item) for item in reply["body"]["items"]]
        except MeshError as exc:
            raise MeshError("INVALID_FRAME") from exc
    async def invoke(self, peer, method, params, *, endpoint=None, timeout=10):
        session=self.sessions.get(peer)
        if session and not session.closed:
            return await session.invoke(method,params,timeout=timeout)
        ms=min(120000,max(1,int(timeout*1000)))
        f=frame("RPC_REQUEST",dict(method=method,params=params,timeout_ms=ms,streaming=False))
        reply=await self._exchange(peer,endpoint,f,timeout)
        if reply["type"]!="RPC_RESULT" or set(reply["body"])!={"value"}:
            raise MeshError("INVALID_FRAME")
        return reply["body"]["value"]
    async def invoke_stream(self, peer, method, params, *, endpoint=None, timeout=10):
        if peer not in self.identity.trust or self.identity.trust[peer]["blocked"]:
            raise MeshError("UNAUTHENTICATED")
        session=self.sessions.get(peer)
        if session and not session.closed:
            return await session.invoke_stream(method,params,timeout=timeout)
        host, port = endpoint or self.endpoints[peer]
        reader, writer = await asyncio.open_connection(host,port,ssl=self._context(False),server_hostname="googly-23",ssl_handshake_timeout=5)
        self.active.add(writer)
        try:
            async with asyncio.timeout(timeout):
                self._peer(writer,peer)
                await self._hello(reader,writer,peer)
                request=frame("RPC_REQUEST",{"method":method,"params":params,"timeout_ms":min(120000,max(1,int(timeout*1000))),"streaming":True})
                await self._write(writer,request)
                reply=await read_frame(reader)
            if reply.get("reply_to") != request["id"]:
                raise MeshError("INVALID_FRAME")
            if reply["type"] == "ERROR":
                raise remote_error(reply)
            if reply["type"] != "STREAM_OPEN" or reply["body"] != {"kind":"json"} or not reply.get("stream") or "seq" in reply:
                raise MeshError("INVALID_FRAME")
            stream=RpcStream(self,peer,request["id"],reply["stream"],reader,writer,timeout)
            await self._write(writer,frame("STREAM_CREDIT",{"bytes":262144},stream=reply["stream"]))
            return stream
        except BaseException:
            self.active.discard(writer)
            writer.close()
            raise
    async def send(self, peer, value, *, endpoint=None, ack=True, timeout=10):
        session = self.sessions.get(peer)
        if session and not session.closed and ack:
            return await session.send(value,ack=ack,timeout=timeout)
        reply = await self._exchange(peer,endpoint,frame("MESSAGE",dict(**payload(value),ack=ack)),timeout)
        if reply is None:
            return None
        if reply["type"] != "ACK":
            raise MeshError("INVALID_FRAME")
        return reply["body"]
    async def broadcast(self, value, peers=None, *, endpoints=None, ack=True, timeout=10):
        """Fan out a message to at most 32 peers and report each outcome."""
        if isinstance(peers, (str, bytes)):
            raise MeshError("INVALID_ARGUMENT")
        selected = list(peers) if peers is not None else [
            peer for peer, trust in self.identity.trust.items() if not trust["blocked"]
        ]
        if (len(selected) > 32 or any(not isinstance(peer, str) for peer in selected)
                or len(selected) != len(set(selected))):
            raise MeshError("INVALID_ARGUMENT")
        destinations = endpoints or {}
        if not isinstance(destinations, dict):
            raise MeshError("INVALID_ARGUMENT")
        limit = asyncio.Semaphore(8)
        async def deliver(peer):
            async with limit:
                try:
                    if peer not in self.identity.trust or self.identity.trust[peer]["blocked"]:
                        raise MeshError("UNAUTHENTICATED")
                    result = await self.send(peer, value, endpoint=destinations.get(peer), ack=ack, timeout=timeout)
                    return {"success": True, "result": result}
                except Exception as exc:
                    return {"success": False, "error": exc.code if isinstance(exc, MeshError) else "UNAVAILABLE"}
        results = await asyncio.gather(*(deliver(peer) for peer in selected))
        return dict(zip(selected, results))
    async def request(self, peer, value, *, endpoint=None, timeout=10):
        session=self.sessions.get(peer)
        if session and not session.closed:
            return await session.request(value,timeout=timeout)
        reply = await self._exchange(peer,endpoint,frame("REQUEST",dict(**payload(value),timeout_ms=min(120000,max(1,int(timeout*1000))))),timeout)
        if reply["type"] != "RESPONSE":
            raise MeshError("INVALID_FRAME")
        return unpack(reply["body"])

    async def subscribe(self, peer, topic, *, endpoint=None, timeout=10):
        """Subscribe to a trusted publisher's exact topic for this connection."""
        if not isinstance(topic,str) or len(topic)>128 or not TOPIC.fullmatch(topic):
            raise MeshError("INVALID_ARGUMENT")
        if not self._allowed(peer,"event.receive:"+topic):
            raise MeshError("FORBIDDEN")
        session=self.sessions.get(peer)
        if session and not session.closed:
            return await session.subscribe(topic,timeout=timeout)
        async with asyncio.timeout(timeout):
            if peer not in self.identity.trust or self.identity.trust[peer]["blocked"]:
                raise MeshError("UNAUTHENTICATED")
            host, port = endpoint or self.endpoints[peer]
            r,w = await asyncio.open_connection(host,port,ssl=self._context(False),server_hostname="googly-23",ssl_handshake_timeout=5)
            self.active.add(w)
            try:
                self._peer(w,peer)
                await self._hello(r,w,peer)
                request = frame("SUBSCRIBE",{"topic":topic})
                await self._write(w,request)
                reply = await read_frame(r)
                if reply.get("reply_to") != request["id"]:
                    raise MeshError("INVALID_FRAME")
                if reply["type"] == "ERROR":
                    raise remote_error(reply)
                if reply["type"] != "ACK" or reply["body"] != {"status":"accepted"}:
                    raise MeshError("INVALID_FRAME")
                return EventSubscription(self,peer,topic,r,w)
            except BaseException:
                self.active.discard(w)
                w.close()
                raise

    async def publish(self, topic, data, *, timeout=10):
        """Send a best-effort event to active authorized subscribers."""
        if not isinstance(topic,str) or len(topic)>128 or not TOPIC.fullmatch(topic):
            raise MeshError("INVALID_ARGUMENT")
        event = frame("EVENT",{"topic":topic,"event_id":str(uuid.uuid4()),"data":data})
        encode(event)
        subscribers = list(self.subscriptions.get(topic,{}).items())
        limit = asyncio.Semaphore(8)
        async def deliver(writer, peer):
            async with limit:
                if not self._allowed(peer,"event.subscribe:"+topic):
                    writer.close()
                    return peer, {"success":False,"error":"FORBIDDEN"}
                try:
                    async with asyncio.timeout(timeout):
                        await self._write(writer,event)
                    return peer, {"success":True}
                except Exception:
                    writer.close()
                    return peer, {"success":False,"error":"UNAVAILABLE"}
        return dict(await asyncio.gather(*(deliver(writer,peer) for writer,peer in subscribers)))
