"""Authenticated local TCP peer. Connections are scoped to an operation."""
import asyncio
import base64
import ssl
import uuid
from collections import OrderedDict
from cryptography import x509
from cryptography.hazmat.primitives import serialization
from .identity import Identity, digest
from .discovery import Discovery
from .wire import encode, read_frame, MAX

class MeshError(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.code = code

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
        self.handler = None
        self.active = set()
        self.seen = OrderedDict()
        self.endpoints = {}
        self.discovery = None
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
        for writer in list(self.active):
            writer.close()
        if self.server:
            self.server.close()
            await self.server.wait_closed()
            self.server = None
            await self.start()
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
            self.server = await asyncio.start_server(self._accept, self.host, self.port,
                ssl=self.server_context, ssl_handshake_timeout=5, limit=MAX+4, start_serving=True)
            self.port = self.server.sockets[0].getsockname()[1]
            if self.lan:
                try:
                    self.discovery = Discovery(self.id,self.host,self.port)
                    await self.discovery.start()
                except Exception:
                    await self.close()
                    raise
        return self
    async def close(self):
        if self.discovery:
            await self.discovery.close()
            self.discovery = None
        if self.server:
            self.server.close()
            await self.server.wait_closed()
            self.server = None
        for w in list(self.active):
            w.close()
        await asyncio.gather(*(w.wait_closed() for w in list(self.active)), return_exceptions=True)
    async def __aenter__(self):
        return await self.start()
    async def __aexit__(self, *args):
        await self.close()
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
        h = frame("HELLO", dict(peer_id=self.id,min_version=1,max_version=1,extensions={},max_frame=MAX))
        await self._write(w,h)
        other = await read_frame(r)
        b = other["body"]
        if other["type"] != "HELLO" or b.get("peer_id") != peer or b.get("min_version") != 1 or b.get("max_version") != 1 or b.get("extensions") != {} or type(b.get("max_frame")) is not int or not 65536 <= b["max_frame"] <= MAX:
            raise MeshError("UNSUPPORTED_VERSION")
        await self._write(w,frame("HELLO_ACK",dict(version=1,extensions={},max_frame=b["max_frame"]),reply_to=other["id"]))
        ack = await read_frame(r)
        if ack["type"] != "HELLO_ACK" or ack.get("reply_to") != h["id"] or ack["body"] != dict(version=1,extensions={},max_frame=MAX):
            raise MeshError("INVALID_FRAME")
    def _allowed(self, peer, action):
        entry = self.identity.trust.get(peer)
        return bool(entry and not entry["blocked"] and action in entry["grants"])
    async def _accept(self, r, w):
        if len(self.active) >= 32:
            w.close()
            return
        self.active.add(w)
        try:
            async with asyncio.timeout(15):
                peer = self._peer(w)
                async with asyncio.timeout(5):
                    await self._hello(r,w,peer)
                f = await read_frame(r)
                kind = f["type"]
                action = {"MESSAGE":"message.receive","REQUEST":"message.request"}.get(kind)
                if not action or not self._allowed(peer,action):
                    await self._write(w,frame("ERROR",dict(code="FORBIDDEN",message="Operation denied",retryable=False),reply_to=f["id"]))
                    return
                b = f["body"]
                required = {"kind","data","ack"} if kind == "MESSAGE" else {"kind","data","timeout_ms"}
                if set(b) != required or "reply_to" in f or "stream" in f or "seq" in f:
                    raise ValueError("body")
                value = unpack(b)
                if kind == "MESSAGE":
                    if type(b.get("ack")) is not bool:
                        raise ValueError("ack")
                    key = (peer,f["id"])
                    now = asyncio.get_running_loop().time()
                    while self.seen and now - next(iter(self.seen.values())) > 300:
                        self.seen.popitem(last=False)
                    duplicate = key in self.seen
                    if not duplicate:
                        if self.inbox.full():
                            raise MeshError("BUSY")
                        self.inbox.put_nowait((peer,value))
                        self.seen[key] = asyncio.get_running_loop().time()
                        while sum(k[0] == peer for k in self.seen)>4096:
                            oldest = next(k for k in self.seen if k[0] == peer)
                            del self.seen[oldest]
                        while len(self.seen)>32768:
                            self.seen.popitem(last=False)
                    if b["ack"]:
                        await self._write(w,frame("ACK",dict(status="duplicate" if duplicate else "accepted"),reply_to=f["id"]))
                else:
                    ms = b.get("timeout_ms")
                    if type(ms) is not int or not 1 <= ms <= 120000:
                        raise ValueError("request")
                    if not self.handler:
                        await self._write(w,frame("ERROR",dict(code="NOT_FOUND",message="No request handler",retryable=False),reply_to=f["id"]))
                        return
                    async with asyncio.timeout(ms/1000):
                        result = await self.handler(peer,value)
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
                    raise MeshError(reply["body"].get("code","INTERNAL"))
                return reply
            finally:
                self.active.discard(w)
                w.close()
                try:
                    await w.wait_closed()
                except Exception:
                    pass
    async def send(self, peer, value, *, endpoint=None, ack=True, timeout=10):
        reply = await self._exchange(peer,endpoint,frame("MESSAGE",dict(**payload(value),ack=ack)),timeout)
        if reply is None:
            return None
        if reply["type"] != "ACK":
            raise MeshError("INVALID_FRAME")
        return reply["body"]
    async def request(self, peer, value, *, endpoint=None, timeout=10):
        reply = await self._exchange(peer,endpoint,frame("REQUEST",dict(**payload(value),timeout_ms=min(120000,max(1,int(timeout*1000))))),timeout)
        if reply["type"] != "RESPONSE":
            raise MeshError("INVALID_FRAME")
        return unpack(reply["body"])
