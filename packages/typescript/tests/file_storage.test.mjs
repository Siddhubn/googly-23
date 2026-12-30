import test from 'node:test';
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {spawnSync} from 'node:child_process';
import {renameSync,symlinkSync,unlinkSync} from 'node:fs';
import {mkdtemp,mkdir,writeFile,rm,symlink,rename,readFile} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {commit,missingChunks,storeChunk} from '../dist/file_transfer.js';

test('commit rejects intermediate directory symlink',async()=>{
  const root=await mkdtemp(join(tmpdir(),'googly23-parent-'));
  const stage=join(root,'stage');
  const data=Buffer.from('verified chunk');
  const digest=createHash('sha256').update(data).digest('hex');
  try{
    await mkdir(stage);
    await writeFile(join(stage,'1-0'),data);
    const outside=join(root,'outside');
    await mkdir(outside);
    let passes=0;
    const entries=[{kind:'dir',path:'sub'},
      {kind:'file',path:'sub/x',size:data.length,sha256:digest,chunks:[digest]}];
    const manifest={version:1,entries:{entries(){
      passes++;
      return (function*(){
        yield [0,entries[0]];
        if(passes===2){renameSync(join(stage,'output','sub'),join(stage,'displaced-sub'));symlinkSync(outside,join(stage,'output','sub'),'dir');}
        yield [1,entries[1]];
      })();
    }}};
    await assert.rejects(commit(root,stage,manifest,'transfer'),{code:'INTEGRITY_FAILED'});
    await assert.rejects(readFile(join(outside,'x')),{code:'ENOENT'});
  }finally{await rm(root,{recursive:true,force:true});}
});

test('commit builds nested directory',async()=>{
  const root=await mkdtemp(join(tmpdir(),'googly23-nested-'));
  const stage=join(root,'stage');
  const data=Buffer.from('verified chunk');
  const digest=createHash('sha256').update(data).digest('hex');
  const manifest={version:1,entries:[{kind:'dir',path:'sub'},
    {kind:'file',path:'sub/x',size:data.length,sha256:digest,chunks:[digest]}]};
  try{
    await mkdir(stage);
    await writeFile(join(stage,'1-0'),data);
    await commit(root,stage,manifest,'transfer');
    assert.deepEqual(await readFile(join(root,'transfer','sub','x')),data);
  }finally{await rm(root,{recursive:true,force:true});}
});

test('commit rejects output directory swap',async()=>{
  const root=await mkdtemp(join(tmpdir(),'googly23-output-'));
  const stage=join(root,'stage');
  const data=Buffer.from('verified chunk');
  const digest=createHash('sha256').update(data).digest('hex');
  try{
    await mkdir(stage);
    await writeFile(join(stage,'0-0'),data);
    const outside=join(root,'outside');
    await mkdir(outside);
    let reads=0;
    const entry={kind:'file',path:'sub/x',size:data.length,sha256:digest,chunks:[digest]};
    const manifest={version:1,get entries(){
      reads++;
      if(reads===2){renameSync(join(stage,'output'),join(stage,'displaced'));symlinkSync(outside,join(stage,'output'),'dir');}
      return [entry];
    }};
    await assert.rejects(commit(root,stage,manifest,'transfer'),{code:'INTEGRITY_FAILED'});
    await assert.rejects(readFile(join(outside,'sub','x')),{code:'ENOENT'});
    await assert.rejects(readFile(join(root,'transfer','sub','x')),{code:'ENOENT'});
  }finally{await rm(root,{recursive:true,force:true});}
});

test('commit rejects chunk swapped after resume scan',async()=>{
  const root=await mkdtemp(join(tmpdir(),'googly23-commit-'));
  const stage=join(root,'stage');
  const data=Buffer.from('verified chunk');
  const digest=createHash('sha256').update(data).digest('hex');
  try{
    await mkdir(stage);
    const chunk=join(stage,'0-0');
    await writeFile(chunk,data);
    const outside=join(root,'outside');
    await writeFile(outside,data);
    let reads=0;
    const entry={kind:'file',path:'x',size:data.length,sha256:digest,chunks:[digest]};
    const manifest={version:1,get entries(){
      reads++;
      if(reads===2){unlinkSync(chunk);symlinkSync(outside,chunk);}
      return [entry];
    }};
    await assert.rejects(commit(root,stage,manifest,'transfer'),{code:'INTEGRITY_FAILED'});
    assert.deepEqual(await readFile(outside),data);
    await assert.rejects(readFile(join(root,'transfer','x')),{code:'ENOENT'});
  }finally{await rm(root,{recursive:true,force:true});}
});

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
