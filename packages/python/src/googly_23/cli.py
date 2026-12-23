"""Local profile administration and foreground peer CLI."""
import argparse
import asyncio
import json
import os
from pathlib import Path
import sys
from .mesh import Mesh

def main():
    p = argparse.ArgumentParser(prog="googly-23")
    p.add_argument("--profile", default=os.environ.get("GOOGLY_23_PROFILE", str(Path.home()/".local/share/googly-23/default")),
                   help="owner-only profile directory")
    sub=p.add_subparsers(dest="command",required=True)
    sub.add_parser("init")
    sub.add_parser("invite")
    sub.add_parser("doctor")
    pair=sub.add_parser("pair")
    pair.add_argument("file",type=Path)
    pair.add_argument("--fingerprint",required=True,help="full fingerprint verified out of band")
    pair.add_argument("--grant",action="append",default=[])
    grant=sub.add_parser("grant")
    grant.add_argument("peer")
    grant.add_argument("actions",nargs="*")
    revoke=sub.add_parser("revoke")
    revoke.add_argument("peer")
    block=sub.add_parser("block")
    block.add_argument("peer")
    untrust=sub.add_parser("untrust")
    untrust.add_argument("peer")
    serve=sub.add_parser("serve")
    serve.add_argument("--port",type=int,default=0)
    serve.add_argument("--host","--bind",dest="host",default="127.0.0.1")
    serve.add_argument("--lan",action="store_true")
    discover=sub.add_parser("discover")
    discover.add_argument("--lan",action="store_true")
    discover.add_argument("--host","--bind",dest="host",default="127.0.0.1")
    discover.add_argument("--timeout",type=float,default=1.0)
    discover.add_argument("--trusted-only",action="store_true")
    send=sub.add_parser("send")
    send.add_argument("peer")
    send.add_argument("host")
    send.add_argument("port",type=int)
    send.add_argument("text")
    args=p.parse_args()
    async def run():
        mesh=Mesh(args.profile,host=getattr(args,"host","127.0.0.1") if args.command in ("serve","discover") else "127.0.0.1",
                  port=getattr(args,"port",0) if args.command=="serve" else 0,lan=getattr(args,"lan",False))
        if args.command in ("init","invite"):
            print(json.dumps(mesh.export_invitation()))
        elif args.command=="doctor":
            print(json.dumps({"peer_id":mesh.id,"trusted_peers":len(mesh.identity.trust),"protocol":1,"telemetry":False}))
        elif args.command=="pair":
            print(mesh.pair(json.loads(args.file.read_text()),verified_fingerprint=args.fingerprint,grants=args.grant))
        elif args.command=="grant":
            mesh.grant(args.peer,args.actions)
        elif args.command=="revoke":
            await mesh.revoke(args.peer)
        elif args.command=="block":
            await mesh.block(args.peer)
        elif args.command=="untrust":
            await mesh.untrust(args.peer)
        elif args.command=="send":
            print(json.dumps(await mesh.send(args.peer,args.text,endpoint=(args.host,args.port))))
        elif args.command=="discover":
            async with mesh:
                print(json.dumps(await mesh.discover(args.timeout,args.trusted_only)))
        elif args.command=="serve":
            async with mesh:
                print(json.dumps({"peer_id":mesh.id,"host":mesh.host,"port":mesh.port}),flush=True)
                while True:
                    peer,value=await mesh.inbox.get()
                    # Payloads are deliberately not logged by the CLI.
                    print(json.dumps({"received_from":peer}),flush=True)
    try:
        asyncio.run(run())
    except KeyboardInterrupt:
        pass
    except (ValueError, OSError, KeyError, TimeoutError) as e:
        print(type(e).__name__,file=sys.stderr)
        raise SystemExit(1) from None
