/** Run a local Node demo after building the TypeScript package.
 * From the repository root:
 *   npm --prefix packages/typescript ci
 *   npm --prefix packages/typescript run build
 *   node examples/quickstart.mjs
 */
import { mkdtemp, mkdir, writeFile, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import { pathToFileURL } from 'node:url';

const sdk = await import(pathToFileURL(resolve('packages/typescript/dist/index.js')));
const { Mesh, buildManifest, manifestDigest } = sdk;
const root = await mkdtemp(join(tmpdir(), 'googly-23-demo-'));
const grants=['message.receive','message.request','capability.list','rpc.invoke:demo.echo'];
const left=await Mesh.create({directory:join(root,'left')});
const right=await Mesh.create({directory:join(root,'right')});
try {
  await left.start(); await right.start();
  const leftInvitation=left.exportInvitation(), rightInvitation=right.exportInvitation();
  await left.pair(rightInvitation,{verifiedFingerprint:rightInvitation.cert_sha256,grants});
  await right.pair(leftInvitation,{verifiedFingerprint:leftInvitation.cert_sha256,grants});
  right.onRequest(async (_peer,value)=>value);
  right.registerRpc('demo.echo',async (_peer,value)=>value,{description:'Returns the supplied JSON value'});
  const endpoint={host:'127.0.0.1',port:right.port};
  console.log('1. Created two local P-256 peer identities');
  console.log('2. Exported public pairing invitations');
  console.log('3. Paired using full certificate fingerprints');
  console.log('4. Granted only message, request, capability-list, and demo.echo actions');
  console.log('5. Started a loopback TLS 1.3 mutually authenticated peer');
  const ack=await left.send(right.id,{hello:'from Node'},endpoint);
  console.log(`6. Sent JSON with acknowledgement: ${ack.status}`);
  const received=right.receive();
  console.log(`7. Received authenticated JSON: ${JSON.stringify(received.value)}`);
  const binary=Uint8Array.from({length:768},(_,i)=>i%256);
  const binaryAck=await left.send(right.id,binary,endpoint);
  const receivedBinary=right.receive();
  console.log(`8. Sent binary data: ${binary.length} bytes, ACK ${binaryAck.status}`);
  console.log(`9. Received binary payload length: ${receivedBinary.value.length} bytes`);
  const response=await left.request(right.id,{op:'ping'},endpoint);
  console.log(`10. Used request/reply: ${JSON.stringify(response)}`);
  const capabilities=await left.capabilities(right.id,endpoint);
  console.log(`11. Listed authenticated capabilities: ${capabilities.map(c=>c.name).join(', ')}`);
  const result=await left.invoke(right.id,'demo.echo',{value:23},endpoint);
  console.log(`12. Invoked a registered, permission-scoped RPC: ${JSON.stringify(result)}`);
  const share=join(root,'share'); await mkdir(share);
  await writeFile(join(share,'hello.txt'),'A local file manifest example.\n','utf8');
  const manifest=await buildManifest(share);
  console.log(`13. Built and hashed a safe local file manifest: ${manifestDigest(manifest)}`);
  console.log('Demo complete. The manifest API does not transfer files.');
} finally {
  await left.close(); await right.close(); await rm(root,{recursive:true,force:true});
}
