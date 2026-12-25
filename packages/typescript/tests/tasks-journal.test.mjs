import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, readFileSync, rmSync, statSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { randomUUID } from 'node:crypto';
import { Tasks } from '../dist/tasks.js';

function fakeMesh(){return {handlers:new Map(),remote:null,registerRpc(name,handler){this.handlers.set(name,handler);},
  advertise(){},allowed(){return true;},invoke(_peer,method,value){return this.remote.handlers.get(method)('owner',value);}};}
const schema={type:'object',properties:{text:{type:'string'}},required:['text']};

test('durable task result, idempotency and uncertain recovery',async()=>{
  const root=mkdtempSync(join(tmpdir(),'googly23-tasks-'));
  try{
    const path=join(root,'tasks.json'),tasks=new Tasks(fakeMesh(),path);
    let calls=0;
    const handler=async payload=>{calls++;return payload;};
    tasks.registerWorker('demo.echo',handler,schema,schema);
    const ids={task_id:randomUUID(),attempt_id:randomUUID(),generation:0};
    const offer={...ids,type:'demo.echo',payload:{text:'hello'},deadline_ms:10000,lease_ms:10000,idempotency_key:'same'};
    assert.deepEqual(await tasks.offer('peer',offer),{accepted:true});
    assert.equal(statSync(path).mode&0o777,0o600);
    assert.deepEqual(await tasks.start('peer',ids),{started:true});
    while((await tasks.status('peer',ids)).state==='RUNNING')await new Promise(r=>setTimeout(r,5));
    const restored=new Tasks(fakeMesh(),path);
    restored.registerWorker('demo.echo',handler,schema,schema);
    assert.deepEqual((await restored.status('peer',ids)).result,{text:'hello'});
    assert.deepEqual(await restored.offer('peer',offer),{accepted:true});
    assert.deepEqual(await restored.start('peer',ids),{started:true});
    assert.equal(calls,1);
    await assert.rejects(restored.offer('peer',{...offer,payload:{text:'changed'}}),e=>e.code==='CONFLICT');
    const second={...ids,task_id:randomUUID(),attempt_id:randomUUID()};
    const pending={...offer,...second,idempotency_key:'unsafe'};
    await restored.offer('peer',pending);
    const afterCrash=new Tasks(fakeMesh(),path);
    afterCrash.registerWorker('demo.echo',handler,schema,schema);
    assert.equal((await afterCrash.status('peer',second)).error,'RECOVERY_UNCERTAIN');
    assert.deepEqual(await afterCrash.offer('peer',pending),{accepted:false});
    assert.deepEqual(await afterCrash.start('peer',second),{started:false});
    assert.equal(JSON.parse(readFileSync(path)).version,2);
  }finally{rmSync(root,{recursive:true,force:true});}
});

test('lease loss fences results and status polling renews the lease',async()=>{
  const tasks=new Tasks(fakeMesh());
  tasks.registerWorker('demo.slow',async payload=>{await new Promise(r=>setTimeout(r,180));return payload;},schema,schema);
  async function start(){
    const ids={task_id:randomUUID(),attempt_id:randomUUID(),generation:0};
    await tasks.offer('peer',{...ids,type:'demo.slow',payload:{text:'done'},deadline_ms:500,lease_ms:40,idempotency_key:ids.task_id});
    await tasks.start('peer',ids);
    return ids;
  }
  const lost=await start();
  await new Promise(r=>setTimeout(r,100));
  assert.equal((await tasks.status('peer',lost)).error,'LEASE_EXPIRED');
  const renewed=await start();
  for(let i=0;i<7;i++){
    await new Promise(r=>setTimeout(r,25));
    await tasks.status('peer',renewed);
  }
  await new Promise(r=>setTimeout(r,30));
  assert.equal((await tasks.status('peer',renewed)).state,'COMPLETED');
});

test('owner results and uncertain attempts survive journal restart',async()=>{
  const root=mkdtempSync(join(tmpdir(),'googly23-owner-'));
  try{
    const workerMesh=fakeMesh(),worker=new Tasks(workerMesh);
    worker.registerWorker('demo.echo',async payload=>payload,schema,schema);
    const ownerMesh=fakeMesh();ownerMesh.remote=workerMesh;
    const path=join(root,'tasks.json'),owner=new Tasks(ownerMesh,path);
    const complete=await owner.submit('worker','demo.echo',{text:'complete'});
    assert.equal((await complete.wait()).state,'COMPLETED');
    const restored=new Tasks(fakeMesh(),path);
    assert.deepEqual(restored.ownerStatus(complete.ids.task_id).result,{text:'complete'});
    assert.throws(()=>owner.updateOwner(complete.ids.task_id,{state:'RUNNING',progress:2}),e=>e.code==='INVALID_FRAME');
    owner.updateOwner(complete.ids.task_id,{state:'RUNNING'});
    assert.deepEqual(owner.ownerStatus(complete.ids.task_id).result,{text:'complete'});
    const pending=await owner.submit('worker','demo.echo',{text:'uncertain'});
    const recovered=new Tasks(fakeMesh(),path);
    assert.equal(recovered.ownerStatus(pending.ids.task_id).error,'RECOVERY_UNCERTAIN');
  }finally{rmSync(root,{recursive:true,force:true});}
});
