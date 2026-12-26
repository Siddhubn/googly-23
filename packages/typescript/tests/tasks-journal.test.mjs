import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, readFileSync, rmSync, statSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { randomUUID } from 'node:crypto';
import { Tasks } from '../dist/tasks.js';

function fakeMesh(){return {handlers:new Map(),remote:null,caller:'owner',denied:new Set(),registerRpc(name,handler){this.handlers.set(name,handler);},
  advertise(){},allowed(_peer,grant){return !this.denied.has(grant);},invoke(_peer,method,value){return this.remote.handlers.get(method)(this.caller,value);}};}
const schema={type:'object',properties:{text:{type:'string'}},required:['text']};

test('shared task retry generation vectors',async()=>{
  const vectors=JSON.parse(readFileSync(new URL('../../../protocol/test-vectors/tasks.json',import.meta.url)));
  const mesh=fakeMesh(),tasks=new Tasks(mesh);
  tasks.registerWorker(vectors.type,async payload=>payload,schema,schema,{idempotent:true});
  const attempts=[];
  for(const [generation,attempt_id] of vectors.attempt_ids.entries()){
    const ids={task_id:vectors.task_id,attempt_id,generation:vectors.generations[generation]};
    const offer={...ids,type:vectors.type,payload:vectors.payload,deadline_ms:10000,lease_ms:10000,
      idempotency_key:vectors.idempotency_key};
    assert.deepEqual(await mesh.handlers.get('googly-23.tasks.offer')('owner',offer),{accepted:true});
    attempts.push(ids);
    if(generation)await assert.rejects(mesh.handlers.get('googly-23.tasks.snapshot')('owner',attempts.at(-2)),e=>e.code==='NOT_FOUND');
    await mesh.handlers.get('googly-23.tasks.cancel')('owner',{...ids,reason:'advance vector'});
  }
  const last={task_id:vectors.task_id,attempt_id:vectors.attempt_ids.at(-1),generation:3,type:vectors.type,
    payload:vectors.payload,deadline_ms:10000,lease_ms:10000,idempotency_key:vectors.idempotency_key};
  await assert.rejects(mesh.handlers.get('googly-23.tasks.offer')('owner',last),e=>e.code==='INVALID_ARGUMENT');
});

test('explicit idempotent retry fences old attempts across journal restart',async()=>{
  const root=mkdtempSync(join(tmpdir(),'googly23-retry-'));
  try{
    const workerPath=join(root,'worker.json'),ownerPath=join(root,'owner.json');
    const workerMesh=fakeMesh(),worker=new Tasks(workerMesh,workerPath);
    let calls=0;
    const retryable=async payload=>{calls++;if(calls<3)throw Error('test failure');return payload;};
    worker.registerWorker('demo.retry',retryable,schema,schema,{idempotent:true});
    const ownerMesh=fakeMesh();ownerMesh.remote=workerMesh;
    const owner=new Tasks(ownerMesh,ownerPath);
    const first=await owner.submit('worker','demo.retry',{text:'same'});
    assert.equal((await first.wait()).state,'FAILED');
    while(worker.records.get(first.ids.task_id).runningDone===false)await new Promise(resolve=>setTimeout(resolve,5));
    await assert.rejects(owner.retry(first.ids.task_id,{text:'changed'}),e=>e.code==='CONFLICT');
    const second=await owner.retry(first.ids.task_id,{text:'same'});
    assert.equal(second.ids.generation,1);
    assert.notEqual(second.ids.attempt_id,first.ids.attempt_id);
    await assert.rejects(first.status(),e=>e.code==='CONFLICT');
    await assert.rejects(workerMesh.handlers.get('googly-23.tasks.snapshot')('owner',first.ids),e=>e.code==='NOT_FOUND');
    await assert.rejects(ownerMesh.handlers.get('googly-23.tasks.complete')('worker',
      {...first.ids,state:'COMPLETED',result:{text:'stale'}}),e=>e.code==='NOT_FOUND');
    assert.equal((await second.wait()).state,'FAILED');
    while(worker.records.get(first.ids.task_id).runningDone===false)await new Promise(resolve=>setTimeout(resolve,5));
    const restoredWorkerMesh=fakeMesh(),restoredWorker=new Tasks(restoredWorkerMesh,workerPath);
    restoredWorker.registerWorker('demo.retry',retryable,schema,schema,{idempotent:true});
    const restoredOwnerMesh=fakeMesh();restoredOwnerMesh.remote=restoredWorkerMesh;
    const restoredOwner=new Tasks(restoredOwnerMesh,ownerPath);
    const third=await restoredOwner.retry(first.ids.task_id,{text:'same'});
    assert.equal(third.ids.generation,2);
    assert.deepEqual((await third.wait()).result,{text:'same'});
    await assert.rejects(restoredOwner.retry(first.ids.task_id,{text:'same'}),e=>e.code==='CONFLICT');
    assert.equal(calls,3);
  }finally{rmSync(root,{recursive:true,force:true});}
});

test('retry rejects a non-idempotent worker',async()=>{
  const workerMesh=fakeMesh(),worker=new Tasks(workerMesh);
  worker.registerWorker('demo.unsafe',async()=>{throw Error('failed');},schema,schema);
  const ownerMesh=fakeMesh();ownerMesh.remote=workerMesh;
  const owner=new Tasks(ownerMesh);
  const first=await owner.submit('worker','demo.unsafe',{text:'same'});
  assert.equal((await first.wait()).state,'FAILED');
  while(worker.records.get(first.ids.task_id).runningDone===false)await new Promise(resolve=>setTimeout(resolve,5));
  await assert.rejects(owner.retry(first.ids.task_id,{text:'same'}),e=>e.code==='CONFLICT');
  assert.equal(worker.records.get(first.ids.task_id).generation,0);
  assert.equal(owner.ownerStatus(first.ids.task_id).generation,0);
});

test('corrupt retry metadata in owner journal is rejected',()=>{
  const root=mkdtempSync(join(tmpdir(),'googly23-bad-retry-'));
  try{
    const path=join(root,'owner.json');
    writeFileSync(path,JSON.stringify({version:2,records:[],owners:[{task_id:randomUUID(),
      attempt_id:randomUUID(),generation:1,peer:'worker',type:'demo.retry',state:'FAILED',
      updated:1000,digest:'not-a-digest',idempotency_key:'same'}]}));
    assert.throws(()=>new Tasks(fakeMesh(),path),e=>e.code==='INVALID_ARGUMENT');
  }finally{rmSync(root,{recursive:true,force:true});}
});

test('owner reconciles terminal result after both journals restart without replay',async()=>{
  const root=mkdtempSync(join(tmpdir(),'googly23-reconcile-'));
  try{
    const workerPath=join(root,'worker.json'),ownerPath=join(root,'owner.json');
    const workerMesh=fakeMesh(),worker=new Tasks(workerMesh,workerPath);
    let calls=0;
    worker.registerWorker('demo.echo',async payload=>{calls++;return payload;},schema,schema);
    const ownerMesh=fakeMesh();ownerMesh.remote=workerMesh;
    const owner=new Tasks(ownerMesh,ownerPath);
    const handle=await owner.submit('worker','demo.echo',{text:'recovered'});
    const status=workerMesh.handlers.get('googly-23.tasks.status');
    while((await status('owner',handle.ids)).state==='RUNNING')await new Promise(resolve=>setTimeout(resolve,5));
    const restoredWorkerMesh=fakeMesh();new Tasks(restoredWorkerMesh,workerPath);
    const restoredOwnerMesh=fakeMesh();restoredOwnerMesh.remote=restoredWorkerMesh;
    const restored=new Tasks(restoredOwnerMesh,ownerPath);
    assert.equal(restored.ownerStatus(handle.ids.task_id).error,'RECOVERY_UNCERTAIN');
    restoredWorkerMesh.denied.add('tasks.status:demo.echo');
    await assert.rejects(restored.reconcile(handle.ids.task_id),e=>e.code==='FORBIDDEN');
    restoredWorkerMesh.denied.clear();
    const snapshot=restoredWorkerMesh.handlers.get('googly-23.tasks.snapshot');
    restoredWorkerMesh.handlers.set('googly-23.tasks.snapshot',()=>({state:'COMPLETED',progress:2}));
    await assert.rejects(restored.reconcile(handle.ids.task_id),e=>e.code==='INVALID_FRAME');
    assert.equal(restored.ownerStatus(handle.ids.task_id).error,'RECOVERY_UNCERTAIN');
    restoredWorkerMesh.handlers.set('googly-23.tasks.snapshot',snapshot);
    assert.deepEqual((await restored.reconcile(handle.ids.task_id)).result,{text:'recovered'});
    assert.equal(calls,1);
    restoredOwnerMesh.remote=null;
    assert.equal((await restored.reconcile(handle.ids.task_id)).state,'COMPLETED');
  }finally{rmSync(root,{recursive:true,force:true});}
});

test('reconcile reads running state without renewing lease',async()=>{
  const root=mkdtempSync(join(tmpdir(),'googly23-reconcile-running-'));
  try{
    const workerMesh=fakeMesh(),worker=new Tasks(workerMesh);
    worker.registerWorker('demo.slow',async payload=>{await new Promise(resolve=>setTimeout(resolve,250));return payload;},schema,schema);
    const ownerMesh=fakeMesh();ownerMesh.remote=workerMesh;
    const path=join(root,'owner.json'),owner=new Tasks(ownerMesh,path);
    const handle=await owner.submit('worker','demo.slow',{text:'unsafe'},{deadlineMs:500,leaseMs:80});
    const restored=new Tasks(ownerMesh,path);
    const before=worker.records.get(handle.ids.task_id).leaseExpires;
    assert.equal((await restored.reconcile(handle.ids.task_id)).error,'RECOVERY_UNCERTAIN');
    assert.equal(worker.records.get(handle.ids.task_id).leaseExpires,before);
    await new Promise(resolve=>setTimeout(resolve,150));
    assert.equal((await restored.reconcile(handle.ids.task_id)).state,'EXPIRED');
  }finally{rmSync(root,{recursive:true,force:true});}
});

test('cancel acknowledgement after completion preserves owner result',async()=>{
  const workerMesh=fakeMesh(),ownerMesh=fakeMesh();ownerMesh.remote=workerMesh;
  const worker=new Tasks(workerMesh),owner=new Tasks(ownerMesh);
  worker.registerWorker('demo.echo',async payload=>payload,schema,schema);
  const handle=await owner.submit('worker','demo.echo',{text:'already done'});
  const status=workerMesh.handlers.get('googly-23.tasks.status');
  while((await status('owner',handle.ids)).state==='RUNNING')await new Promise(resolve=>setTimeout(resolve,5));
  assert.equal(owner.ownerStatus(handle.ids.task_id).state,'RUNNING');
  assert.deepEqual(await handle.cancel(),{accepted:true});
  assert.equal(owner.ownerStatus(handle.ids.task_id).state,'COMPLETED');
  assert.deepEqual(owner.ownerStatus(handle.ids.task_id).result,{text:'already done'});
});

test('heartbeat renews a short lease and reports progress',async()=>{
  const workerMesh=fakeMesh(),ownerMesh=fakeMesh();
  workerMesh.remote=ownerMesh;workerMesh.caller='worker';ownerMesh.remote=workerMesh;
  const worker=new Tasks(workerMesh),owner=new Tasks(ownerMesh);
  worker.registerWorker('demo.slow',async(payload,context)=>{
    context.reportProgress(.5);
    await new Promise(resolve=>setTimeout(resolve,650));
    return payload;
  },schema,schema);
  const handle=await owner.submit('worker','demo.slow',{text:'renewed'},{deadlineMs:1500,leaseMs:300});
  await new Promise(resolve=>setTimeout(resolve,420));
  assert.equal(owner.ownerStatus(handle.ids.task_id).progress,.5);
  const expires=Date.now()+1000;
  while(owner.ownerStatus(handle.ids.task_id).state!=='COMPLETED'&&Date.now()<expires)
    await new Promise(resolve=>setTimeout(resolve,10));
  assert.equal(owner.ownerStatus(handle.ids.task_id).state,'COMPLETED');
  const heartbeat=ownerMesh.handlers.get('googly-23.tasks.heartbeat');
  assert.deepEqual(await heartbeat('worker',{...handle.ids,progress:.8}),{renewed:false});
  await assert.rejects(heartbeat('worker',{...handle.ids,attempt_id:randomUUID(),progress:.8}),e=>e.code==='NOT_FOUND');
  ownerMesh.denied.add('tasks.callback:demo.slow');
  await assert.rejects(heartbeat('worker',{...handle.ids,progress:.8}),e=>e.code==='FORBIDDEN');
});

test('completion callback binds worker, attempt and scoped grant',async()=>{
  const workerMesh=fakeMesh(),ownerMesh=fakeMesh();
  workerMesh.remote=ownerMesh;workerMesh.caller='worker';ownerMesh.remote=workerMesh;
  const worker=new Tasks(workerMesh),owner=new Tasks(ownerMesh);
  worker.registerWorker('demo.echo',async payload=>payload,schema,schema);
  const handle=await owner.submit('worker','demo.echo',{text:'callback'});
  const expires=Date.now()+2000;
  while(owner.ownerStatus(handle.ids.task_id).state!=='COMPLETED'&&Date.now()<expires)
    await new Promise(resolve=>setTimeout(resolve,5));
  assert.deepEqual(owner.ownerStatus(handle.ids.task_id).result,{text:'callback'});
  const callback={...handle.ids,state:'COMPLETED',result:{text:'callback'},progress:1};
  const complete=ownerMesh.handlers.get('googly-23.tasks.complete');
  assert.deepEqual(await complete('worker',callback),{accepted:true});
  assert.deepEqual(await complete('worker',{...callback,result:{text:'changed'}}),{accepted:false});
  await assert.rejects(complete('worker',{...callback,attempt_id:randomUUID()}),e=>e.code==='NOT_FOUND');
  const premature={...callback,task_id:randomUUID(),attempt_id:randomUUID()};
  owner.ownerRecords.set(premature.task_id,{...premature,peer:'worker',type:'demo.echo',state:'CREATED',updated:0});
  await assert.rejects(complete('worker',premature),e=>e.code==='CONFLICT');
  ownerMesh.denied.add('tasks.callback:demo.echo');
  await assert.rejects(complete('worker',callback),e=>e.code==='FORBIDDEN');
});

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
