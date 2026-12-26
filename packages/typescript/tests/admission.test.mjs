import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtemp,rm} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {connect} from 'node:net';
import {Mesh} from '../dist/index.js';

test('TCP admission caps unauthenticated slow handshakes',async()=>{
  const root=await mkdtemp(join(tmpdir(),'googly23-admission-'));
  const mesh=await (await Mesh.create({directory:root})).start();
  const clients=[];
  try{
    await Promise.all(Array.from({length:40},()=>new Promise(resolve=>{
      const socket=connect({host:'127.0.0.1',port:mesh.port});
      clients.push(socket);
      socket.on('error',()=>{});
      socket.once('connect',resolve);
      socket.once('error',resolve);
    })));
    await new Promise(resolve=>setTimeout(resolve,50));
    const count=await new Promise((resolve,reject)=>mesh.server.getConnections((error,total)=>error?reject(error):resolve(total)));
    assert.equal(mesh.server.maxConnections,32);
    assert.ok(count<=8,`server retained ${count} active handshakes`);
    assert.ok(count<clients.length,'all raw clients were admitted');
    for(const socket of clients)socket.destroy();
    await new Promise(resolve=>setTimeout(resolve,5600));
    const peer=await (await Mesh.create({directory:join(root,'peer')})).start();
    try{
      await mesh.pair(peer.exportInvitation(),{verifiedFingerprint:peer.exportInvitation().cert_sha256});
      await peer.pair(mesh.exportInvitation(),{verifiedFingerprint:mesh.exportInvitation().cert_sha256});
      await peer.connect(mesh.id,{host:'127.0.0.1',port:mesh.port});
    }finally{await peer.close();}
    const stalled=connect({host:'127.0.0.1',port:mesh.port});
    clients.push(stalled);
    stalled.on('error',()=>{});
    await new Promise(resolve=>stalled.once('connect',resolve));
    await new Promise(resolve=>setTimeout(resolve,50));
    await Promise.race([mesh.close(),new Promise((_,reject)=>setTimeout(()=>reject(new Error('close retained stalled handshake')),1000))]);
  }finally{
    for(const socket of clients)socket.destroy();
    await mesh.close();
    await rm(root,{recursive:true,force:true});
  }
});
