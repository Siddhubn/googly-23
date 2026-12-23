import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {mkdtemp,rm} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {mdnsQuery,mdnsAnnouncement,parseMdns} from '../dist/discovery.js';
import {Mesh} from '../dist/index.js';
test('DNS-SD query and announcement match the shared vectors',async()=>{
  const v=JSON.parse(await readFile(new URL('../../../protocol/test-vectors/discovery.json',import.meta.url),'utf8'));
  assert.equal(mdnsQuery().toString('hex'),v.query_hex);
  const id=v.expected[0].id;
  const response=mdnsAnnouncement(id,'192.168.1.7',4444);
  assert.equal(response.toString('hex'),v.response_hex);
  assert.deepEqual(parseMdns(response),v.expected);
});
test('rejects malformed DNS packets and bounds labels',()=>{
  assert.throws(()=>parseMdns(Buffer.alloc(11)));
  assert.throws(()=>mdnsAnnouncement('a'.repeat(64),'192.168.1.7',65536));
});
test('Mesh exposes trusted discovery hints and caches manual endpoint candidates',async()=>{
  const root=await mkdtemp(join(tmpdir(),'googly-23-discovery-'));
  try {
    const a=await Mesh.create({directory:join(root,'a')});
    const b=await Mesh.create({directory:join(root,'b')});
    assert.deepEqual(await a.discover(),[]);
    await a.pair(b.exportInvitation(),{verifiedFingerprint:b.exportInvitation().cert_sha256});
    a.discovery={discover:async(_timeout,trusted)=>{
      if(trusted && !trusted.has(b.id))return [];
      return [{id:b.id,host:'192.168.1.7',port:4444,expiresAt:12345}];
    },close:()=>{}};
    assert.deepEqual(await a.discover({trustedOnly:true}),[{id:b.id,host:'192.168.1.7',port:4444,expires_at:12345,trusted:true}]);
    assert.deepEqual(a.endpoints.get(b.id),{host:'192.168.1.7',port:4444});
    await a.revoke(b.id);
    assert.deepEqual(await a.discover({trustedOnly:true}),[]);
    await a.close();await b.close();
  } finally {await rm(root,{recursive:true,force:true});}
});
