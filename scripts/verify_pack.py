#!/usr/bin/env python3
"""Verify specification pack completeness and structural frame fixtures, not runtime implementation."""
import json, struct, pathlib, re, math
root = pathlib.Path(__file__).resolve().parents[1]
required = ['README.md','AGENTS.md','PRD.md','protocol/SPEC.md','protocol/schemas/envelope.schema.json','protocol/test-vectors/frames.json','protocol/test-vectors/config-defaults.json']
required += ['context/'+n+'.md' for n in 'INDEX ARCHITECTURE SECURITY THREAT_MODEL SDK_PYTHON SDK_TYPESCRIPT AI_AGENTS MCP TASKS SYNC FILES EXTENSIONS CLI_CONFIG TESTING PERFORMANCE PUBLISHING ROADMAP ACCEPTANCE STATUS DECISIONS LIMITATIONS'.split()]
required += ['templates/'+n+'.md' for n in 'ADR MILESTONE VERIFICATION RELEASE'.split()]
for f in required:
    assert (root/f).is_file() and (root/f).stat().st_size, f
schema = json.loads((root/'protocol/schemas/envelope.schema.json').read_text())
types = set(schema['properties']['type']['enum'])
uuid = re.compile(schema['$defs']['uuid']['pattern'])
def pairs(items):
    out={}
    for k,v in items:
        if k in out: raise ValueError('duplicate')
        out[k]=v
    return out
def integer(s):
    n=int(s)
    if abs(n)>2**53-1: raise ValueError('number')
    return n
def constant(s): raise ValueError('json')
def parse(raw):
    if len(raw)<4: raise ValueError('length')
    n=struct.unpack('>I',raw[:4])[0]
    if not 1<=n<=1048576: raise ValueError('length')
    if len(raw)!=n+4: raise ValueError('truncated')
    obj=json.loads(raw[4:].decode('utf-8'),object_pairs_hook=pairs,parse_int=integer,parse_constant=constant)
    if not isinstance(obj,dict) or not {'v','id','type','body'}<=obj.keys() or not obj.keys()<=set(schema['properties']): raise ValueError('envelope')
    if obj['v']!=1: raise ValueError('version')
    if obj['type'] not in types or not isinstance(obj['body'],dict): raise ValueError('envelope')
    for k in ('id','reply_to','stream'):
        if k in obj and not (isinstance(obj[k],str) and uuid.fullmatch(obj[k])): raise ValueError('envelope')
    return obj
data=json.loads((root/'protocol/test-vectors/frames.json').read_text())
for v in data['vectors']:
    try: obj=parse(bytes.fromhex(v['frame_hex']))
    except (ValueError,UnicodeError) as ex:
        assert not v['valid'], (v['name'],str(ex))
    else:
        assert v['valid'] and obj==v['expected'], v['name']
config=json.loads((root/'protocol/test-vectors/config-defaults.json').read_text())
assert config['require_pairing'] and not config['lan'] and not config['telemetry']
assert config['max_frame_bytes']==1048576 and config['stream_window_bytes']==262144
prd=(root/'PRD.md').read_text()
accept=(root/'context/ACCEPTANCE.md').read_text()
for i in range(1,19):
    key=f'MD-{i:02}'
    assert key in prd and key in accept,key
print(f'PASS: {len(required)} required files, {len(data["vectors"])} structural fixtures, 18 traceability IDs.')
print('Design pack fixtures checked. Run scripts/test_all.py for runtime verification.')
