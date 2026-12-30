import test from 'node:test';
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {mkdtemp,mkdir,writeFile,rm,symlink,rename,readFile} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {storeChunk} from '../dist/file_transfer.js';

test('duplicate chunk rejects symlink and replaced staging directory',async()=>{
  const root=await mkdtemp(join(tmpdir(),'googly23-stage-'));
  const stage=join(root,'stage');
  const data=Buffer.from('verified chunk');
  const digest=createHash('sha256').update(data).digest('hex');
  const manifest={version:1,entries:[{kind:'file',path:'x',size:data.length,sha256:digest,chunks:[digest]}]};
  try{
    await mkdir(stage);
    assert.equal(await storeChunk(stage,manifest,'x',0,data,digest),'accepted');
    assert.equal(await storeChunk(stage,manifest,'x',0,data,digest),'duplicate');
    const outside=join(root,'outside');
    await writeFile(outside,data);
    await rm(join(stage,'0-0'));
    await symlink(outside,join(stage,'0-0'));
    await assert.rejects(storeChunk(stage,manifest,'x',0,data,digest),{code:'INTEGRITY_FAILED'});
    await rename(stage,join(root,'old-stage'));
    await symlink(join(root,'old-stage'),stage,'dir');
    await assert.rejects(storeChunk(stage,manifest,'x',0,data,digest),{code:'INTEGRITY_FAILED'});
    assert.deepEqual(await readFile(outside),data);
  }finally{await rm(root,{recursive:true,force:true});}
});
