"""Run two temporary, explicitly paired peers on loopback."""
import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory
from googly_23 import Mesh

async def main():
    with TemporaryDirectory() as directory:
        a = Mesh(Path(directory) / "a")
        b = Mesh(Path(directory) / "b")
        # Both identities are created in this process for this local example.
        # Real deployments must verify fingerprints through a trusted channel.
        for local, remote in ((a, b), (b, a)):
            invite = remote.export_invitation()
            local.pair(invite, verified_fingerprint=remote.identity.fingerprint,
                       grants=["message.receive"])
        async with a, b:
            ack = await a.send(b.id, {"hello": "world"}, endpoint=("127.0.0.1", b.port))
            peer, value = await b.inbox.get()
            print(ack["status"], peer == a.id, value)

if __name__ == "__main__":
    asyncio.run(main())
