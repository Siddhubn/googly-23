#!/usr/bin/env node
import { Mesh } from "./index.js";
import { readFile } from "node:fs/promises";
import { homedir } from "node:os";
import { join } from "node:path";

async function main(){
  const args=process.argv.slice(2);
  let directory=process.env.GOOGLY_23_PROFILE??join(homedir(),".local/share/googly-23/default");
  if(args[0]==="--profile"){args.shift();directory=args.shift()??"";}
  const cmd=args.shift();
  if(!cmd || cmd==="--help"){
    console.log("googly-23 [--profile directory] init|invite|doctor|pair file fingerprint [grants...]|grant peer [actions...]|revoke peer|serve [port]|send peer host port text");return;
  }
  if(!directory) throw Error("profile required");
  const mesh=await Mesh.create({directory});
  if(cmd==="init" || cmd==="invite") console.log(JSON.stringify(mesh.exportInvitation()));
  else if(cmd==="doctor") console.log(JSON.stringify({peer_id:mesh.id,protocol:1,telemetry:false}));
  else if(cmd==="pair"){
    const [file,fp,...grants]=args; if(!file || !fp) throw Error("file and verified fingerprint required");
    console.log(await mesh.pair(JSON.parse(await readFile(file,"utf8")),{verifiedFingerprint:fp,grants}));
  } else if(cmd==="grant"){const [peer,...grants]=args; await mesh.grant(peer,grants);}
  else if(cmd==="revoke") await mesh.revoke(args[0]);
  else if(cmd==="send"){
    const [peer,host,port,text]=args;
    console.log(JSON.stringify(await mesh.send(peer,text,{host,port:Number(port)})));
  } else if(cmd==="serve"){
    mesh.port=Number(args[0]??0); await mesh.start();
    console.log(JSON.stringify({peer_id:mesh.id,host:mesh.host,port:mesh.port}));
    const interval=setInterval(()=>{let msg;while((msg=mesh.receive())) console.log(JSON.stringify({received_from:msg.peer}));},100);
    const stop=()=>{clearInterval(interval);void mesh.close();};
    process.once("SIGINT",stop);process.once("SIGTERM",stop);
  } else throw Error("unknown command");
}
main().catch(()=>{console.error("Command failed. Check arguments and profile permissions.");process.exitCode=1;});
