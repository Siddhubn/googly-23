import test from 'node:test';
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {spawnSync} from 'node:child_process';
import {mkdtemp,mkdir,writeFile,rm,symlink,rename,readFile} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {missingChunks,storeChunk} from '../dist/file_transfer.js';

test('resume scan pins stage and rejects unsafe chunks',async()=>{
  const root=await mkdtemp(join(tmpdir(),'googly23-scan-'));
  const stage=join(root,'stage');
  const data=Buffer.from('verified chunk');
  const digest=createHash('sha256').update(data).digest('hex');
  const manifest={version:1,entries:[{kind:'file',path:'x',size:data.length,sha256:digest,chunks:[digest]}]};
  const missing=[{path:'x',ranges:[[0,1]]}];
  try{
    await mkdir(stage);
    const chunk=join(stage,'0-0');
    await writeFile(chunk,data);
    assert.deepEqual(await missingChunks(stage,manifest),[]);
    const outside=join(root,'outside');
    await writeFile(outside,data);
    await rm(chunk);
    await symlink(outside,chunk);
    assert.deepEqual(await missingChunks(stage,manifest),missing);
    assert.deepEqual(await readFile(outside),data);
    await writeFile(chunk,Buffer.concat([data,Buffer.from('extra')]));
    assert.deepEqual(await missingChunks(stage,manifest),missing);
    assert.equal(spawnSync('mkfifo',[chunk]).status,0);
    assert.deepEqual(await missingChunks(stage,manifest),missing);
    await mkdir(chunk);
    await assert.rejects(missingChunks(stage,manifest),{code:'INTEGRITY_FAILED'});
    await rm(chunk,{recursive:true});
    await rename(stage,join(root,'old-stage'));
    await symlink(join(root,'old-stage'),stage,'dir');
    await assert.rejects(missingChunks(stage,manifest),{code:'INTEGRITY_FAILED'});
  }finally{await rm(root,{recursive:true,force:true});}
});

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
    await rm(join(stage,'0-0'));
    assert.equal(spawnSync('mkfifo',[join(stage,'0-0')]).status,0);
    await assert.rejects(storeChunk(stage,manifest,'x',0,data,digest),{code:'INTEGRITY_FAILED'});
    await rm(join(stage,'0-0'));
    await rename(stage,join(root,'old-stage'));
    await symlink(join(root,'old-stage'),stage,'dir');
    await assert.rejects(storeChunk(stage,manifest,'x',0,data,digest),{code:'INTEGRITY_FAILED'});
    assert.deepEqual(await readFile(outside),data);
  }finally{await rm(root,{recursive:true,force:true});}
});
