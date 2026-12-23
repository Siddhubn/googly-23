import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { decode,encode } from '../dist/wire.js';
test('shared framing vectors',async()=>{
  const data=JSON.parse(await readFile(new URL('../../../protocol/test-vectors/frames.json',import.meta.url),'utf8'));
  for(const v of data.vectors){
    const raw=Buffer.from(v.frame_hex,'hex');
    if(v.valid){assert.equal(JSON.stringify(decode(raw)),JSON.stringify(v.expected));assert.deepEqual(decode(encode(decode(raw))),decode(raw));}
    else assert.throws(()=>decode(raw),v.name);
  }
});
