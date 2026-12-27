import { Mesh } from '../dist/index.js';
import { LocalAI } from '../dist/ai.js';
import { Tasks } from '../dist/tasks.js';
import { Agents } from '../dist/agents.js';
import readline from 'node:readline';
const testHost=process.env.GOOGLY23_TEST_HOST;
const mesh=await Mesh.create({directory:process.argv[2],host:testHost??'127.0.0.1',
  port:Number(process.env.GOOGLY23_TEST_PORT??0),lan:!!testHost});
mesh.onRequest(async (_peer,v,context)=>{
  if(v?.slow)return new Promise(resolve=>{
    const timer=setTimeout(()=>resolve('late'),1000);
    context.signal.addEventListener('abort',()=>{clearTimeout(timer);resolve('cancelled');},{once:true});
  });
  return v;
});
mesh.registerRpc('test.echo',async (_peer,v)=>v);
mesh.registerRpc('test.slow',async (_peer,_v,context)=>new Promise(resolve=>{
  const timer=setTimeout(()=>resolve('late'),_v?.hold?2500:1000);
  context.signal.addEventListener('abort',()=>{clearTimeout(timer);resolve('cancelled');},{once:true});
}));
mesh.registerRpcStream('test.stream',async function*(_peer,value){
  for(let i=0;i<value.count;i++)yield value.vary?{index:i,text:'x'.repeat(i*500)}:{index:i};
});
const ai=new LocalAI(mesh);
ai.registerProvider('local.echo',{
  models:[{id:'echo.v1',modalities:['text'],streaming:true}],
  generate:async(_model,messages)=>({text:messages.at(-1).content,finish_reason:'stop'}),
  generateStream:async function*(_model,messages){for(const word of messages.at(-1).content.split(' '))yield {delta:word};}
});
ai.registerEmbeddingProvider('local.embed',{
  models:[{id:'embed.v1',modalities:['embedding'],streaming:false}],
  embed:async(model,texts)=>({model_id:model,vectors:texts.map(text=>[text.length,text.split(' ').length])})
});
const tasks=new Tasks(mesh);
let retryCalls=0;
tasks.registerWorker('demo.retry',async payload=>{
  retryCalls++;
  if(retryCalls===1)throw Error('test attempt failure');
  return payload;
},{type:'object',properties:{text:{type:'string'}},required:['text']},
{type:'object',properties:{text:{type:'string'}},required:['text']},{idempotent:true});
const agents=new Agents(mesh,tasks);
const inputSchema={type:'object',properties:{text:{type:'string',maxLength:1024}},required:['text'],additionalProperties:false};
agents.registerAgent({agent_id:'echo-agent',name:'Echo Agent',description:'Returns approved text',version:'1',
  task_types:[{name:'demo.echo',input_schema:inputSchema,output_schema:inputSchema,streaming:false},
    {name:'demo.slow',input_schema:inputSchema,output_schema:inputSchema,streaming:false}],available:true,slots:1},
  {'demo.echo':async(payload,context)=>{context.reportProgress(.5);return payload;},
    'demo.slow':async(payload,context)=>{
      await new Promise(resolve=>{
        const timer=setTimeout(resolve,2000);
        context.signal.addEventListener('abort',()=>{clearTimeout(timer);resolve();},{once:true});
      });
      return payload;
    }});
await mesh.start();
const messages=mesh.messages();
const subscriptions=new Map();
const maintained=new Map();
const maintainedEvents=[];
const streams=new Map();
const taskHandles=new Map();
const fileHandles=new Map();
console.log(JSON.stringify({id:mesh.id,port:mesh.port,invite:mesh.exportInvitation()}));
for await (const line of readline.createInterface({input:process.stdin})) {
  try {
    const c=JSON.parse(line); let result;
    if(c.op==='pair') result=await mesh.pair(c.invite,{verifiedFingerprint:c.invite.cert_sha256,grants:c.grants});
    else if(c.op==='connect') {await mesh.connect(c.peer,c.endpoint);result=true;}
    else if(c.op==='connectMany') {const all=await Promise.all(Array.from({length:8},()=>mesh.connect(c.peer,c.endpoint)));result=all.every(session=>session===all[0]);}
    else if(c.op==='disconnect') {await mesh.sessions.get(c.peer)?.close();result=true;}
    else if(c.op==='reconnect') {await mesh.reconnect(c.peer,c.endpoint,c.timeoutMs??10000);result=true;}
    else if(c.op==='maintain') {maintained.set(c.peer,mesh.maintain(c.peer,{topics:c.topics,onEvent:event=>maintainedEvents.push(event),endpoint:c.endpoint}));result=true;}
    else if(c.op==='maintainReady') {await maintained.get(c.peer).waitReady(c.timeoutMs??10000);result=true;}
    else if(c.op==='maintainedEvents') result=maintainedEvents.splice(0);
    else if(c.op==='maintainClose') {await maintained.get(c.peer).close();maintained.delete(c.peer);result=true;}
    else if(c.op==='ping') {await mesh.sessions.get(c.peer).ping();result=true;}
    else if(c.op==='sessionCount') result=mesh.inboundSessions.size;
    else if(c.op==='socketCount') result=mesh.sockets.size;
    else if(c.op==='discover') result=await mesh.discover({timeoutMs:c.timeoutMs??1000});
    else if(c.op==='grant') {await mesh.grant(c.peer,c.grants);result=true;}
    else if(c.op==='configureInbox') {await mesh.configureInbox(c.name,c.root,()=>true);result=true;}
    else if(c.op==='sendFile') result=await mesh.sendFile(c.peer,c.root,c.inbox,c.endpoint,c.transferId);
    else if(c.op==='startFile') {fileHandles.set(c.key,mesh.startFileTransfer(c.peer,c.root,c.inbox,c.endpoint,c.transferId));result=true;}
    else if(c.op==='fileProgress') result=fileHandles.get(c.key).progress();
    else if(c.op==='fileWait') result=await fileHandles.get(c.key).wait();
    else if(c.op==='fileCancel') {await fileHandles.get(c.key).cancel();result=true;}
    else if(c.op==='send') result=await mesh.send(c.peer,c.value,c.endpoint);
    else if(c.op==='sendDetailed') {
      try {result=await mesh.send(c.peer,c.value,c.endpoint);}
      catch(error) {result={code:error.code,retryable:error.retryable,requestId:error.requestId};}
    }
    else if(c.op==='broadcast') result=await mesh.broadcast(c.value,c.peers,{endpoints:c.endpoints});
    else if(c.op==='binary') {const v=await mesh.request(c.peer,Buffer.from(c.value,'base64'),c.endpoint);result=Buffer.from(v).toString('base64');}
    else if(c.op==='request') result=await mesh.request(c.peer,c.value,c.endpoint);
    else if(c.op==='capabilities') result=await mesh.capabilities(c.peer,c.endpoint,c.filter);
    else if(c.op==='advertise') {mesh.advertise(c.capability);result=true;}
    else if(c.op==='invoke') result=await mesh.invoke(c.peer,c.method,c.value,c.endpoint);
    else if(c.op==='invokeMany') result=await Promise.all(c.items.map(item=>mesh.invoke(c.peer,item.method,item.value,c.endpoint)));
    else if(c.op==='streamOpen') {streams.set(c.key,await mesh.invokeStream(c.peer,'test.stream',c.value,c.endpoint));result=true;}
    else if(c.op==='streamNext') result=await streams.get(c.key).next();
    else if(c.op==='streamClose') {await streams.get(c.key).close();streams.delete(c.key);result=true;}
    else if(c.op==='aiModels') result=await ai.discoverModels(c.peer,c.endpoint);
    else if(c.op==='aiGenerate') result=await ai.generate(c.peer,c.provider,c.model,c.messages,{},c.endpoint);
    else if(c.op==='aiEmbed') result=await ai.embed(c.peer,c.provider,c.model,c.texts,c.endpoint);
    else if(c.op==='aiStreamOpen') {streams.set(c.key,await ai.generateStream(c.peer,c.provider,c.model,c.messages,{},c.endpoint));result=true;}
    else if(c.op==='agentList') result=await agents.list(c.peer,c.endpoint);
    else if(c.op==='delegate') {taskHandles.set(c.key,await agents.delegate(c.peer,c.type??'demo.echo',c.payload,{endpoint:c.endpoint,deadlineMs:c.deadlineMs,leaseMs:c.leaseMs}));result=true;}
    else if(c.op==='taskWait') result=await taskHandles.get(c.key).wait();
    else if(c.op==='taskStatus') result=await taskHandles.get(c.key).status();
    else if(c.op==='taskIds') result=taskHandles.get(c.key).ids;
    else if(c.op==='taskSubmit') {taskHandles.set(c.key,await tasks.submit(c.peer,'demo.retry',c.payload,{endpoint:c.endpoint}));result=true;}
    else if(c.op==='taskRetry') {const old=taskHandles.get(c.key);taskHandles.set(c.key,
      await tasks.retry(old.ids.task_id,c.payload,{endpoint:c.endpoint}));result=taskHandles.get(c.key).ids;}
    else if(c.op==='taskSnapshot') result=tasks.ownerStatus(taskHandles.get(c.key).ids.task_id);
    else if(c.op==='taskCancel') result=await taskHandles.get(c.key).cancel();
    else if(c.op==='activeHandlers') result=mesh.activeHandlers;
    else if(c.op==='receive') result=mesh.receive()??null;
    else if(c.op==='nextMessage') result=(await messages.next()).value??null;
    else if(c.op==='subscribe') {const subscription=await mesh.subscribe(c.peer,c.topic,c.endpoint);subscriptions.set(c.peer+':'+c.topic,subscription);result=true;}
    else if(c.op==='eventNext') {const event=await subscriptions.get(c.peer+':'+c.topic).next();result=event.value??null;}
    else if(c.op==='unsubscribe') {await subscriptions.get(c.peer+':'+c.topic).close();subscriptions.delete(c.peer+':'+c.topic);result=true;}
    else if(c.op==='subscriptionCount') result=[...mesh.subscriptions.values()].reduce((count,group)=>count+group.size,0);
    else if(c.op==='publish') result=await mesh.publish(c.topic,c.value);
    else if(c.op==='revoke') {await mesh.revoke(c.peer); result=true;}
    else if(c.op==='block') {await mesh.block(c.peer); result=true;}
    else if(c.op==='close') {await mesh.close(); console.log('true');break;}
    console.log(JSON.stringify(result??null));
  } catch(e) {console.log(JSON.stringify({error:e.code??e.message}));}
}
await mesh.close();
