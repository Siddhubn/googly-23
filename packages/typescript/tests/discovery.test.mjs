import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {mdnsQuery,mdnsAnnouncement,parseMdns} from '../dist/discovery.js';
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
