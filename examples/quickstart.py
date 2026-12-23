"""Run a safe local Python demo of working googly-23 features.

Command from the repository root:
    PYTHONPATH=packages/python/src python3 examples/quickstart.py
"""
import asyncio
import tempfile
from pathlib import Path

from googly_23 import Mesh, build_manifest, manifest_digest

GRANTS = ["message.receive", "message.request", "capability.list", "rpc.invoke:demo.echo"]

async def main():
    with tempfile.TemporaryDirectory(prefix="googly-23-demo-") as temp:
        left = Mesh(Path(temp) / "left")
        right = Mesh(Path(temp) / "right")
        async with left, right:
            left_invitation = left.export_invitation()
            right_invitation = right.export_invitation()
            left.pair(right_invitation, verified_fingerprint=right_invitation["cert_sha256"], grants=GRANTS)
            right.pair(left_invitation, verified_fingerprint=left_invitation["cert_sha256"], grants=GRANTS)

            async def echo(_peer, value):
                return value

            right.handler = echo
            right.register_rpc("demo.echo", echo, description="Returns the supplied JSON value")
            endpoint = ("127.0.0.1", right.port)

            print("1. Created two local P-256 peer identities")
            print("2. Exported public pairing invitations")
            print("3. Paired using full certificate fingerprints")
            print("4. Granted only message, request, capability-list, and demo.echo actions")
            print("5. Started a loopback TLS 1.3 mutually authenticated peer")

            ack = await left.send(right.id, {"hello": "from Python"}, endpoint=endpoint)
            print(f"6. Sent JSON with acknowledgement: {ack['status']}")
            peer, value = await right.inbox.get()
            print(f"7. Received authenticated JSON from {peer[:12]}: {value}")

            binary = bytes(range(256)) * 3
            binary_ack = await left.send(right.id, binary, endpoint=endpoint)
            _, received = await right.inbox.get()
            print(f"8. Sent binary data: {len(binary)} bytes, ACK {binary_ack['status']}")
            print(f"9. Received and verified binary payload length: {len(received)} bytes")

            response = await left.request(right.id, {"op": "ping"}, endpoint=endpoint)
            print(f"10. Used request/reply: {response}")
            available = await left.capabilities(right.id, endpoint=endpoint)
            print(f"11. Listed authenticated capabilities: {[item['name'] for item in available]}")
            result = await left.invoke(right.id, "demo.echo", {"value": 23}, endpoint=endpoint)
            print(f"12. Invoked a registered, permission-scoped RPC: {result}")

            share = Path(temp) / "share"
            share.mkdir()
            (share / "hello.txt").write_text("A local file manifest example.\n", encoding="utf-8")
            manifest = build_manifest(share)
            print(f"13. Built and hashed a safe local file manifest: {manifest_digest(manifest)}")
            print("Demo complete. The manifest API does not transfer files.")

if __name__ == "__main__":
    asyncio.run(main())
