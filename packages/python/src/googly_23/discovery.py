"""Minimal bounded DNS-SD codec for the opt-in googly-23 IPv4 LAN profile."""
from __future__ import annotations
import socket
import ipaddress
import struct
import time

SERVICE = "_googly-23._tcp.local."
GROUP = "224.0.0.251"
PORT = 5353
MAX_PACKET = 9000
TTL = 30

def name_encode(name: str) -> bytes:
    labels = name.rstrip(".").split(".")
    out = bytearray()
    for label in labels:
        b = label.encode("ascii").lower()
        if not b or len(b) > 63:
            raise ValueError("DNS label")
        out.append(len(b)); out.extend(b)
    out.append(0)
    return bytes(out)

def read_name(packet: bytes, offset: int) -> tuple[str, int]:
    labels=[]; pos=offset; end=None; seen=set()
    for _ in range(32):
        if pos >= len(packet):
            raise ValueError("DNS name")
        n=packet[pos]
        if n == 0:
            if end is None: end=pos+1
            return ".".join(labels)+".", end
        if n & 0xC0 == 0xC0:
            if pos+1 >= len(packet): raise ValueError("DNS pointer")
            ptr=((n&0x3f)<<8)|packet[pos+1]
            if ptr >= len(packet) or ptr in seen: raise ValueError("DNS pointer")
            seen.add(ptr)
            if end is None: end=pos+2
            pos=ptr
            continue
        if n & 0xC0 or n > 63 or pos+1+n > len(packet): raise ValueError("DNS label")
        try: label=packet[pos+1:pos+1+n].decode("ascii").lower()
        except UnicodeError as e: raise ValueError("DNS label") from e
        labels.append(label); pos += n+1
    raise ValueError("DNS depth")

def query() -> bytes:
    return struct.pack("!HHHHHH",0,0,1,0,0,0)+name_encode(SERVICE)+struct.pack("!HH",12,1)

def announcement(peer_id: str, host: str, port: int, *, goodbye=False) -> bytes:
    if len(peer_id)!=64 or any(c not in "0123456789abcdef" for c in peer_id) or not 1<=port<=65535:
        raise ValueError("peer")
    instance="g-"+peer_id[:40]+"."+SERVICE
    hostname="p-"+peer_id[:32]
    address=socket.inet_aton(host)
    records=[]
    def rr(owner, typ, data):
        records.append(name_encode(owner)+struct.pack("!HHIH",typ,0x8001,0 if goodbye else TTL,len(data))+data)
    rr(SERVICE,12,name_encode(instance))
    rr(instance,33,struct.pack("!HHH",0,0,port)+name_encode(hostname+".local."))
    txt=("v=1","id="+peer_id)
    tdata=b"".join(bytes([len(x.encode())])+x.encode() for x in txt)
    rr(instance,16,tdata)
    rr(hostname+".local.",1,address)
    return struct.pack("!HHHHHH",0,0x8400,0,4,0,0)+b"".join(records)

def parse(packet: bytes) -> list[tuple[str,str,int]]:
    if not 12<=len(packet)<=MAX_PACKET: raise ValueError("DNS packet size")
    _ident, flags, qd, an, ns, ar=struct.unpack("!HHHHHH",packet[:12])
    if flags & 0x8000 == 0 or sum((qd,an,ns,ar))>128: raise ValueError("DNS header")
    pos=12
    for _ in range(qd):
        _,pos=read_name(packet,pos)
        if pos+4>len(packet): raise ValueError("DNS question")
        pos+=4
    records={}
    for _ in range(an+ns+ar):
        owner,pos=read_name(packet,pos)
        if pos+10>len(packet): raise ValueError("DNS record")
        typ,cls,ttl,ln=struct.unpack("!HHIH",packet[pos:pos+10]); pos+=10
        if ln>MAX_PACKET or pos+ln>len(packet): raise ValueError("DNS rdata")
        start=pos; data=packet[pos:pos+ln]; pos+=ln
        if ttl>TTL: ttl=TTL
        if typ==12:
            target,end=read_name(packet,start)
            if end>pos: raise ValueError("PTR")
            records[(owner,typ)]=target
        elif typ==33 and ln>=7:
            target,end=read_name(packet,start+6)
            if end>pos: raise ValueError("SRV")
            records[(owner,typ)]=(struct.unpack("!H",data[4:6])[0],target)
        elif typ==16:
            vals=[]; i=0
            while i<len(data):
                n=data[i]; i+=1
                if i+n>len(data): raise ValueError("TXT")
                vals.append(data[i:i+n].decode("ascii")); i+=n
            records[(owner,typ)]=vals
        elif typ==1 and ln==4:
            records[(owner,typ)]=socket.inet_ntoa(data)
    peers=[]
    for (owner,typ),target in records.items():
        if owner.lower()!=SERVICE or typ!=12 or not target.lower().endswith(SERVICE): continue
        srv=records.get((target,33)); txt=records.get((target,16))
        if not srv or not txt: continue
        props=dict(x.split("=",1) for x in txt if "=" in x)
        peer=props.get("id","")
        host=srv[1]
        address=records.get((host,1))
        if props.get("v")!="1" or len(peer)!=64 or any(c not in "0123456789abcdef" for c in peer) or not address or not 1<=srv[0]<=65535: continue
        peers.append((peer,address,srv[0]))
        if len(peers)>=256: break
    return peers

class Discovery:
    def __init__(self, peer_id: str, host: str, port: int):
        self.peer_id=peer_id; self.host=host; self.port=port
        self.sock=None; self.task=None; self.peers={}; self.stop=False; self.query_times={}
    async def start(self):
        import asyncio
        sock=socket.socket(socket.AF_INET,socket.SOCK_DGRAM,socket.IPPROTO_UDP)
        sock.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
        try: sock.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEPORT,1)
        except (AttributeError,OSError): pass
        sock.bind(("",PORT))
        sock.setsockopt(socket.IPPROTO_IP,socket.IP_ADD_MEMBERSHIP,socket.inet_aton(GROUP)+socket.inet_aton(self.host))
        sock.setsockopt(socket.IPPROTO_IP,socket.IP_MULTICAST_IF,socket.inet_aton(self.host))
        sock.setsockopt(socket.IPPROTO_IP,socket.IP_MULTICAST_TTL,255)
        sock.setblocking(False); self.sock=sock
        loop=asyncio.get_running_loop()
        sock.sendto(query(),(GROUP,PORT))
        sock.sendto(announcement(self.peer_id,self.host,self.port),(GROUP,PORT))
        self.task=asyncio.create_task(self._run(loop),name="googly-23-mdns")
    async def _run(self,loop):
        import asyncio
        while not self.stop:
            try:
                packet,addr=await asyncio.wait_for(loop.sock_recvfrom(self.sock,MAX_PACKET+1),1)
                if packet == query():
                    now=time.monotonic()
                    if ipaddress.ip_address(addr[0]).is_private and now-self.query_times.get(addr[0],-1e9)>=1:
                        self.query_times[addr[0]]=now
                        if len(self.query_times)>256:
                            self.query_times={k:v for k,v in self.query_times.items() if now-v<30}
                        self.sock.sendto(announcement(self.peer_id,self.host,self.port),(GROUP,PORT))
                    continue
                now=time.monotonic()
                for peer,host,port in parse(packet):
                    if host != addr[0]:
                        continue
                    if peer!=self.peer_id and (peer in self.peers or len(self.peers)<256):
                        self.peers[peer]=(host,port,now+TTL)
                if len(self.peers)>256:
                    self.peers={k:v for k,v in self.peers.items() if v[2]>now}
            except asyncio.TimeoutError:
                now=time.monotonic()
                self.peers={k:v for k,v in self.peers.items() if v[2]>now}
            except (OSError,ValueError):
                continue
    async def discover(self,timeout:float=1.0, trusted_ids=None):
        import asyncio
        self.sock.sendto(query(),(GROUP,PORT))
        await asyncio.sleep(min(max(timeout,0),10))
        now=time.monotonic()
        return [{"id":k,"host":v[0],"port":v[1],"expires_at":v[2]}
                for k,v in self.peers.items() if v[2]>now and (trusted_ids is None or k in trusted_ids)]
    async def close(self):
        import asyncio
        self.stop=True
        if self.task:
            self.task.cancel()
            await asyncio.gather(self.task,return_exceptions=True)
        if self.sock:
            try: self.sock.sendto(announcement(self.peer_id,self.host,self.port,goodbye=True),(GROUP,PORT))
            except OSError: pass
            self.sock.close()
