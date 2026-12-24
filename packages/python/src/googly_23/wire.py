"""Bounded v1 wire codec."""
import json
import math
import re
import struct

MAX = 1048576
TYPES = set("HELLO HELLO_ACK PING PONG CLOSE MESSAGE REQUEST RESPONSE ACK ERROR CANCEL SUBSCRIBE UNSUBSCRIBE EVENT CAP_LIST CAP_RESULT RPC_REQUEST RPC_RESULT STREAM_OPEN STREAM_CREDIT STREAM_DATA STREAM_END FILE_OFFER FILE_PAGE FILE_ACCEPT FILE_CHUNK FILE_COMMIT FILE_RESULT".split())
UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}")

def _pairs(pairs):
    d = {}
    for k, v in pairs:
        if k in d:
            raise ValueError("duplicate key")
        d[k] = v
    return d

def _check(v, depth=0):
    if isinstance(v, (dict, list)):
        if depth >= 32:
            raise ValueError("depth")
        for k, x in (v.items() if isinstance(v, dict) else enumerate(v)):
            if isinstance(v, dict):
                if not isinstance(k, str):
                    raise ValueError("key")
                k.encode("utf-8")
            _check(x, depth + 1)
    elif isinstance(v, str):
        v.encode("utf-8")
    elif type(v) in (int, float):
        if abs(v) > 9007199254740991 or not math.isfinite(v):
            raise ValueError("number")
    elif v is not None and type(v) is not bool:
        raise ValueError("value")

def validate(o):
    _check(o)
    if not isinstance(o, dict) or not {"v","id","type","body"} <= o.keys() or not o.keys() <= {"v","id","type","body","reply_to","stream","seq"}:
        raise ValueError("envelope")
    if type(o["v"]) is not int or o["v"] != 1 or not isinstance(o["type"], str) or o["type"] not in TYPES or not isinstance(o["body"], dict):
        raise ValueError("envelope")
    for k in ("id", "reply_to", "stream"):
        if k in o and not (isinstance(o[k], str) and UUID.fullmatch(o[k])):
            raise ValueError("uuid")
    if "seq" in o and not (type(o["seq"]) is int and 0 <= o["seq"] <= 9007199254740991):
        raise ValueError("seq")
    if o["type"] not in {"MESSAGE","REQUEST","RESPONSE","RPC_REQUEST","RPC_RESULT","EVENT","CAP_RESULT","STREAM_DATA","FILE_OFFER","FILE_ACCEPT","FILE_CHUNK"} and len(json.dumps(o, ensure_ascii=False, separators=(",", ":")).encode()) > 65536:
        raise ValueError("control frame")
    return o

def decode(raw):
    if not 4 <= len(raw) <= MAX + 4 or struct.unpack(">I", raw[:4])[0] != len(raw)-4 or len(raw)==4:
        raise ValueError("length")
    def bad(_):
        raise ValueError("number")
    return validate(json.loads(raw[4:].decode("utf-8"), object_pairs_hook=_pairs, parse_constant=bad))

def encode(o):
    validate(o)
    b = json.dumps(o, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()
    if len(b)>MAX:
        raise ValueError("length")
    return struct.pack(">I", len(b))+b

async def read_frame(reader):
    frame, _ = await read_frame_sized(reader)
    return frame

async def read_frame_sized(reader):
    h = await reader.readexactly(4)
    n = int.from_bytes(h, "big")
    if not 1 <= n <= MAX:
        raise ValueError("length")
    return decode(h + await reader.readexactly(n)), n
