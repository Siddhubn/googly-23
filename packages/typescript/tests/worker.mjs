import { Mesh } from '../dist/index.js';
import readline from 'node:readline';
const mesh=await Mesh.create({directory:process.argv[2]});
mesh.onRequest(async (_peer,v)=>v);
mesh.registerRpc('test.echo',async (_peer,v)=>v);
await mesh.start();
console.log(JSON.stringify({id:mesh.id,port:mesh.port,invite:mesh.exportInvitation()}));
for await (const line of readline.createInterface({input:process.stdin})) {
  try {
    const c=JSON.parse(line); let result;
    if(c.op==='pair') result=await mesh.pair(c.invite,{verifiedFingerprint:c.invite.cert_sha256,grants:c.grants});
    else if(c.op==='send') result=await mesh.send(c.peer,c.value,c.endpoint);
    else if(c.op==='broadcast') result=await mesh.broadcast(c.value,c.peers,{endpoints:c.endpoints});
    else if(c.op==='binary') {const v=await mesh.request(c.peer,Buffer.from(c.value,'base64'),c.endpoint);result=Buffer.from(v).toString('base64');}
    else if(c.op==='request') result=await mesh.request(c.peer,c.value,c.endpoint);
    else if(c.op==='capabilities') result=await mesh.capabilities(c.peer,c.endpoint);
    else if(c.op==='invoke') result=await mesh.invoke(c.peer,c.method,c.value,c.endpoint);
    else if(c.op==='receive') result=mesh.receive()??null;
    else if(c.op==='revoke') {await mesh.revoke(c.peer); result=true;}
    else if(c.op==='close') {await mesh.close(); console.log('true');break;}
    console.log(JSON.stringify(result??null));
  } catch(e) {console.log(JSON.stringify({error:e.code??e.message}));}
}
await mesh.close();
