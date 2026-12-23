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
  let lan=false,host="127.0.0.1",servePort=0,discoveryTimeout=1000,trustedOnly=false;
  if(cmd==="serve"||cmd==="discover"){
    for(let i=args.length-1;i>=0;i--){
      if(args[i]==="--lan"){lan=true;args.splice(i,1);}
      else if(args[i]==="--bind"){host=args[i+1]??"";args.splice(i,2);}
      else if(args[i]==="--port"){servePort=Number(args[i+1]);args.splice(i,2);}
      else if(args[i]==="--timeout-ms"){discoveryTimeout=Number(args[i+1]);args.splice(i,2);}
      else if(args[i]==="--trusted-only"){trustedOnly=true;args.splice(i,1);}
    }
    if(cmd==="serve" && args.length)servePort=Number(args.shift());
  }
  if(!cmd || cmd==="--help"){
    console.log("googly-23 [--profile directory] init|invite|doctor|pair file fingerprint [grants...]|grant peer [actions...]|revoke peer|block peer|untrust peer|serve [--lan --bind private-ip --port n]|discover [--lan --bind private-ip]|send peer host port text");return;
  }
  if(!directory) throw Error("profile required");
  const mesh=await Mesh.create({directory,lan,host});
  if(cmd==="init" || cmd==="invite") console.log(JSON.stringify(mesh.exportInvitation()));
  else if(cmd==="doctor") console.log(JSON.stringify({peer_id:mesh.id,protocol:1,telemetry:false}));
  else if(cmd==="pair"){
    const [file,fp,...grants]=args; if(!file || !fp) throw Error("file and verified fingerprint required");
    console.log(await mesh.pair(JSON.parse(await readFile(file,"utf8")),{verifiedFingerprint:fp,grants}));
  } else if(cmd==="grant"){const [peer,...grants]=args; await mesh.grant(peer,grants);}
  else if(cmd==="revoke") await mesh.revoke(args[0]);
  else if(cmd==="block") await mesh.block(args[0]);
  else if(cmd==="untrust") await mesh.untrust(args[0]);
  else if(cmd==="send"){
    const [peer,host,port,text]=args;
    console.log(JSON.stringify(await mesh.send(peer,text,{host,port:Number(port)})));
  } else if(cmd==="discover"){
    await mesh.start();
    try {console.log(JSON.stringify(await mesh.discover({timeoutMs:discoveryTimeout,trustedOnly})));}
    finally {await mesh.close();}
  } else if(cmd==="serve"){
    mesh.port=Number(args[0]??0); await mesh.start();
    console.log(JSON.stringify({peer_id:mesh.id,host:mesh.host,port:mesh.port}));
    const interval=setInterval(()=>{let msg;while((msg=mesh.receive())) console.log(JSON.stringify({received_from:msg.peer}));},100);
    const stop=()=>{clearInterval(interval);void mesh.close();};
    process.once("SIGINT",stop);process.once("SIGTERM",stop);
  } else throw Error("unknown command");
}
main().catch(()=>{console.error("Command failed. Check arguments and profile permissions.");process.exitCode=1;});
